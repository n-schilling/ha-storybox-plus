"""The library: own audio files in Home Assistant's media that go onto creative figures."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import ClientSessionGenerator, WebSocketGenerator

from homeassistant.core import HomeAssistant

from custom_components.storybox_plus import collection
from custom_components.storybox_plus.const import DOMAIN

from .conftest import CREATIVE_ID, HOUSEHOLD_ID, FakeCloud, PushChannels
from .test_websocket import _upload


async def _ask(client: Any, msg: dict[str, Any]) -> dict[str, Any]:
    await client.send_json_auto_id(msg)
    return await client.receive_json()


def _files(base: Path) -> list[str]:
    folder = base / "Storybox Plus"
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def test_folder_and_titles(hass: HomeAssistant, tmp_path: Path) -> None:
    """The library lies in the local media; a title is one line of free text."""
    hass.config.media_dirs = {"local": str(tmp_path)}
    assert collection.folder(hass) == tmp_path / "Storybox Plus"
    hass.config.media_dirs = {}
    assert collection.folder(hass) == Path(hass.config.path("media")) / "Storybox Plus"
    assert collection.clean_title("  Gute:\n Nacht?  ") == "Gute: Nacht?"
    assert collection.clean_title("   ") == "Audio"
    assert len(collection.clean_title("故事" * 100)) == collection.TITLE_MAX
    assert (
        collection.media_id("01ab.mp3")
        == "media-source://media_source/local/Storybox Plus/01ab.mp3"
    )


def test_stage_and_leftovers(tmp_path: Path) -> None:
    """A file from elsewhere waits hidden in the folder; what a restart cut off goes."""
    base = tmp_path / "lib"
    source = tmp_path / "Klavier.AIFF"
    source.write_bytes(b"FORM")
    partial = collection.stage(base, source)
    assert partial.parent == base
    assert partial.name.startswith(collection.PARTIAL)
    assert partial.suffix == ".aiff"
    assert not source.exists()
    other = tmp_path / "x.txt"
    other.write_text("x")
    with pytest.raises(collection.CollectionError, match="not_audio"):
        collection.stage(base, other)
    empty = tmp_path / "e.mp3"
    empty.write_bytes(b"")
    with pytest.raises(collection.CollectionError, match="empty_file"):
        collection.stage(base, empty)
    with (
        patch.object(collection, "FREE_MIN_BYTES", 2**62),
        pytest.raises(collection.CollectionError, match="no_space"),
    ):
        collection.check_space(base, 1)
    assert collection.remove_partial(base) == 1
    assert collection.remove_partial(tmp_path / "nothing") == 0


async def test_entries(hass: HomeAssistant, tmp_path: Path, hass_storage: dict[str, Any]) -> None:
    """Files go by ID, titles may repeat, the store keeps them, and the folder is read again."""
    hass.config.media_dirs = {"local": str(tmp_path)}
    library = collection.Collection(hass)
    await library.async_load()
    assert await library.async_items() == []

    async def take(title: str | None, original: str) -> collection.Item:
        source = tmp_path / original
        source.write_bytes(b"ID3 song")
        partial = await hass.async_add_executor_job(collection.stage, library.base, source)
        return await library.async_take(partial, title, original, by="Oma")

    first = await take("Gute Nacht", "lied.mp3")
    second = await take("Gute Nacht", "lied.mp3")
    third = await take(None, "Morgen.m4a")
    assert first.id != second.id
    assert (first.title, second.title, third.title) == ("Gute Nacht", "Gute Nacht", "Morgen")
    assert (first.original, first.by, first.size) == ("lied.mp3", "Oma", len(b"ID3 song"))
    assert _files(tmp_path) == sorted(i.file for i in (first, second, third))
    titles = [i.title for i in await library.async_items()]
    assert titles == ["Gute Nacht", "Gute Nacht", "Morgen"]

    # Renaming changes only the store
    renamed = await library.async_rename(third.id, "  Guten   Morgen ")
    assert renamed.title == "Guten Morgen"
    assert renamed.file == third.file
    data, item = await library.async_read(first.id)
    assert (data, item.title) == (b"ID3 song", "Gute Nacht")

    # Kept across restarts; an entry the store cannot read is left out
    await hass.async_block_till_done()
    stored = hass_storage[f"{DOMAIN}.collection"]["data"]["items"]
    hass_storage[f"{DOMAIN}.collection"]["data"]["items"] = [*stored, {"id": "broken"}]
    again = collection.Collection(hass)
    await again.async_load()
    assert {i.id: i.title for i in await again.async_items()} == {
        first.id: "Gute Nacht",
        second.id: "Gute Nacht",
        third.id: "Guten Morgen",
    }

    # A file put there by other means is taken in under an ID, one that is gone is dropped
    (library.base / "Von Oma.wav").write_bytes(b"RIFF")
    (library.base / "notes.txt").write_text("x")
    (library.base / second.file).unlink()
    items = {i.title: i for i in await again.async_items()}
    assert set(items) == {"Gute Nacht", "Guten Morgen", "Von Oma"}
    taken = items["Von Oma"]
    assert (taken.original, taken.by, taken.suffix) == ("Von Oma.wav", None, ".wav")
    assert not (library.base / "Von Oma.wav").exists()
    assert (library.base / taken.file).exists()

    # Deleting removes the file; an unknown ID is refused everywhere
    await again.async_remove(first.id)
    assert not (library.base / first.file).exists()
    for call in (
        again.async_read(first.id),
        again.async_rename(first.id, "x"),
        again.async_remove(first.id),
    ):
        with pytest.raises(collection.CollectionError, match="unknown_item"):
            await call
    # A file that vanished after the listing reads as unknown
    (library.base / third.file).unlink()
    with pytest.raises(collection.CollectionError, match="unknown_item"):
        await again.async_read(third.id)
    # A waiting file that is no audio or empty is refused and goes
    for name, content, code in (
        (".upload-zz.txt", b"x", "not_audio"),
        (".upload-zy.mp3", b"", "empty_file"),
    ):
        waiting = library.base / name
        waiting.write_bytes(content)
        with pytest.raises(collection.CollectionError, match=code):
            await again.async_take(waiting, None, "x")
        assert not waiting.exists()


async def test_library_commands(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_client: ClientSessionGenerator,
    tmp_path: Path,
) -> None:
    """The page fills the library, renames and deletes, and adds a file as a chapter."""
    hass.config.media_dirs = {"local": str(tmp_path)}
    client = await hass_ws_client(hass)
    library = await _ask(client, {"type": f"{DOMAIN}/library"})
    assert library["result"]["collection"] == []

    file_id = await _upload(hass_client, "Gute Nacht.mp3", b"ID3 lullaby")
    added = await _ask(
        client, {"type": f"{DOMAIN}/collection/add", "file_id": file_id, "title": "Schlaflied"}
    )
    assert added["success"], added
    (item,) = added["result"]["collection"]
    assert (item["title"], item["original"]) == ("Schlaflied", "Gute Nacht.mp3")
    assert item["size"] == len(b"ID3 lullaby")
    assert item["media_id"].endswith(f"/Storybox Plus/{item['id']}.mp3")
    again = await _ask(client, {"type": f"{DOMAIN}/collection/add", "file_id": file_id})
    assert again["error"]["code"] == "unknown_file"

    renamed = await _ask(
        client,
        {"type": f"{DOMAIN}/collection/rename", "item_id": item["id"], "title": "Gute Nacht"},
    )
    assert [i["title"] for i in renamed["result"]["collection"]] == ["Gute Nacht"]

    chapter = await _ask(
        client,
        {
            "type": f"{DOMAIN}/chapters/add_from_collection",
            "tonie_id": CREATIVE_ID,
            "item_id": item["id"],
        },
    )
    assert chapter["success"], chapter
    assert [c["title"] for c in chapter["result"]["chapters"]] == ["Song", "Gute Nacht"]
    # The cloud gets the file under the name it came with
    assert cloud.s3_uploads[-1]["fields"][-1] == (
        "file",
        "Gute Nacht.mp3",
        "audio/mpeg",
        len(b"ID3 lullaby"),
    )
    assert cloud.chapter_adds[-1] == (
        HOUSEHOLD_ID,
        CREATIVE_ID,
        {"title": "Gute Nacht", "file": "file-1", "type": "file"},
    )
    # The file stays in the library
    assert _files(tmp_path) == [f"{item['id']}.mp3"]

    for msg, code in (
        ({"type": f"{DOMAIN}/chapters/add_from_collection", "tonie_id": "nope", "item_id": "x"}, "unknown_figure"),
        ({"type": f"{DOMAIN}/chapters/add_from_collection", "tonie_id": CREATIVE_ID, "item_id": "x"}, "unknown_item"),
        ({"type": f"{DOMAIN}/collection/rename", "item_id": "x", "title": "y"}, "unknown_item"),
        ({"type": f"{DOMAIN}/collection/remove", "item_id": "../x"}, "unknown_item"),
    ):  # fmt: skip
        answer = await _ask(client, msg)
        assert answer["error"]["code"] == code, msg

    removed = await _ask(client, {"type": f"{DOMAIN}/collection/remove", "item_id": item["id"]})
    assert removed["result"]["collection"] == []

    # The folder itself failing is named as such
    file_id = await _upload(hass_client, "a.mp3", b"a")
    with patch.object(collection, "stage", side_effect=PermissionError("read-only")):
        failed = await _ask(client, {"type": f"{DOMAIN}/collection/add", "file_id": file_id})
    assert failed["error"]["code"] == "collection_failed"

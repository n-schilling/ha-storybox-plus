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


def test_folder_and_titles(hass: HomeAssistant, tmp_path: Path) -> None:
    """The library lies in the local media; titles become safe file names."""
    hass.config.media_dirs = {"local": str(tmp_path)}
    assert collection.folder(hass) == tmp_path / "Storybox Plus"
    hass.config.media_dirs = {}
    assert collection.folder(hass) == Path(hass.config.path("media")) / "Storybox Plus"
    assert collection.clean_title("  ../Gute: Nacht?  ") == "Gute Nacht"
    assert collection.clean_title("...") == "Audio"
    assert len(collection.clean_title("x" * 300)) == collection.TITLE_MAX
    # Cut by bytes on a character's border: a file name takes 255 bytes
    wide = collection.clean_title("故事" * 100)
    assert len(wide.encode()) <= collection.TITLE_MAX_BYTES
    assert wide == "故事" * 33
    assert collection.clean_title("🐻" * 60).encode().decode() == "🐻" * 50
    assert (
        collection.media_id("a b.mp3") == "media-source://media_source/local/Storybox Plus/a b.mp3"
    )


def test_files(tmp_path: Path) -> None:
    """Files are added under their title, kept apart, renamed, read and deleted."""
    base = tmp_path / "lib"
    assert collection.list_items(base) == []
    aiff = tmp_path / "Klavier.AIFF"
    aiff.write_bytes(b"FORM")
    assert collection.add_file(tmp_path / "aif", aiff, None).name == "Klavier.aiff"
    source = tmp_path / "in.MP3"
    source.write_bytes(b"one")
    first = collection.add_file(base, source, "Lied")
    assert first.name == "Lied.mp3"
    assert not source.exists()
    source.write_bytes(b"two")
    second = collection.add_file(base, source, "Lied")
    assert second.name == "Lied (2).mp3"
    source.write_bytes(b"three")
    assert collection.add_file(base, source, None).title == "in"
    # Only audio files count; hidden ones and folders do not
    (base / "notes.txt").write_text("x")
    (base / "._Lied.mp3").write_bytes(b"x")
    (base / "sub.mp3").mkdir()
    assert [i.title for i in collection.list_items(base)] == ["in", "Lied", "Lied (2)"]
    # Renaming to its own title keeps the name; to another one's, it is kept apart
    assert collection.rename(base, "Lied.mp3", "Lied").name == "Lied.mp3"
    assert collection.rename(base, "Lied.mp3", "Lied (2)").name == "Lied (2) (2).mp3"
    data, item = collection.read(base, "in.mp3")
    assert (data, item.name, item.title) == (b"three", "in.mp3", "in")
    collection.remove(base, "in.mp3")
    for name in ("in.mp3", "../in.mp3", "notes.txt", "sub.mp3"):
        with pytest.raises(collection.CollectionError, match="unknown_item"):
            collection.read(base, name)
    other = tmp_path / "x.txt"
    other.write_text("x")
    with pytest.raises(collection.CollectionError, match="not_audio"):
        collection.add_file(base, other, None)
    empty = tmp_path / "e.mp3"
    empty.write_bytes(b"")
    with pytest.raises(collection.CollectionError, match="empty_file"):
        collection.add_file(base, empty, None)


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
    assert item["name"] == "Schlaflied.mp3"
    assert item["size"] == len(b"ID3 lullaby")
    assert item["media_id"].endswith("/Storybox Plus/Schlaflied.mp3")
    again = await _ask(client, {"type": f"{DOMAIN}/collection/add", "file_id": file_id})
    assert again["error"]["code"] == "unknown_file"

    renamed = await _ask(
        client,
        {"type": f"{DOMAIN}/collection/rename", "name": "Schlaflied.mp3", "title": "Gute Nacht"},
    )
    assert [i["name"] for i in renamed["result"]["collection"]] == ["Gute Nacht.mp3"]

    chapter = await _ask(
        client,
        {
            "type": f"{DOMAIN}/chapters/add_from_collection",
            "tonie_id": CREATIVE_ID,
            "name": "Gute Nacht.mp3",
        },
    )
    assert chapter["success"], chapter
    assert [c["title"] for c in chapter["result"]["chapters"]] == ["Song", "Gute Nacht"]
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
    assert (tmp_path / "Storybox Plus" / "Gute Nacht.mp3").exists()

    for msg, code in (
        ({"type": f"{DOMAIN}/chapters/add_from_collection", "tonie_id": "nope", "name": "x"}, "unknown_figure"),
        ({"type": f"{DOMAIN}/chapters/add_from_collection", "tonie_id": CREATIVE_ID, "name": "x.mp3"}, "unknown_item"),
        ({"type": f"{DOMAIN}/collection/rename", "name": "x.mp3", "title": "y"}, "unknown_item"),
        ({"type": f"{DOMAIN}/collection/remove", "name": "../x.mp3"}, "unknown_item"),
    ):  # fmt: skip
        answer = await _ask(client, msg)
        assert answer["error"]["code"] == code, msg

    removed = await _ask(client, {"type": f"{DOMAIN}/collection/remove", "name": "Gute Nacht.mp3"})
    assert removed["result"]["collection"] == []

    # The folder itself failing is named as such
    file_id = await _upload(hass_client, "a.mp3", b"a")
    with patch.object(collection, "add_file", side_effect=PermissionError("read-only")):
        failed = await _ask(client, {"type": f"{DOMAIN}/collection/add", "file_id": file_id})
    assert failed["error"]["code"] == "collection_failed"

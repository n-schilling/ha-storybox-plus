"""Chapters the cloud does not finish converting: noticed after a while, uploaded again."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import ClientSessionGenerator, WebSocketGenerator

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from custom_components.storybox_plus import collection
from custom_components.storybox_plus.cloud import Chapter, Tonie, TonieKind
from custom_components.storybox_plus.const import DOMAIN
from custom_components.storybox_plus.conversions import KEPT_FOLDER, STUCK_AFTER, Conversions

from .conftest import CREATIVE_ID, FakeCloud, PushChannels
from .test_albums import _ask, _figure, _lay, _library_items
from .test_websocket import _upload

LATER = STUCK_AFTER + timedelta(minutes=1)


@pytest.fixture
def media(hass: HomeAssistant, tmp_path: Path) -> Path:
    hass.config.media_dirs = {"local": str(tmp_path)}
    return tmp_path


def _figure_dict(library: dict[str, Any], key: str) -> dict[str, Any]:
    return next(t for t in library["result"]["tonies"] if t["id"] == key)


def _done(cloud: FakeCloud, *indexes: int) -> None:
    """The cloud finished converting these chapters of the creative figure."""
    for i in indexes:
        _figure(cloud)["chapters"][i].update(transcoding=False, seconds=100)


async def test_album_chapter_uploaded_again(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_client: ClientSessionGenerator,
    media: Path,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A chapter of an album that never converts is uploaded again in its place."""
    client = await hass_ws_client(hass)
    one, two = await _library_items(hass, client, hass_client, "Eins", "Zwei")
    album = (
        await _ask(
            client,
            {"type": f"{DOMAIN}/album/create", "entry_id": setup_entry.entry_id, "name": "A"},
        )
    )["result"]["album"]
    await _ask(
        client, {"type": f"{DOMAIN}/album/update", "album_id": album["id"], "items": [one, two]}
    )
    await _lay(client, CREATIVE_ID, album["id"])
    coordinator = setup_entry.runtime_data.coordinator
    _done(cloud, 0)
    await coordinator.async_refresh()
    stuck_id = _figure(cloud)["chapters"][1]["id"]

    # Converting for a while is nothing unusual
    assert coordinator.stuck_chapters(coordinator.data.tonies[CREATIVE_ID]) == {}
    library = await _ask(client, {"type": f"{DOMAIN}/library"})
    assert "stuck" not in _figure_dict(library, album["key"])["chapters"][1]
    refused = await _ask(
        client, {"type": f"{DOMAIN}/chapters/upload_again", "tonie_id": CREATIVE_ID}
    )
    assert refused["error"]["code"] == "nothing_stuck"

    # Half an hour later it counts as stuck, on the figure and on the album's page
    freezer.tick(LATER)
    await coordinator.async_refresh()
    assert coordinator.stuck_chapters(coordinator.data.tonies[CREATIVE_ID]) == {stuck_id: True}
    library = await _ask(client, {"type": f"{DOMAIN}/library"})
    shown = _figure_dict(library, album["key"])
    assert [c.get("stuck") for c in shown["chapters"]] == [None, True]
    assert shown["stuck_on"] == [CREATIVE_ID]
    figure = _figure_dict(library, CREATIVE_ID)
    assert [c.get("stuck") for c in figure["chapters"]] == [None, True]

    # Uploaded again: the new chapter takes the old one's place, the album stays on
    adds = len(cloud.chapter_adds)
    answer = await _ask(
        client, {"type": f"{DOMAIN}/chapters/upload_again", "tonie_id": CREATIVE_ID}
    )
    assert answer["success"], answer
    assert [a[2]["title"] for a in cloud.chapter_adds[adds:]] == ["Zwei"]
    chapters = _figure(cloud)["chapters"]
    assert [c["title"] for c in chapters] == ["Eins", "Zwei"]
    assert chapters[1]["id"] != stuck_id
    assert stuck_id not in [c["id"] for c in chapters]
    assert coordinator.album_state(CREATIVE_ID)[1] == "current"
    assert coordinator.conversions.since(stuck_id) is None
    assert coordinator.stuck_chapters(coordinator.data.tonies[CREATIVE_ID]) == {}
    assert "stuck" not in answer["result"]["chapters"][1]


async def test_library_chapter_uploaded_again(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_client: ClientSessionGenerator,
    media: Path,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A chapter added from the library keeps its file: it can go up again, in its place."""
    client = await hass_ws_client(hass)
    (item,) = await _library_items(hass, client, hass_client, "Lied")
    added = await _ask(
        client,
        {
            "type": f"{DOMAIN}/chapters/add_from_collection",
            "tonie_id": CREATIVE_ID,
            "item_id": item,
        },
    )
    assert added["success"], added
    coordinator = setup_entry.runtime_data.coordinator
    stuck_id = _figure(cloud)["chapters"][1]["id"]
    assert coordinator.conversions.origin(stuck_id) == item
    # Something else lands after it meanwhile; it keeps its place too
    file_id = await _upload(hass_client, "Anderes.mp3", b"ID3 other")
    await _ask(
        client, {"type": f"{DOMAIN}/chapters/add", "tonie_id": CREATIVE_ID, "file_id": file_id}
    )
    _done(cloud, 2)

    freezer.tick(LATER)
    await coordinator.async_refresh()
    assert coordinator.stuck_chapters(coordinator.data.tonies[CREATIVE_ID]) == {stuck_id: True}

    answer = await _ask(
        client, {"type": f"{DOMAIN}/chapters/upload_again", "tonie_id": CREATIVE_ID}
    )
    assert answer["success"], answer
    chapters = _figure(cloud)["chapters"]
    assert [c["title"] for c in chapters] == ["Song", "Lied", "Anderes"]
    assert coordinator.conversions.origin(chapters[1]["id"]) == item
    assert coordinator.conversions.origin(stuck_id) is None


CREATIVE_EVENT = "event.familie_muster_creative_figure"


def _event(hass: HomeAssistant) -> tuple[str | None, dict[str, Any]]:
    state = hass.states.get(CREATIVE_EVENT)
    assert state is not None
    return state.attributes.get("event_type"), {
        k: state.attributes.get(k) for k in ("tonie_id", "chapters", "upload_again")
    }


async def test_direct_upload_kept_until_converted(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_client: ClientSessionGenerator,
    media: Path,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A file from the page is kept while it converts: stuck, it is told once and goes up again."""
    client = await hass_ws_client(hass)
    file_id = await _upload(hass_client, "Direkt.mp3", b"ID3 direct")
    await _ask(
        client, {"type": f"{DOMAIN}/chapters/add", "tonie_id": CREATIVE_ID, "file_id": file_id}
    )
    coordinator = setup_entry.runtime_data.coordinator
    conversions = coordinator.conversions
    stuck_id = _figure(cloud)["chapters"][1]["id"]
    assert conversions.kept(stuck_id)
    folder = media / "Storybox Plus" / KEPT_FOLDER
    assert [p.read_bytes() for p in folder.iterdir()] == [b"ID3 direct"]

    freezer.tick(LATER)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert coordinator.stuck_chapters(coordinator.data.tonies[CREATIVE_ID]) == {stuck_id: True}
    assert _event(hass) == (
        "conversion_stuck",
        {"tonie_id": CREATIVE_ID, "chapters": ["Direkt"], "upload_again": True},
    )
    # Told once: the next poll says nothing again
    told = hass.states.get(CREATIVE_EVENT)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(CREATIVE_EVENT) == told

    answer = await _ask(
        client, {"type": f"{DOMAIN}/chapters/upload_again", "tonie_id": CREATIVE_ID}
    )
    assert answer["success"], answer
    chapters = _figure(cloud)["chapters"]
    assert [c["title"] for c in chapters] == ["Song", "Direkt"]
    new_id = chapters[1]["id"]
    assert new_id != stuck_id
    # The copy now belongs to the new chapter, until the cloud has converted it
    assert conversions.kept(new_id)
    assert not conversions.kept(stuck_id)
    assert len(list(folder.iterdir())) == 1
    _done(cloud, 1)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert not conversions.kept(new_id)
    assert list(folder.iterdir()) == []


async def test_without_the_file_only_a_hint(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    media: Path,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A chapter whose file is nowhere (from the app, or before) is told, but nothing goes up."""
    client = await hass_ws_client(hass)
    coordinator = setup_entry.runtime_data.coordinator
    _figure(cloud)["chapters"][0].update(transcoding=True, seconds=0)
    await coordinator.async_refresh()
    freezer.tick(LATER)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert coordinator.stuck_chapters(coordinator.data.tonies[CREATIVE_ID]) == {"ch1": False}
    assert _event(hass) == (
        "conversion_stuck",
        {"tonie_id": CREATIVE_ID, "chapters": ["Song"], "upload_again": False},
    )
    library = await _ask(client, {"type": f"{DOMAIN}/library"})
    assert _figure_dict(library, CREATIVE_ID)["chapters"][0]["stuck"] is False
    refused = await _ask(
        client, {"type": f"{DOMAIN}/chapters/upload_again", "tonie_id": CREATIVE_ID}
    )
    assert refused["error"]["code"] == "nothing_stuck"
    unknown = await _ask(client, {"type": f"{DOMAIN}/chapters/upload_again", "tonie_id": "nope"})
    assert unknown["error"]["code"] == "unknown_figure"


async def test_upload_again_failures(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_client: ClientSessionGenerator,
    media: Path,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A file gone meanwhile, a chapter the cloud does not show, a figure busy: refused."""
    client = await hass_ws_client(hass)
    (item,) = await _library_items(hass, client, hass_client, "Lied")
    await _ask(
        client,
        {
            "type": f"{DOMAIN}/chapters/add_from_collection",
            "tonie_id": CREATIVE_ID,
            "item_id": item,
        },
    )
    coordinator = setup_entry.runtime_data.coordinator
    freezer.tick(LATER)
    await coordinator.async_refresh()
    ask = {"type": f"{DOMAIN}/chapters/upload_again", "tonie_id": CREATIVE_ID}

    library = hass.data[collection.DATA_COLLECTION]
    with patch.object(
        library, "async_read", side_effect=collection.CollectionError("unknown_item")
    ):
        assert (await _ask(client, ask))["error"]["code"] == "missing_items"

    coordinator._album_busy.add(CREATIVE_ID)
    assert (await _ask(client, ask))["error"]["code"] == "album_busy"
    coordinator._album_busy.discard(CREATIVE_ID)

    cloud.main.chapters_dropped = True
    with patch("custom_components.storybox_plus.coordinator.CHAPTER_CONFIRM_PAUSE", 0):
        assert (await _ask(client, ask))["error"]["code"] == "chapter_missing"
    assert CREATIVE_ID not in coordinator._album_busy

    # The cloud shows two new chapters for one upload: refused rather than guessed
    cloud.main.chapters_dropped = False
    extra = Chapter(id="ghost", title="Ghost", seconds=1.0)
    real_add = coordinator.async_add_chapter

    async def add_two(*args: Any, **kwargs: Any) -> Tonie:
        figure = await real_add(*args, **kwargs)
        return Tonie(**{**_fields(figure), "chapters": (*figure.chapters, extra)})

    with patch.object(coordinator, "async_add_chapter", side_effect=add_two):
        assert (await _ask(client, ask))["error"]["code"] == "chapter_missing"


def _fields(tonie: Tonie) -> dict[str, Any]:
    return {name: getattr(tonie, name) for name in Tonie.__slots__}


async def test_store(hass: HomeAssistant, hass_storage: dict[str, Any], tmp_path: Path) -> None:
    """What the store keeps survives a restart; what does not fit is left out."""
    hass.config.media_dirs = {"local": str(tmp_path)}
    folder = tmp_path / "Storybox Plus" / KEPT_FOLDER
    folder.mkdir(parents=True)
    (folder / "k.mp3").write_bytes(b"kept")
    (folder / "orphan.mp3").write_bytes(b"left over")
    hass_storage["conv"] = {
        "version": 1,
        "key": "conv",
        "data": {
            "since": {"a": "2026-12-07T18:16:00+00:00", "b": "not a time", "c": 5},
            "told": ["a", "gone"],
            "save_again": ["figure", 5],
            "origins": {"a": "item-a", "x": 7},
            "kept": {
                "k": {"file": "k.mp3", "original": "K.mp3", "content_type": "audio/mpeg"},
                "bad": {"file": 1},
            },
        },
    }
    conversions = Conversions(Store(hass, 1, "conv"), hass)
    await conversions.async_load()
    assert conversions.since("a") == dt_util.parse_datetime("2026-12-07T18:16:00+00:00")
    assert conversions.since("b") is None
    assert conversions.origin("a") == "item-a"
    assert conversions.origin("x") is None
    assert conversions.kept("k")
    assert not conversions.kept("bad")
    # A file nothing names is deleted at the start
    assert sorted(p.name for p in folder.iterdir()) == ["k.mp3"]
    # Told before the restart: not again
    assert conversions.untold(["a"]) == []

    def figure(*chapters: Chapter, kind: TonieKind = TonieKind.CREATIVE) -> Tonie:
        return Tonie(id="t", household_id="h", kind=kind, name="T", chapters=chapters)

    later = dt_util.parse_datetime("2026-12-07T19:00:00+00:00")
    assert later is not None
    conversions.note(
        [
            figure(
                Chapter(id="a", title="A", transcoding=True),
                Chapter(id="k", title="K", transcoding=True),
            )
        ],
        later,
    )
    assert conversions.stuck("a", later)
    assert not conversions.stuck("nope", later)
    found = await conversions.async_read_kept("k")
    assert found is not None
    assert (found[0], found[1].original) == (b"kept", "K.mp3")
    # Done converting: forgotten, the kept file deleted; the library file stays with the chapter
    conversions.note([figure(Chapter(id="a", title="A"), Chapter(id="k", title="K"))], later)
    await hass.async_block_till_done()
    assert conversions.since("a") is None
    assert not conversions.kept("k")
    assert list(folder.iterdir()) == []
    assert conversions.origin("a") == "item-a"
    assert await conversions.async_read_kept("k") is None
    # Bought figures do not count; a chapter no creative figure has loses its file
    conversions.note([figure(Chapter(id="a", title="A"), kind=TonieKind.CONTENT)], later)
    assert conversions.origin("a") is None

    conversions.set_origin("n", "item-n")
    conversions.set_origin("n", "item-n")
    conversions.set_origin("gone", None)
    conversions.set_origin("n", None)
    assert conversions.origin("n") is None
    await conversions.async_save()
    assert hass_storage["conv"]["data"] == {
        "since": {},
        "told": [],
        "origins": {},
        "kept": {},
        "save_again": ["figure"],
    }


async def test_keeping_can_fail(hass: HomeAssistant, tmp_path: Path) -> None:
    """A copy that cannot be written or read is only a copy lost; without Home Assistant none."""
    hass.config.media_dirs = {"local": str(tmp_path)}
    conversions = Conversions(None, hass)
    with patch("custom_components.storybox_plus.conversions._write", side_effect=OSError("full")):
        await conversions.async_keep("c", b"data", "C.mp3", "audio/mpeg")
    assert not conversions.kept("c")
    await conversions.async_keep("c", b"data", "C.mp3", "audio/mpeg")
    assert conversions.kept("c")
    for path in (tmp_path / "Storybox Plus" / KEPT_FOLDER).iterdir():
        path.unlink()
    assert await conversions.async_read_kept("c") is None
    with patch.object(Path, "unlink", side_effect=OSError("busy")):
        conversions.note([])
        await hass.async_block_till_done()

    memory = Conversions(None)
    await memory.async_load()
    await memory.async_keep("m", b"data", "M.mp3", "audio/mpeg")
    assert not memory.kept("m")
    assert await memory.async_read_kept("m") is None
    memory.note([])
    memory.set_origin("m", "item")
    memory.replaced("m", "n")
    assert memory.origin("n") == "item"
    await memory.async_save()

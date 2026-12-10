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
from custom_components.storybox_plus.conversions import STUCK_AFTER, Conversions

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


async def test_without_the_file_only_a_hint(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_client: ClientSessionGenerator,
    media: Path,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A file uploaded straight onto the figure is not kept: stuck, but nothing to upload."""
    client = await hass_ws_client(hass)
    file_id = await _upload(hass_client, "Direkt.mp3", b"ID3 direct")
    await _ask(
        client, {"type": f"{DOMAIN}/chapters/add", "tonie_id": CREATIVE_ID, "file_id": file_id}
    )
    coordinator = setup_entry.runtime_data.coordinator
    freezer.tick(LATER)
    await coordinator.async_refresh()
    stuck_id = _figure(cloud)["chapters"][1]["id"]
    assert coordinator.stuck_chapters(coordinator.data.tonies[CREATIVE_ID]) == {stuck_id: False}
    library = await _ask(client, {"type": f"{DOMAIN}/library"})
    assert _figure_dict(library, CREATIVE_ID)["chapters"][1]["stuck"] is False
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


async def test_store(hass: HomeAssistant, hass_storage: dict[str, Any]) -> None:
    """When chapters began converting survives a restart; what does not fit is left out."""
    hass_storage["conv"] = {
        "version": 1,
        "key": "conv",
        "data": {
            "since": {"a": "2026-12-07T18:16:00+00:00", "b": "not a time", "c": 5},
            "origins": {"a": "item-a", "x": 7},
        },
    }
    conversions = Conversions(Store(hass, 1, "conv"))
    await conversions.async_load()
    assert conversions.since("a") == dt_util.parse_datetime("2026-12-07T18:16:00+00:00")
    assert conversions.since("b") is None
    assert conversions.origin("a") == "item-a"
    assert conversions.origin("x") is None

    def figure(*chapters: Chapter, kind: TonieKind = TonieKind.CREATIVE) -> Tonie:
        return Tonie(id="t", household_id="h", kind=kind, name="T", chapters=chapters)

    later = dt_util.parse_datetime("2026-12-07T19:00:00+00:00")
    assert later is not None
    conversions.note([figure(Chapter(id="a", title="A", transcoding=True))], later)
    assert conversions.stuck("a", later)
    assert not conversions.stuck("nope", later)
    # Done converting: forgotten; its file stays while the chapter is there
    conversions.note([figure(Chapter(id="a", title="A"))], later)
    assert conversions.since("a") is None
    assert conversions.origin("a") == "item-a"
    # Bought figures do not count; a chapter no creative figure has loses its file
    conversions.note([figure(Chapter(id="a", title="A"), kind=TonieKind.CONTENT)], later)
    assert conversions.origin("a") is None

    conversions.set_origin("n", "item-n")
    conversions.set_origin("n", "item-n")
    conversions.set_origin("gone", None)
    conversions.set_origin("n", None)
    assert conversions.origin("n") is None
    conversions.forget("never")
    await conversions.async_save()
    assert hass_storage["conv"]["data"] == {"since": {}, "origins": {}}

    # Without a store, kept in memory only
    memory = Conversions(None)
    await memory.async_load()
    memory.set_origin("m", "item")
    memory.forget("m")
    await memory.async_save()
    assert memory.origin("m") is None

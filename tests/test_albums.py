"""Creative albums: library files that go onto a creative figure as one and play like a Tonie."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import ClientSessionGenerator, WebSocketGenerator

from homeassistant.components.event import DOMAIN as EVENT_DOMAIN
from homeassistant.components.media_player import DOMAIN as MP_DOMAIN
from homeassistant.core import HomeAssistant

from custom_components.storybox_plus import albums
from custom_components.storybox_plus.albums import CreativeAlbums, Placed, Placement
from custom_components.storybox_plus.cloud import CloudError
from custom_components.storybox_plus.const import ALBUM_PREFIX, DOMAIN
from custom_components.storybox_plus.coordinator import ChapterError

from .conftest import BOX_ID, CREATIVE_ID, HOUSEHOLD_ID, FakeCloud, PushChannels, entity_id
from .test_websocket import _upload

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


async def _ask(client: Any, msg: dict[str, Any]) -> dict[str, Any]:
    await client.send_json_auto_id(msg)
    return await client.receive_json()


async def _lay(client: Any, tonie_id: str, album_id: str | None, **extra: Any) -> list[dict]:
    """Lay an album on (or take it off) and collect the events up to the end."""
    await client.send_json_auto_id(
        {"type": f"{DOMAIN}/figure/album", "tonie_id": tonie_id, "album_id": album_id, **extra}
    )
    first = await client.receive_json()
    assert first["success"], first
    events = []
    while True:
        message = await client.receive_json()
        events.append(message["event"])
        if message["event"]["stage"] in ("done", "error"):
            return events


async def _library_items(
    hass: HomeAssistant, client: Any, hass_client: ClientSessionGenerator, *titles: str
) -> list[str]:
    ids = []
    for title in titles:
        file_id = await _upload(hass_client, f"{title}.mp3", f"ID3 {title}".encode())
        added = await _ask(
            client, {"type": f"{DOMAIN}/collection/add", "file_id": file_id, "title": title}
        )
        assert added["success"], added
        ids.append(next(i["id"] for i in added["result"]["collection"] if i["title"] == title))
    return ids


def _figure(cloud: FakeCloud) -> dict[str, Any]:
    return next(t for t in cloud.main.creative_tonies[HOUSEHOLD_ID] if t["id"] == CREATIVE_ID)


@pytest.fixture
def media(hass: HomeAssistant, tmp_path: Path) -> Path:
    hass.config.media_dirs = {"local": str(tmp_path)}
    return tmp_path


async def test_album_store_and_commands(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_client: ClientSessionGenerator,
    hass_client_no_auth: ClientSessionGenerator,
    media: Path,
    hass_storage: dict[str, Any],
) -> None:
    """Albums are made, filled, described, pictured and deleted; the library lists them."""
    client = await hass_ws_client(hass)
    one, two = await _library_items(hass, client, hass_client, "Eins", "Zwei")

    made = await _ask(
        client,
        {"type": f"{DOMAIN}/album/create", "entry_id": setup_entry.entry_id, "name": "  Lieder "},
    )
    assert made["success"], made
    album = made["result"]["album"]
    assert (album["name"], album["items"], album["key"]) == (
        "Lieder",
        [],
        ALBUM_PREFIX + album["id"],
    )

    changed = await _ask(
        client,
        {
            "type": f"{DOMAIN}/album/update",
            "album_id": album["id"],
            "items": [two, one],
            "genre": {"key": "music", "title": "Musik"},
            "min_age": 3,
            "language": "de-de",
        },
    )
    assert changed["success"], changed
    result = changed["result"]["album"]
    assert result["items"] == [two, one]
    assert result["genre"] == {"key": "music", "title": "Musik"}
    assert (result["min_age"], result["language"], result["missing"]) == (3, "de-de", [])

    for msg, code in (
        ({"items": [one, one]}, "double_item"),
        ({"items": ["nope"]}, "unknown_item"),
    ):
        refused = await _ask(
            client, {"type": f"{DOMAIN}/album/update", "album_id": album["id"], **msg}
        )
        assert refused["error"]["code"] == code, msg
    unknown = await _ask(client, {"type": f"{DOMAIN}/album/update", "album_id": "x", "name": "y"})
    assert unknown["error"]["code"] == "unknown_album"

    # A picture: only a real one, served without signing in under a name that is hard to guess
    text_file = await _upload(hass_client, "bild.png", b"not a picture")
    bad = await _ask(
        client, {"type": f"{DOMAIN}/album/image", "album_id": album["id"], "file_id": text_file}
    )
    assert bad["error"]["code"] == "not_image"
    picture = await _upload(hass_client, "bild.png", PNG)
    pictured = await _ask(
        client, {"type": f"{DOMAIN}/album/image", "album_id": album["id"], "file_id": picture}
    )
    url = pictured["result"]["album"]["image_url"]
    assert url.startswith(f"/api/{DOMAIN}/album_image/{album['id']}-")
    web = await hass_client_no_auth()
    served = await web.get(url)
    assert served.status == 200
    assert await served.read() == PNG
    assert (await web.get(f"/api/{DOMAIN}/album_image/../secret.png")).status == 404
    # The pictures lie hidden in the library's folder, which the library does not list
    library = await _ask(client, {"type": f"{DOMAIN}/library"})
    assert {i["title"] for i in library["result"]["collection"]} == {"Eins", "Zwei"}
    (listed,) = library["result"]["albums"]
    assert listed["image_url"] == url
    figure = next(t for t in library["result"]["tonies"] if t["id"] == album["key"])
    assert (figure["kind"], figure["name"], figure["genre"]["key"], figure["min_age"]) == (
        "album",
        "Lieder",
        "music",
        3,
    )
    assert [c["title"] for c in figure["chapters"]] == ["Zwei", "Eins"]
    assert figure["assigned"] == []

    removed_picture = await _ask(
        client, {"type": f"{DOMAIN}/album/image", "album_id": album["id"], "file_id": None}
    )
    assert removed_picture["result"]["album"]["image_url"] is None
    assert (await web.get(url)).status == 404

    stored = hass_storage[f"{DOMAIN}.{setup_entry.entry_id}.albums"]["data"]
    assert stored["albums"][0]["items"] == [two, one]

    gone = await _ask(client, {"type": f"{DOMAIN}/album/remove", "album_id": album["id"]})
    assert gone["success"]
    library = await _ask(client, {"type": f"{DOMAIN}/library"})
    assert library["result"]["albums"] == []


async def test_lay_on_update_and_take_off(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_client: ClientSessionGenerator,
    media: Path,
) -> None:
    """An album replaces the chapters, is brought up to date with what changed, comes off."""
    client = await hass_ws_client(hass)
    one, two, three = await _library_items(hass, client, hass_client, "Eins", "Zwei", "Drei")
    made = await _ask(
        client,
        {"type": f"{DOMAIN}/album/create", "entry_id": setup_entry.entry_id, "name": "Lieder"},
    )
    album = made["result"]["album"]
    await _ask(
        client, {"type": f"{DOMAIN}/album/update", "album_id": album["id"], "items": [one, two]}
    )
    coordinator = setup_entry.runtime_data.coordinator

    events = await _lay(client, CREATIVE_ID, album["id"])
    assert [e["stage"] for e in events] == ["clear", "upload", "upload", "done"]
    # The figure's own chapter went first, in one request; then the two files
    assert cloud.chapter_patches[0][2] == {"chapters": []}
    assert [a[2]["title"] for a in cloud.chapter_adds] == ["Eins", "Zwei"]
    assert [c["title"] for c in _figure(cloud)["chapters"]] == ["Eins", "Zwei"]
    assert coordinator.album_state(CREATIVE_ID)[1] == "current"
    # The figure plays as the album: what plays, what counts, its chapters by file
    played = coordinator.content(CREATIVE_ID)
    assert played is not None
    assert (played.id, played.name) == (album["key"], "Lieder")
    assert [c.id for c in played.chapters] == [one, two]
    assert coordinator.played_id(CREATIVE_ID) == album["key"]
    library = await _ask(client, {"type": f"{DOMAIN}/library"})
    assert library["result"]["albums"][0]["placed"] == {CREATIVE_ID: "current"}
    figure = next(t for t in library["result"]["tonies"] if t["id"] == album["key"])
    assert figure["assigned"] == [CREATIVE_ID]

    # Its chapters belong to the album: nothing is added or arranged by hand meanwhile
    refused = await _ask(
        client,
        {"type": f"{DOMAIN}/chapters/arrange", "tonie_id": CREATIVE_ID, "chapters": []},
    )
    assert refused["error"]["code"] == "album_on"

    # The album changes: the figure plays it as it was until it is brought up to date
    await _ask(
        client,
        {"type": f"{DOMAIN}/album/update", "album_id": album["id"], "items": [three, two]},
    )
    assert coordinator.album_state(CREATIVE_ID)[1] == "outdated"
    assert [c.id for c in coordinator.content(CREATIVE_ID).chapters] == [one, two]
    adds, patches = len(cloud.chapter_adds), len(cloud.chapter_patches)
    events = await _lay(client, CREATIVE_ID, album["id"])
    assert [e["stage"] for e in events] == ["clear", "upload", "arrange", "done"]
    # Only the new file was uploaded; "Zwei" stayed
    assert [a[2]["title"] for a in cloud.chapter_adds[adds:]] == ["Drei"]
    assert len(cloud.chapter_patches) == patches + 2
    assert [c["title"] for c in _figure(cloud)["chapters"]] == ["Drei", "Zwei"]
    assert coordinator.album_state(CREATIVE_ID)[1] == "current"

    # Taken off, the figure is empty and a creative figure again
    events = await _lay(client, CREATIVE_ID, None)
    assert events[-1]["stage"] == "done"
    assert _figure(cloud)["chapters"] == []
    assert coordinator.album_state(CREATIVE_ID) is None
    assert coordinator.content(CREATIVE_ID).id == CREATIVE_ID
    again = await _lay(client, CREATIVE_ID, None)
    assert again[-1]["code"] == "no_album"


async def test_changed_elsewhere_restore_and_forget(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_client: ClientSessionGenerator,
    media: Path,
) -> None:
    """A figure changed in the app is creative again; laid on anew or forgotten."""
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

    # The Tonies app removes a chapter
    _figure(cloud)["chapters"] = _figure(cloud)["chapters"][:1]
    await coordinator.async_refresh()
    assert coordinator.album_state(CREATIVE_ID)[1] == "changed"
    assert coordinator.album_on(CREATIVE_ID) is None
    assert coordinator.content(CREATIVE_ID).id == CREATIVE_ID

    # Laid on again: the chapter that is still there stays, the missing one comes back
    adds = len(cloud.chapter_adds)
    await _lay(client, CREATIVE_ID, album["id"])
    assert [a[2]["title"] for a in cloud.chapter_adds[adds:]] == ["Zwei"]
    assert coordinator.album_state(CREATIVE_ID)[1] == "current"

    # Changed again, and kept that way: the figure forgets the album, its chapters stay
    _figure(cloud)["chapters"] = _figure(cloud)["chapters"][:1]
    await coordinator.async_refresh()
    events = await _lay(client, CREATIVE_ID, None, forget=True)
    assert events[-1]["stage"] == "done"
    assert coordinator.album_state(CREATIVE_ID) is None
    assert [c["title"] for c in _figure(cloud)["chapters"]] == ["Eins"]


async def test_album_plays_like_a_tonie(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_client: ClientSessionGenerator,
    media: Path,
) -> None:
    """Player, event and stars speak of the album; stars follow their file when reordered."""
    client = await hass_ws_client(hass)
    one, two = await _library_items(hass, client, hass_client, "Eins", "Zwei")
    album = (
        await _ask(
            client,
            {"type": f"{DOMAIN}/album/create", "entry_id": setup_entry.entry_id, "name": "Lieder"},
        )
    )["result"]["album"]
    await _ask(
        client,
        {
            "type": f"{DOMAIN}/album/update",
            "album_id": album["id"],
            "items": [one, two],
            "genre": {"key": "music", "title": "Musik"},
        },
    )
    await _lay(client, CREATIVE_ID, album["id"])
    coordinator = setup_entry.runtime_data.coordinator

    push.last.playback(tonie_id=CREATIVE_ID, chapter=1)
    await hass.async_block_till_done()
    player = hass.states.get(entity_id(hass, MP_DOMAIN, BOX_ID))
    assert player is not None
    assert player.attributes["media_album_name"] == "Lieder"
    assert player.attributes["media_title"] == "Zwei"
    assert (player.attributes["album"], player.attributes["album_outdated"]) == ("Lieder", False)
    assert player.attributes["album_image"] is None
    event = hass.states.get(entity_id(hass, EVENT_DOMAIN, f"{BOX_ID}_figure"))
    assert event is not None
    assert (event.attributes["album"], event.attributes["album_id"]) == ("Lieder", album["key"])

    overview = await _ask(client, {"type": f"{DOMAIN}/overview"})
    box = next(b for b in overview["result"]["boxes"] if b["id"] == BOX_ID)
    playback = box["playback"]
    assert (playback["album_title"], playback["content_id"], playback["tune_title"]) == (
        "Lieder",
        album["key"],
        None,
    )

    # A star on the album's second chapter: kept by its file
    starred = await _ask(
        client,
        {"type": f"{DOMAIN}/favourites/star", "tonie_id": album["key"], "chapter": 1},
    )
    assert starred["success"], starred
    assert coordinator.playing_stars(coordinator.tonie(CREATIVE_ID)) == (1,)
    await _ask(
        client, {"type": f"{DOMAIN}/album/update", "album_id": album["id"], "items": [two, one]}
    )
    await _lay(client, CREATIVE_ID, album["id"])
    assert coordinator.playing_stars(coordinator.tonie(CREATIVE_ID)) == (0,)

    # The dice knows the album as a figure of its own, once its figure is off the box
    push.last.removed()
    await hass.async_block_till_done()
    answer = await hass.services.async_call(
        DOMAIN,
        "suggest_figure",
        {"genre": ["music"]},
        blocking=True,
        return_response=True,
    )
    assert answer["figure"]["album"] is True
    assert answer["figure"]["id"] == album["key"]


async def test_lay_refusals(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_client: ClientSessionGenerator,
    media: Path,
) -> None:
    """An empty album, a missing file or an unknown album are refused before the cloud."""
    client = await hass_ws_client(hass)
    (one,) = await _library_items(hass, client, hass_client, "Eins")
    album = (
        await _ask(
            client,
            {"type": f"{DOMAIN}/album/create", "entry_id": setup_entry.entry_id, "name": "A"},
        )
    )["result"]["album"]
    assert (await _lay(client, CREATIVE_ID, album["id"]))[-1]["code"] == "empty_album"
    assert (await _lay(client, CREATIVE_ID, "nope"))[-1]["code"] == "unknown_album"
    await _ask(client, {"type": f"{DOMAIN}/album/update", "album_id": album["id"], "items": [one]})
    await _ask(client, {"type": f"{DOMAIN}/collection/remove", "item_id": one})
    library = await _ask(client, {"type": f"{DOMAIN}/library"})
    assert library["result"]["albums"][0]["missing"] == [one]
    assert (await _lay(client, CREATIVE_ID, album["id"]))[-1]["code"] == "missing_items"
    assert cloud.chapter_adds == []
    assert cloud.chapter_patches == []


async def test_lay_guards(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_client: ClientSessionGenerator,
    media: Path,
) -> None:
    """Two layings at once, a failure halfway, a deleted album, a code on an album figure."""
    client = await hass_ws_client(hass)
    one, two, three = await _library_items(hass, client, hass_client, "Eins", "Zwei", "Drei")
    album = (
        await _ask(
            client,
            {"type": f"{DOMAIN}/album/create", "entry_id": setup_entry.entry_id, "name": "A"},
        )
    )["result"]["album"]
    await _ask(client, {"type": f"{DOMAIN}/album/update", "album_id": album["id"], "items": [one]})
    coordinator = setup_entry.runtime_data.coordinator

    # A second laying while the first still reads the Tunes is refused, not run twice
    gate = asyncio.Event()

    async def slow_tunes() -> bool:
        await gate.wait()
        return True

    with patch.object(coordinator, "async_read_tunes", slow_tunes):
        first = hass.async_create_task(coordinator.async_set_album(CREATIVE_ID, album["id"]))
        await asyncio.sleep(0)
        with pytest.raises(ChapterError) as err:
            # Refused at once, without waiting for the first (a hang here is the bug)
            await asyncio.wait_for(coordinator.async_set_album(CREATIVE_ID, album["id"]), 1)
        assert err.value.code == "album_busy"
        gate.set()
        await first
    assert len(cloud.chapter_adds) == 1
    assert coordinator.album_state(CREATIVE_ID)[1] == "current"

    # A new file goes first, the cloud adds it last; the arranging fails: the figure
    # still holds the album as it was laid on so far, outdated, not changed elsewhere
    await _ask(
        client, {"type": f"{DOMAIN}/album/update", "album_id": album["id"], "items": [two, one]}
    )
    with patch.object(
        coordinator.client, "async_set_chapters", AsyncMock(side_effect=CloudError("down"))
    ):
        events = await _lay(client, CREATIVE_ID, album["id"])
    assert events[-1]["code"] == "cloud_error"
    assert [c["title"] for c in _figure(cloud)["chapters"]] == ["Eins", "Zwei"]
    assert coordinator.album_state(CREATIVE_ID)[1] == "outdated"
    assert (await _lay(client, CREATIVE_ID, album["id"]))[-1]["stage"] == "done"
    assert [c["title"] for c in _figure(cloud)["chapters"]] == ["Zwei", "Eins"]

    # A code on a figure that holds an album is refused: its chapters are the album's
    refused = await _ask(
        client,
        {"type": f"{DOMAIN}/figure/redeem_token", "tonie_id": CREATIVE_ID, "token": "abc"},
    )
    assert refused["error"]["code"] == "album_on"

    # Deleted while it is laid on, the album stops after the file uploading then
    await _ask(
        client,
        {"type": f"{DOMAIN}/album/update", "album_id": album["id"], "items": [two, one, three]},
    )
    albums_store = setup_entry.runtime_data.albums

    def remove(event: dict[str, Any]) -> None:
        if event.get("stage") == "upload":
            hass.async_create_task(albums_store.async_remove(hass, album["id"]))

    adds = len(cloud.chapter_adds)
    with pytest.raises(ChapterError) as err:
        await coordinator.async_set_album(CREATIVE_ID, album["id"], remove)
    assert err.value.code == "unknown_album"
    assert len(cloud.chapter_adds) == adds + 1
    assert albums_store.placement(CREATIVE_ID) is None


async def test_store_reads_only_what_fits(hass: HomeAssistant, hass_storage: dict) -> None:
    """The store keeps albums and placements; broken entries and orphan placements are left out."""
    hass_storage[f"{DOMAIN}.e.albums"] = {
        "version": 1,
        "key": f"{DOMAIN}.e.albums",
        "data": {
            "albums": [
                {"id": "a1", "name": "Gut", "items": ["i1", "i1", 3], "min_age": 99, "image": "x"},
                {"id": 5, "name": "Kaputt"},
                "nothing",
            ],
            "placements": {
                "t1": {"album_id": "a1", "chapters": [["c1", "i1", "Eins"]]},
                "t2": {"album_id": "gone", "chapters": []},
                "t3": {"album_id": "a1", "chapters": [["c1"]]},
            },
        },
    }
    from homeassistant.helpers.storage import Store

    kept = CreativeAlbums(Store(hass, 1, f"{DOMAIN}.e.albums"))
    await kept.async_load()
    (album,) = kept.all()
    assert (album.items, album.min_age, album.image) == (("i1",), None, None)
    assert kept.placement("t1") == Placement("a1", (Placed("c1", "i1", "Eins"),))
    assert kept.placement("t2") is None
    assert kept.placement("t3") is None
    with pytest.raises(albums.AlbumError):
        await kept.async_create("   ")


def _pic(n: str) -> str:
    return f"{n * 32}-{'f' * 32}.png"


def _album_store(hass_storage: dict[str, Any], entry_id: str, images: list[str]) -> None:
    key = f"{DOMAIN}.{entry_id}.albums"
    hass_storage[key] = {
        "version": 1,
        "minor_version": 1,
        "key": key,
        "data": {
            "albums": [
                {"id": f"a{i}", "name": f"Album {i}", "items": [], "image": image}
                for i, image in enumerate(images)
            ],
            "placements": {},
        },
    }


async def test_removed_account_takes_its_pictures(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    hass_storage: dict[str, Any],
    tmp_path: Path,
) -> None:
    """An account removed while others remain takes the pictures only its albums name."""
    from .conftest import entry_for

    hass.config.media_dirs = {"local": str(tmp_path)}
    folder = tmp_path / "Storybox Plus" / albums.IMAGE_FOLDER
    folder.mkdir(parents=True)
    own, shared, idle, missing, last = _pic("1"), _pic("2"), _pic("3"), _pic("4"), _pic("5")
    for name in (own, shared, idle, last, "holiday.png"):
        (folder / name).write_bytes(b"png")
    (tmp_path / "Storybox Plus" / "lied.mp3").write_bytes(b"mp3")

    main = entry_for(cloud.main)
    second = entry_for(cloud.add_account("second", households=[{"id": "hh2", "name": "Zwei"}]))
    # Never set up: its store is read all the same
    idle_entry = entry_for(cloud.add_account("third", households=[{"id": "hh3", "name": "Drei"}]))
    _album_store(hass_storage, main.entry_id, [own, shared])
    _album_store(hass_storage, second.entry_id, [shared, last])
    _album_store(hass_storage, idle_entry.entry_id, [idle, missing])
    for entry in (main, second):
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
    idle_entry.add_to_hass(hass)
    await hass.async_block_till_done()

    await hass.config_entries.async_remove(main.entry_id)
    await hass.async_block_till_done()
    assert sorted(p.name for p in folder.iterdir()) == sorted([shared, idle, last, "holiday.png"])
    assert f"{DOMAIN}.{main.entry_id}.albums" not in hass_storage

    # Not loaded, and one of its pictures is gone already
    await hass.config_entries.async_remove(idle_entry.entry_id)
    await hass.async_block_till_done()
    assert sorted(p.name for p in folder.iterdir()) == sorted([shared, last, "holiday.png"])

    # With the last account every album picture goes, also one left before; others' files stay
    (folder / idle).write_bytes(b"png")
    await hass.config_entries.async_remove(second.entry_id)
    await hass.async_block_till_done()
    assert [p.name for p in folder.iterdir()] == ["holiday.png"]
    # The audio of the library stays for the repair to decide
    assert (tmp_path / "Storybox Plus" / "lied.mp3").exists()


async def test_account_without_pictures(
    hass: HomeAssistant, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    """An account whose albums have no picture deletes nothing."""
    from homeassistant.helpers.storage import Store

    hass.config.media_dirs = {"local": str(tmp_path)}
    _album_store(hass_storage, "e", [])
    assert (
        await albums.async_remove_account_images(hass, Store(hass, 1, f"{DOMAIN}.e.albums"), [])
        == 0
    )


async def test_last_account_pictures_alone_and_errors(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    tmp_path: Path,
) -> None:
    """Pictures alone leave nothing to tell; a picture that resists is logged, not raised."""
    from homeassistant.helpers import issue_registry as ir
    from homeassistant.setup import async_setup_component

    from custom_components.storybox_plus import leftovers

    from .conftest import entry_for

    hass.config.media_dirs = {"local": str(tmp_path)}
    folder = tmp_path / "Storybox Plus" / albums.IMAGE_FOLDER
    folder.mkdir(parents=True)
    (folder / _pic("1")).write_bytes(b"png")
    (folder / _pic("2")).write_bytes(b"png")
    entry = entry_for(cloud.main)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert await async_setup_component(hass, "repairs", {})

    real = Path.unlink

    def stubborn(path: Path, missing_ok: bool = False) -> None:
        if path.name == _pic("2"):
            raise PermissionError("read-only")
        real(path, missing_ok)

    with patch.object(Path, "unlink", stubborn):
        await hass.config_entries.async_remove(entry.entry_id)
        await hass.async_block_till_done()
    assert hass.config_entries.async_entries(DOMAIN) == []
    assert [p.name for p in folder.iterdir()] == [_pic("2")]
    assert ir.async_get(hass).async_get_issue(DOMAIN, leftovers.ISSUE_ID) is None

    # A folder that cannot be read at all is logged as well
    with patch.object(Path, "iterdir", side_effect=PermissionError("no")):
        assert await albums.async_remove_all_images(hass) == 0

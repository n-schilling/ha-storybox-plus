"""A figure with a Tune on it plays the Tune: its chapters, its stars and its order of favourites."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import WebSocketGenerator

from homeassistant.components.event import DOMAIN as EVENT_DOMAIN
from homeassistant.components.media_player import DOMAIN as MP_DOMAIN
from homeassistant.core import HomeAssistant

from custom_components.storybox_plus.cloud.models import parse_tune
from custom_components.storybox_plus.const import DOMAIN

from .conftest import BOX_ID, CREATIVE_ID, MAC, FakeCloud, PushChannels, entity_id, tb2_box, tune

KEY = "tune:my-tune-1"


def test_tune_chapters_are_parsed() -> None:
    """The cloud names a Tune's chapters with ID, title and length."""
    parsed = parse_tune(tune(chapters=("Eins", "Zwei")))
    assert parsed is not None
    assert [(c.id, c.title, c.seconds) for c in parsed.chapters] == [
        ("my-tune-1-c0", "Eins", 60.0),
        ("my-tune-1-c1", "Zwei", 61.0),
    ]


async def _ask(client: Any, msg: dict[str, Any]) -> dict[str, Any]:
    await client.send_json_auto_id(msg)
    return await client.receive_json()


async def test_the_tune_plays(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """Player, page and stars follow the Tune that lies on the creative figure."""
    cloud.main.boxes[next(iter(cloud.main.boxes))] = [tb2_box(placed=CREATIVE_ID)]
    cloud.main.tunes = [tune(assigned=(CREATIVE_ID,), chapters=("Eins", "Zwei", "Drei"))]
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    coordinator = config_entry.runtime_data.coordinator
    favourites = config_entry.runtime_data.favourites
    push.last.online(True)
    push.last.playback(CREATIVE_ID, chapter=1)
    await hass.async_block_till_done()

    player = entity_id(hass, MP_DOMAIN, BOX_ID)
    state = hass.states.get(player)
    assert state.attributes["tune"] == "Bakabu"
    assert state.attributes["tune_image"].startswith("https://")
    assert state.attributes["chapters"] == 3
    assert [c["title"] for c in state.attributes["chapter_list"]] == ["Eins", "Zwei", "Drei"]
    assert state.attributes["media_title"] == "Zwei"
    assert state.attributes["media_album_name"].endswith(" · Bakabu")

    client = await hass_ws_client(hass)
    overview = await _ask(client, {"type": f"{DOMAIN}/overview"})
    playback = overview["result"]["boxes"][0]["playback"]
    assert playback["tune_image_url"] == state.attributes["tune_image"]
    assert (playback["tune_title"], playback["content_id"], playback["chapter_title"]) == (
        "Bakabu",
        KEY,
        "Zwei",
    )

    # A star from the player marks the Tune's chapter, not the figure's
    starred = await _ask(
        client,
        {"type": f"{DOMAIN}/favourites/star", "tonie_id": CREATIVE_ID, "chapter": 2},
    )
    assert starred["result"] == {"content_id": KEY, "favourites": {"mode": None, "chapters": [2]}}
    assert favourites.get(CREATIVE_ID) is None
    await _ask(client, {"type": f"{DOMAIN}/favourites/star", "tonie_id": KEY, "chapter": 0})
    content = coordinator.content(CREATIVE_ID)
    assert content is not None
    await favourites.async_set(content, [0, 2], "only")
    plan = coordinator.favourite_plan(coordinator.data.boxes[BOX_ID], CREATIVE_ID)
    assert plan is not None and plan.mode == "only"

    # The whole Tune as a favourite; the library lists its chapters with their stars
    marked = await _ask(
        client, {"type": f"{DOMAIN}/favourites/figure", "tonie_id": KEY, "favourite": True}
    )
    assert marked["result"] == {"favourite_figure": True}
    # The player and the figure event name the Tune's mark, not the creative figure's
    await hass.async_block_till_done()
    assert hass.states.get(player).attributes["favourite_tonie"] is True
    assert coordinator.favourite_figure(CREATIVE_ID) is False
    push.last.playback(None)
    push.last.playback(CREATIVE_ID, chapter=0)
    await hass.async_block_till_done()
    placed = hass.states.get(entity_id(hass, EVENT_DOMAIN, f"{BOX_ID}_figure"))
    assert (placed.attributes["event_type"], placed.attributes["favourite_tonie"]) == (
        "placed",
        True,
    )
    # The event names the Tune on the figure, by name and key
    assert (placed.attributes["tune"], placed.attributes["tune_id"]) == ("Bakabu", KEY)
    library = await _ask(client, {"type": f"{DOMAIN}/library"})
    item = next(t for t in library["result"]["tonies"] if t["id"] == KEY)
    assert (item["kind"], item["tune_id"], item["favourite_figure"]) == ("tune", "my-tune-1", True)
    # It stands on the box the figure it lies on stands on
    assert item["on_box"] == BOX_ID
    assert item["favourites"] == {"mode": "only", "chapters": [0, 2]}
    assert [c["title"] for c in item["chapters"]] == ["Eins", "Zwei", "Drei"]

    # The stars of a Tune are kept as those of a figure of the account
    await coordinator.async_refresh()
    assert KEY not in favourites._gone
    # Before the Tunes were read, their stars are not judged; then they count as gone
    coordinator.tunes = None
    await coordinator.async_refresh()
    assert KEY not in favourites._gone
    coordinator.tunes = []
    await coordinator.async_refresh()
    assert KEY in favourites._gone
    assert coordinator.favourite_figure("tune:nope") is None


async def test_tunes_in_lists_and_the_dice(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """A Tune goes into lists, carries genre, age and language, and the dice suggests it."""
    cloud.main.boxes[next(iter(cloud.main.boxes))] = [tb2_box(placed=None)]
    node = tune(assigned=(CREATIVE_ID,), chapters=("Eins",))
    node.update(languageUnicode="de-DE", minAge=4, genre={"key": "music", "title": "Musik"})
    cloud.main.tunes = [node]
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    coordinator = config_entry.runtime_data.coordinator
    client = await hass_ws_client(hass)

    made = await _ask(client, {"type": f"{DOMAIN}/lists/create", "name": "Lieder", "tonie_id": KEY})
    assert made["result"]["lists"][0]["tonies"] == [KEY]
    assert coordinator.figure_lists(KEY) == ["Lieder"]
    # The figure the Tune lies on names the Tune's lists only: the Tune is what plays
    await _ask(
        client, {"type": f"{DOMAIN}/lists/create", "name": "Eigene", "tonie_id": CREATIVE_ID}
    )
    assert coordinator.figure_lists(CREATIVE_ID) == ["Lieder"]
    assert coordinator.figure_lists("tune:nope") is None
    library = await _ask(client, {"type": f"{DOMAIN}/library"})
    item = next(t for t in library["result"]["tonies"] if t["id"] == KEY)
    assert (item["genre"], item["min_age"], item["language"]) == (
        {"key": "music", "title": "Musik"},
        4,
        "de-DE",
    )
    assert {"key": "music", "title": "Musik", "count": 1} in library["result"]["choices"]["genres"]

    answer = await hass.services.async_call(
        DOMAIN, "suggest_figure", {"genre": "music"}, blocking=True, return_response=True
    )
    assert isinstance(answer, dict)
    assert answer["figure"]["id"] == KEY
    assert answer["figure"]["tune"] is True
    assert answer["figure"]["laid_on"] == [coordinator.data.tonies[CREATIVE_ID].name]


async def test_listening_goes_with_the_tune(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A Tune's listening is booked under the Tune, the creative figure counts its own only."""
    cloud.main.boxes[next(iter(cloud.main.boxes))] = [tb2_box(placed=CREATIVE_ID)]
    cloud.main.tunes = [tune(assigned=(CREATIVE_ID,), chapters=("Eins", "Zwei"))]
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    analytics = config_entry.runtime_data.analytics
    assert analytics is not None
    channel = push.last
    channel.connect()
    channel.playback(CREATIVE_ID, chapter=1, paused=False)
    freezer.tick(timedelta(seconds=90))
    channel.playback(CREATIVE_ID, chapter=1, paused=True)
    await hass.async_block_till_done()
    assert analytics.per_tonie(None) == {KEY: 90}

    client = await hass_ws_client(hass)
    mine = await _ask(client, {"type": f"{DOMAIN}/figure/listening", "tonie_id": KEY})
    assert mine["result"]["totals"]["all"] == 90
    assert mine["result"]["chapters"] == [{"chapter": 1, "title": "Zwei", "seconds": 90}]
    summary = await _ask(client, {"type": f"{DOMAIN}/analytics"})
    top = summary["result"]["top"][0]
    assert (top["tonie_id"], top["name"]) == (KEY, "Bakabu")
    assert summary["result"]["total_seconds"] == 90


async def test_the_tune_has_settings_of_its_own(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """How its favourites play, its volume, block and limit belong to the Tune, wherever it lies."""
    cloud.main.boxes[next(iter(cloud.main.boxes))] = [tb2_box(placed=None)]
    cloud.main.tunes = [tune(assigned=(CREATIVE_ID,), chapters=("Eins", "Zwei", "Drei"))]
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    coordinator = config_entry.runtime_data.coordinator
    favourites = config_entry.runtime_data.favourites
    channel = push.last
    channel.connect()
    channel.removed()
    channel.volume(6)
    await hass.async_block_till_done()
    client = await hass_ws_client(hass)

    # The mode: the Tune's by its key, the figure's own by the figure's ID
    tuned = await _ask(
        client, {"type": f"{DOMAIN}/favourites/set", "tonie_id": KEY, "mode": "only"}
    )
    assert tuned["result"]["favourites"]["mode"] == "only"
    await _ask(
        client, {"type": f"{DOMAIN}/favourites/set", "tonie_id": CREATIVE_ID, "mode": "random"}
    )
    own = favourites.get(CREATIVE_ID)
    assert own is not None and own.mode == "random"
    tune_favourites = favourites.get(KEY)
    assert tune_favourites is not None and tune_favourites.mode == "only"
    assert coordinator.favourite_mode(coordinator.data.boxes[BOX_ID], KEY) == "only"
    unknown = await _ask(
        client, {"type": f"{DOMAIN}/favourites/set", "tonie_id": "tune:nope", "mode": "only"}
    )
    assert unknown["error"]["code"] == "unknown_figure"

    # The volume of the Tune: set when the figure it lies on is placed
    level = await _ask(client, {"type": f"{DOMAIN}/figure/volume", "tonie_id": KEY, "level": 3})
    assert level["result"] == {"volume": 3}
    channel.commands.clear()
    channel.playback(CREATIVE_ID, chapter=0)
    await hass.async_block_till_done()
    assert (MAC, "volume", {"level": 3}) in channel.commands
    library = await _ask(client, {"type": f"{DOMAIN}/library"})
    item = next(t for t in library["result"]["tonies"] if t["id"] == KEY)
    assert item["volume"] == 3

    # A block on the figure counts for its own chapters only; the Tune's counts while it lies on it
    await _ask(
        client, {"type": f"{DOMAIN}/figure/limits", "tonie_id": CREATIVE_ID, "blocked": True}
    )
    assert coordinator.limit_reason(BOX_ID, CREATIVE_ID) is None
    await _ask(
        client, {"type": f"{DOMAIN}/figure/limits", "tonie_id": CREATIVE_ID, "blocked": False}
    )
    blocked = await _ask(
        client, {"type": f"{DOMAIN}/figure/limits", "tonie_id": KEY, "blocked": True}
    )
    assert blocked["result"]["blocked"] is True
    assert coordinator.limit_reason(BOX_ID, CREATIVE_ID) == "blocked"
    await hass.async_block_till_done()
    player = entity_id(hass, MP_DOMAIN, BOX_ID)
    assert hass.states.get(player).attributes["limit_reason"] == "blocked"

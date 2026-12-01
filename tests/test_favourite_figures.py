"""Whole figures as favourites: the store, the page's command, the player and the suggestion."""

from __future__ import annotations

from typing import Any

from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import WebSocketGenerator

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from custom_components.storybox_plus.const import DOMAIN
from custom_components.storybox_plus.favourites import GONE_AFTER, FavouriteChapters

from .conftest import CREATIVE_ID, TONIE_ID, FakeCloud, PushChannels, tb2_box

PLAYER = "media_player.kinderzimmer"
EVENT = "event.kinderzimmer_figure"


async def test_store(hass: HomeAssistant) -> None:
    """The mark is stored, odd data left out, and forgotten a month after the figure left."""
    store: Store[dict[str, Any]] = Store(hass, 1, "storybox_plus.test.favourites")
    favourites = FavouriteChapters(store)
    await favourites.async_load()
    assert not favourites.figure("t")
    await favourites.async_set_figure("t", True)
    await favourites.async_set_figure("t", True)
    await favourites.async_set_figure("u", False)
    again = FavouriteChapters(store)
    await again.async_load()
    assert again.figure("t")
    await again.async_set_figure("t", False)
    assert not again.figure("t")
    await store.async_save({"figures": ["a", 3], "tonies": {}})
    odd = FavouriteChapters(store)
    await odd.async_load()
    assert odd.figure("a")
    odd.keep(set(), set(), 0)
    odd.keep(set(), set(), GONE_AFTER - 1)
    assert odd.figure("a")
    odd.keep(set(), set(), GONE_AFTER)
    assert not odd.figure("a")


async def _ask(client: Any, msg: dict[str, Any]) -> dict[str, Any]:
    await client.send_json_auto_id(msg)
    return await client.receive_json()


async def test_command_player_event_and_library(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """The page marks a figure; the library, the overview, the player and the event say so."""
    client = await hass_ws_client(hass)
    push.last.online(True)
    push.last.playback(TONIE_ID, chapter=0)
    await hass.async_block_till_done()
    assert hass.states.get(PLAYER).attributes["favourite_tonie"] is False

    marked = await _ask(
        client, {"type": f"{DOMAIN}/favourites/figure", "tonie_id": TONIE_ID, "favourite": True}
    )
    assert marked["result"] == {"favourite_figure": True}
    await hass.async_block_till_done()
    assert hass.states.get(PLAYER).attributes["favourite_tonie"] is True
    library = await _ask(client, {"type": f"{DOMAIN}/library"})
    figures = {t["id"]: t for t in library["result"]["tonies"]}
    assert figures[TONIE_ID]["favourite_figure"] is True
    assert figures[CREATIVE_ID]["favourite_figure"] is False
    overview = await _ask(client, {"type": f"{DOMAIN}/overview"})
    box = next(b for b in overview["result"]["boxes"] if b["playback"])
    assert box["playback"]["favourite_figure"] is True

    push.last.removed()
    await hass.async_block_till_done()
    assert hass.states.get(EVENT).attributes["favourite_tonie"] is True
    push.last.playback(tonie_id="unknown-figure")
    await hass.async_block_till_done()
    assert hass.states.get(EVENT).attributes["favourite_tonie"] is None
    assert hass.states.get(PLAYER).attributes["favourite_tonie"] is None

    unknown = await _ask(
        client, {"type": f"{DOMAIN}/favourites/figure", "tonie_id": "nope", "favourite": True}
    )
    assert unknown["error"]["code"] == "unknown_figure"
    coordinator = setup_entry.runtime_data.coordinator
    assert coordinator.favourite_figure("nope") is None


async def test_suggestion_of_favourites(
    hass: HomeAssistant, cloud: FakeCloud, push: PushChannels, config_entry: MockConfigEntry
) -> None:
    """The dice takes favourite figures only when asked; the choices count them."""
    cloud.main.boxes[next(iter(cloud.main.boxes))] = [tb2_box(placed=None)]
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    async def ask(**data: Any) -> dict[str, Any]:
        result = await hass.services.async_call(
            DOMAIN, "suggest_figure", data, blocking=True, return_response=True
        )
        assert isinstance(result, dict)
        return result

    assert (await ask(favourite=True))["matches"] == 0
    await config_entry.runtime_data.favourites.async_set_figure(TONIE_ID, True)
    answer = await ask(favourite=True)
    assert answer["figure"]["id"] == TONIE_ID
    assert answer["choices"]["favourites"] == 1
    lists = config_entry.runtime_data.lists
    other = await lists.async_create("Andere")
    assert (await ask(favourite=True, list=[other]))["matches"] == 0

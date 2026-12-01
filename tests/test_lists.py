"""The user's lists of figures: the store, the page's commands, the player and the suggestion."""

from __future__ import annotations

from typing import Any

import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import WebSocketGenerator

from homeassistant.core import HomeAssistant

from custom_components.storybox_plus.const import DOMAIN
from custom_components.storybox_plus.lists import (
    LISTS_MAX,
    NAME_MAX,
    FigureLists,
    ListError,
    clean_name,
)

from .conftest import CREATIVE_ID, TONIE_ID, FakeCloud, PushChannels, tb2_box

PLAYER = "media_player.kinderzimmer"
EVENT = "event.kinderzimmer_figure"


class MemoryStore:
    """A store that keeps what it is given."""

    def __init__(self, data: Any = None) -> None:
        self.data = data

    async def async_load(self) -> Any:
        return self.data

    async def async_save(self, data: Any) -> None:
        self.data = data


async def _lists(data: Any = None) -> tuple[FigureLists, MemoryStore]:
    store = MemoryStore(data)
    lists = FigureLists(store)  # type: ignore[arg-type]
    await lists.async_load()
    return lists, store


async def test_store_round_trip_and_checks() -> None:
    """Names are checked and kept tidy; a figure is in any number of lists; all of it is stored."""
    lists, store = await _lists()
    xmas = await lists.async_create("  Weihnachten  ", "mdi:pine-tree")
    lent = await lists.async_create("Geliehen   von Oma")
    assert clean_name("  a  b ") == "a b"
    for name, code in (
        ("", "name_empty"),
        ("   ", "name_empty"),
        ("x" * (NAME_MAX + 1), "name_too_long"),
        ("WEIHNACHTEN", "name_taken"),
    ):
        with pytest.raises(ListError) as err:
            await lists.async_create(name)
        assert err.value.code == code
    with pytest.raises(ListError, match="invalid_icon"):
        await lists.async_create("Sommer", "pine tree")
    await lists.async_assign(xmas, TONIE_ID, True)
    await lists.async_assign(xmas, TONIE_ID, True)
    await lists.async_assign(lent, TONIE_ID, True)
    await lists.async_assign(lent, CREATIVE_ID, True)
    assert lists.of(TONIE_ID) == ["Weihnachten", "Geliehen von Oma"]
    assert lists.of("other") == []
    assert lists.members([]) == set()
    assert lists.members(["weihnachten"]) == {TONIE_ID}
    assert lists.members([lent, "nothing"]) == {TONIE_ID, CREATIVE_ID}
    # Renaming to its own name in another case is fine; another list's name is not
    await lists.async_update(xmas, "WEIHNACHTEN", "")
    with pytest.raises(ListError, match="name_taken"):
        await lists.async_update(lent, "weihnachten", None)
    await lists.async_assign(lent, CREATIVE_ID, False)
    await lists.async_assign(lent, CREATIVE_ID, False)
    # A figure not in the account shows no more, but stays in the list
    assert lists.describe({TONIE_ID}) == [
        {"id": xmas, "name": "WEIHNACHTEN", "icon": None, "tonies": [TONIE_ID]},
        {"id": lent, "name": "Geliehen von Oma", "icon": None, "tonies": [TONIE_ID]},
    ]
    again, _ = await _lists(store.data)
    assert again.describe() == lists.describe()
    await lists.async_remove(xmas)
    assert not lists.has(xmas)
    for change in (lists.async_remove(xmas), lists.async_assign(xmas, TONIE_ID, True)):
        with pytest.raises(ListError, match="unknown_list"):
            await change


async def test_store_limits_and_odd_data() -> None:
    """At most LISTS_MAX lists; what does not fit in the store is left out."""
    lists, _ = await _lists(
        {
            "lists": [
                "odd",
                {"id": "a", "name": "  Sommer ", "icon": "bad icon", "tonies": [TONIE_ID, 3]},
                {"id": "b", "name": "", "tonies": []},
                {"id": "c", "name": "Ohne", "tonies": "x"},
                {"id": 4, "name": "Zahl"},
            ]
        }
    )
    assert lists.describe() == [
        {"id": "a", "name": "Sommer", "icon": None, "tonies": [TONIE_ID]},
        {"id": "c", "name": "Ohne", "icon": None, "tonies": []},
    ]
    assert (await _lists({"lists": "x"}))[0].describe() == []
    full, _ = await _lists()
    for i in range(LISTS_MAX):
        await full.async_create(f"Liste {i}")
    with pytest.raises(ListError, match="too_many_lists"):
        await full.async_create("Eine zu viel")


async def _ask(client: Any, msg: dict[str, Any]) -> dict[str, Any]:
    await client.send_json_auto_id(msg)
    return await client.receive_json()


async def test_commands_player_and_event(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """The page makes, changes and deletes lists; the player and the event name them."""
    client = await hass_ws_client(hass)
    push.last.online(True)
    push.last.playback(TONIE_ID, chapter=0)
    await hass.async_block_till_done()
    assert hass.states.get(PLAYER).attributes["lists"] == []

    made = await _ask(
        client,
        {"type": f"{DOMAIN}/lists/create", "name": "Weihnachten", "icon": "mdi:pine-tree"},
    )
    assert made["success"], made
    xmas = made["result"]["list_id"]
    assert made["result"] == {
        "entry_id": setup_entry.entry_id,
        "list_id": xmas,
        "lists": [{"id": xmas, "name": "Weihnachten", "icon": "mdi:pine-tree", "tonies": []}],
    }
    # Made from the player's overlay: the figure is in it at once
    lent = (
        await _ask(
            client, {"type": f"{DOMAIN}/lists/create", "name": "Geliehen", "tonie_id": TONIE_ID}
        )
    )["result"]["list_id"]
    added = await _ask(
        client,
        {"type": f"{DOMAIN}/lists/assign", "list_id": xmas, "tonie_id": TONIE_ID, "member": True},
    )
    assert [x["tonies"] for x in added["result"]["lists"]] == [[TONIE_ID], [TONIE_ID]]
    await hass.async_block_till_done()
    assert hass.states.get(PLAYER).attributes["lists"] == ["Weihnachten", "Geliehen"]

    push.last.removed()
    await hass.async_block_till_done()
    assert hass.states.get(EVENT).attributes["lists"] == ["Weihnachten", "Geliehen"]
    push.last.playback(tonie_id="unknown-figure")
    await hass.async_block_till_done()
    assert hass.states.get(EVENT).attributes["lists"] is None
    assert hass.states.get(PLAYER).attributes["lists"] is None

    renamed = await _ask(
        client, {"type": f"{DOMAIN}/lists/update", "list_id": lent, "name": "Von Oma"}
    )
    assert renamed["result"]["lists"][1] == {
        "id": lent,
        "name": "Von Oma",
        "icon": None,
        "tonies": [TONIE_ID],
    }
    overview = await _ask(client, {"type": f"{DOMAIN}/overview"})
    assert [x["name"] for x in overview["result"]["entries"][0]["lists"]] == [
        "Weihnachten",
        "Von Oma",
    ]
    deleted = await _ask(client, {"type": f"{DOMAIN}/lists/delete", "list_id": lent})
    assert [x["id"] for x in deleted["result"]["lists"]] == [xmas]


async def test_commands_refuse(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_access_token: str,
) -> None:
    """Unknown lists, figures and accounts, bad names, and non-administrators are refused."""
    client = await hass_ws_client(hass)
    xmas = (await _ask(client, {"type": f"{DOMAIN}/lists/create", "name": "Weihnachten"}))[
        "result"
    ]["list_id"]
    for msg, code in (
        ({"type": f"{DOMAIN}/lists/create", "name": "weihnachten"}, "name_taken"),
        ({"type": f"{DOMAIN}/lists/create", "name": "x", "entry_id": "nope"}, "no_account"),
        ({"type": f"{DOMAIN}/lists/create", "name": "x", "tonie_id": "nope"}, "unknown_figure"),
        (
            {
                "type": f"{DOMAIN}/lists/create",
                "name": "x",
                "tonie_id": TONIE_ID,
                "entry_id": "other",
            },
            "other_account",
        ),
        ({"type": f"{DOMAIN}/lists/update", "list_id": "nope", "name": "x"}, "unknown_list"),
        ({"type": f"{DOMAIN}/lists/update", "list_id": xmas, "name": " "}, "name_empty"),
        ({"type": f"{DOMAIN}/lists/delete", "list_id": "nope"}, "unknown_list"),
        (
            {"type": f"{DOMAIN}/lists/assign", "list_id": "nope", "tonie_id": TONIE_ID},
            "invalid_format",
        ),
        (
            {
                "type": f"{DOMAIN}/lists/assign",
                "list_id": "nope",
                "tonie_id": TONIE_ID,
                "member": True,
            },
            "unknown_list",
        ),
        (
            {
                "type": f"{DOMAIN}/lists/assign",
                "list_id": xmas,
                "tonie_id": "nope",
                "member": True,
            },
            "unknown_figure",
        ),
    ):
        result = await _ask(client, msg)
        assert not result["success"]
        assert result["error"]["code"] == code, msg
    # A figure that is not there any more can still be taken out
    out = await _ask(
        client,
        {"type": f"{DOMAIN}/lists/assign", "list_id": xmas, "tonie_id": "gone", "member": False},
    )
    assert out["success"]
    reader = await hass_ws_client(hass, access_token=hass_read_only_access_token)
    result = await _ask(reader, {"type": f"{DOMAIN}/lists/create", "name": "Sommer"})
    assert result["error"]["code"] == "unauthorized"


async def test_create_without_a_single_account(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """With its account named or the only one loaded, a list is made; without one, not."""
    client = await hass_ws_client(hass)
    named = await _ask(
        client,
        {"type": f"{DOMAIN}/lists/create", "name": "Sommer", "entry_id": setup_entry.entry_id},
    )
    assert named["success"]
    await hass.config_entries.async_unload(setup_entry.entry_id)
    await hass.async_block_till_done()
    result = await _ask(client, {"type": f"{DOMAIN}/lists/create", "name": "Winter"})
    assert result["error"]["code"] == "no_account"


async def test_suggestion_by_list(
    hass: HomeAssistant, cloud: FakeCloud, push: PushChannels, config_entry: MockConfigEntry
) -> None:
    """The dice takes the lists by name or ID; the choices name the lists with bought figures."""
    cloud.main.boxes[next(iter(cloud.main.boxes))] = [tb2_box(placed=None)]
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    lists = config_entry.runtime_data.lists
    xmas = await lists.async_create("Weihnachten", "mdi:pine-tree")
    await lists.async_assign(xmas, TONIE_ID, True)
    creative = await lists.async_create("Selbst gemacht")
    await lists.async_assign(creative, CREATIVE_ID, True)

    async def ask(**data: Any) -> dict[str, Any]:
        result = await hass.services.async_call(
            DOMAIN, "suggest_figure", data, blocking=True, return_response=True
        )
        assert isinstance(result, dict)
        return result

    every = await ask()
    assert every["choices"]["lists"] == [
        {"name": "Weihnachten", "icon": "mdi:pine-tree", "count": 1}
    ]
    assert (await ask(list="weihnachten"))["figure"]["id"] == TONIE_ID
    assert (await ask(list=[xmas]))["matches"] == 1
    assert (await ask(list=["Selbst gemacht"]))["matches"] == 0
    assert (await ask(list=["nichts"]))["figure"] is None
    assert (await ask(list=[" "]))["matches"] == 1

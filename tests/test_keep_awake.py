"""Keeping a Toniebox 2 awake: the setting, the player's button and the writes that hold it."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.typing import WebSocketGenerator

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from custom_components.storybox_plus.const import DOMAIN
from custom_components.storybox_plus.coordinator import KEEP_AWAKE_EVERY

from .conftest import BOX_ID, CLASSIC_BOX_ID, FakeCloud, PushChannels, entity_id


async def _setup(
    hass: HomeAssistant,
    cloud: FakeCloud,
    config_entry: MockConfigEntry,
    ws: WebSocketGenerator,
    stored: dict[str, Any] | None = None,
    hass_storage: dict[str, Any] | None = None,
) -> Any:
    client = await ws(hass)
    if stored is not None and hass_storage is not None:
        key = f"{DOMAIN}.{config_entry.entry_id}.settings"
        hass_storage[key] = {"version": 1, "minor_version": 1, "key": key, "data": stored}
    cloud.main.box(BOX_ID)["lightringBrightness"] = 60
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return client


async def _call(client: Any, message: dict[str, Any]) -> dict[str, Any]:
    await client.send_json_auto_id(message)
    result: dict[str, Any] = await client.receive_json()
    return result


def _mode(mode: str, box_id: str = BOX_ID) -> dict[str, Any]:
    return {"type": f"{DOMAIN}/box/settings", "box_id": box_id, "keep_awake_mode": mode}


def _button(on: bool, box_id: str = BOX_ID) -> dict[str, Any]:
    return {"type": f"{DOMAIN}/box/keep_awake", "box_id": box_id, "on": on}


def _writes(cloud: FakeCloud) -> list[int]:
    return [p["lightringBrightness"] for _box, p in cloud.box_patches if "lightringBrightness" in p]


async def _later(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.tick(KEEP_AWAKE_EVERY + timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_always_holds_the_box_awake(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """On and awake, the ring is written back at once and every four minutes, not while playing."""
    client = await _setup(hass, cloud, config_entry, hass_ws_client)
    push.last.connect()
    push.last.online(True)
    push.last.battery(status="discharging")
    answer = await _call(client, _mode("always"))
    assert answer["success"], answer
    assert answer["result"]["keep_awake"] == {"mode": "always", "on": False, "active": False}
    await hass.async_block_till_done()
    assert _writes(cloud) == []

    caplog.set_level(logging.DEBUG, logger="custom_components.storybox_plus.cloud.rest")
    answer = await _call(client, _button(True))
    assert answer["result"]["keep_awake"] == {"mode": "always", "on": True, "active": True}
    await hass.async_block_till_done()
    assert _writes(cloud) == [60]
    # Sent again and again, the write stays out of the log at info level
    patches = [r for r in caplog.records if r.getMessage().startswith("PATCH")]
    assert patches
    assert all(r.levelno == logging.DEBUG for r in patches)

    await _later(hass, freezer)
    assert _writes(cloud) == [60, 60]
    # Playing holds it awake by itself
    push.last.playback(paused=False)
    await _later(hass, freezer)
    assert _writes(cloud) == [60, 60]
    push.last.playback(paused=True)
    await _later(hass, freezer)
    assert _writes(cloud) == [60, 60, 60]

    player = entity_id(hass, "media_player", BOX_ID)
    assert hass.states.get(player).attributes["keep_awake"] == {
        "mode": "always",
        "on": True,
        "active": True,
    }
    # Asleep it hears nothing: no more writes until it is awake again
    push.last.online(False)
    await hass.async_block_till_done()
    assert hass.states.get(player).attributes["keep_awake"]["active"] is False
    await _later(hass, freezer)
    assert _writes(cloud) == [60, 60, 60]
    push.last.online(True)
    await hass.async_block_till_done()
    assert _writes(cloud) == [60, 60, 60, 60]

    # The button off: it may fall asleep again (a new connection: the clock jumped)
    client = await hass_ws_client(hass)
    answer = await _call(client, _button(False))
    assert answer["result"]["keep_awake"] == {"mode": "always", "on": False, "active": False}
    await _later(hass, freezer)
    assert _writes(cloud) == [60, 60, 60, 60]


async def test_only_while_charging(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """With "charging" the button holds the box awake only while it charges."""
    client = await _setup(hass, cloud, config_entry, hass_ws_client)
    push.last.connect()
    push.last.online(True)
    push.last.battery(status="discharging")
    await _call(client, _mode("charging"))
    answer = await _call(client, _button(True))
    assert answer["result"]["keep_awake"] == {"mode": "charging", "on": True, "active": False}
    await _later(hass, freezer)
    assert _writes(cloud) == []
    push.last.battery(status="charging")
    await hass.async_block_till_done()
    assert _writes(cloud) == [60]
    push.last.battery(status="discharging")
    await _later(hass, freezer)
    assert _writes(cloud) == [60]


async def test_the_button_needs_the_setting(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Without the setting there is no button; switching the setting off forgets the button."""
    client = await _setup(hass, cloud, config_entry, hass_ws_client)
    push.last.connect()
    push.last.online(True)
    player = entity_id(hass, "media_player", BOX_ID)
    assert hass.states.get(player).attributes["keep_awake"] is None
    answer = await _call(client, _button(True))
    assert answer["error"]["code"] == "keep_awake_off"
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "set_keep_awake", {"entity_id": player, "enabled": True}, blocking=True
        )
    # The dashboard card's way: the action of the media player
    await _call(client, _mode("always"))
    await hass.services.async_call(
        DOMAIN, "set_keep_awake", {"entity_id": player, "enabled": True}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get(player).attributes["keep_awake"]["on"] is True
    assert _writes(cloud) == [60]
    answer = await _call(client, _mode("off"))
    assert answer["result"]["keep_awake"] is None
    await _later(hass, freezer)
    assert _writes(cloud) == [60]
    client = await hass_ws_client(hass)
    await _call(client, _mode("always"))
    assert hass.states.get(player).attributes["keep_awake"]["on"] is False


@pytest.mark.parametrize(
    "message", [_mode("always", CLASSIC_BOX_ID), _button(True, CLASSIC_BOX_ID)]
)
async def test_a_classic_box_has_none(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    message: dict[str, Any],
) -> None:
    """A Toniebox 1 sleeps on its own terms."""
    client = await _setup(hass, cloud, config_entry, hass_ws_client)
    answer = await _call(client, message)
    assert answer["error"]["code"] == "not_supported"
    overview = await _call(client, {"type": f"{DOMAIN}/overview"})
    classic = next(b for b in overview["result"]["boxes"] if b["id"] == CLASSIC_BOX_ID)
    assert classic["keep_awake"] is None


@pytest.mark.parametrize(
    "message",
    [
        {"type": f"{DOMAIN}/box/keep_awake", "box_id": "nobox", "on": True},
        {"type": f"{DOMAIN}/box/settings", "box_id": "nobox", "keep_awake_mode": "always"},
    ],
)
async def test_an_unknown_box(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    message: dict[str, Any],
) -> None:
    """A box that is in no account is refused."""
    client = await _setup(hass, cloud, config_entry, hass_ws_client)
    answer = await _call(client, message)
    assert answer["error"]["code"] == "unknown_box"


async def test_unknown_box_in_the_coordinator(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """The coordinator refuses a box it does not know, too."""
    from custom_components.storybox_plus.coordinator import BoxError

    await _setup(hass, cloud, config_entry, hass_ws_client)
    coordinator = config_entry.runtime_data.coordinator
    with pytest.raises(BoxError):
        await coordinator.async_set_keep_awake_mode("nobox", "always")
    with pytest.raises(BoxError):
        await coordinator.async_set_keep_awake("nobox", True)


async def test_kept_across_a_restart(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_storage: dict[str, Any],
) -> None:
    """The setting and the button survive; what does not fit is dropped."""
    stored = {
        "keep_awake": {BOX_ID: "always", "other": "sometimes"},
        "keep_awake_on": [BOX_ID, "other"],
    }
    await _setup(hass, cloud, config_entry, hass_ws_client, stored, hass_storage)
    push.last.connect()
    push.last.online(True)
    await hass.async_block_till_done()
    assert _writes(cloud) == [60]
    preferences = config_entry.runtime_data.preferences
    assert preferences.keep_awake == {BOX_ID: "always"}
    assert preferences.keep_awake_on == {BOX_ID}
    with pytest.raises(ValueError):
        await preferences.async_set_keep_awake(BOX_ID, "sometimes")
    with pytest.raises(ValueError):
        await preferences.async_set_keep_awake_on("other", True)


async def test_what_cannot_be_written(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """No brightness known, or the cloud refusing: nothing breaks, the next turn tries again."""
    client = await _setup(hass, cloud, config_entry, hass_ws_client)
    push.last.connect()
    push.last.online(True)
    await _call(client, _mode("always"))
    cloud.main.box(BOX_ID).pop("lightringBrightness")
    await config_entry.runtime_data.coordinator.async_refresh()
    await _call(client, _button(True))
    await hass.async_block_till_done()
    assert _writes(cloud) == []
    cloud.main.box(BOX_ID)["lightringBrightness"] = 60
    await config_entry.runtime_data.coordinator.async_refresh()
    cloud.main.rest_unreachable = True
    await _later(hass, freezer)
    cloud.main.rest_unreachable = False
    await _later(hass, freezer)
    assert _writes(cloud)[-1:] == [60]


async def test_a_box_gone_stops_its_timer(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A box taken out of the account is held awake no longer."""
    client = await _setup(hass, cloud, config_entry, hass_ws_client)
    push.last.connect()
    push.last.online(True)
    await _call(client, _mode("always"))
    await _call(client, _button(True))
    await hass.async_block_till_done()
    coordinator = config_entry.runtime_data.coordinator
    assert coordinator.keep_awake(BOX_ID)["active"] is True
    cloud.main.remove_box(BOX_ID)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    writes = len(_writes(cloud))
    await _later(hass, freezer)
    assert len(_writes(cloud)) == writes


async def test_the_command_is_for_administrators(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_access_token: str,
) -> None:
    """Others switch the button through the media player's action, which tells no more."""
    await _setup(hass, cloud, config_entry, hass_ws_client)
    client = await hass_ws_client(hass, hass_read_only_access_token)
    answer = await _call(client, _button(True))
    assert answer["error"]["code"] == "unauthorized"

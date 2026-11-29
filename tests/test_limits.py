"""Blocked figures and listening limits for figures and boxes."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.typing import WebSocketGenerator

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from custom_components.storybox_plus.analytics import Analytics, AnalyticsData
from custom_components.storybox_plus.const import DOMAIN
from custom_components.storybox_plus.limits import Limit, Limits, valid_limit

from .conftest import BOX_ID, CLASSIC_BOX_ID, CREATIVE_ID, MAC, TONIE_ID, FakeCloud, PushChannels

PAUSE = (MAC, "playback", {"action": "pause"})


async def _call(client: Any, message: dict[str, Any]) -> dict[str, Any]:
    await client.send_json_auto_id(message)
    result: dict[str, Any] = await client.receive_json()
    return result


def _pauses(push: PushChannels) -> int:
    return push.last.commands.count(PAUSE)


def test_valid_limit() -> None:
    """A limit has at least one minute and at most its whole span."""
    assert valid_limit(30, "day") == Limit(30, "day")
    assert valid_limit(24 * 60, "day") == Limit(24 * 60, "day")
    assert valid_limit(24 * 60 + 1, "day") is None
    assert valid_limit(7 * 24 * 60, "week") == Limit(7 * 24 * 60, "week")
    assert valid_limit(0, "day") is None
    assert valid_limit(True, "day") is None
    assert valid_limit(30, "month") is None
    assert Limit(90, "week").days == 7
    assert Limit(2, "day").seconds == 120


async def test_store(hass: HomeAssistant) -> None:
    """What does not fit is left out; the rest survives a restart."""
    store: Store[dict[str, Any]] = Store(hass, 1, "storybox_plus.test.limits")
    await store.async_save(
        {
            "blocked": ["t1", 5],
            "tonies": {"t1": {"minutes": 30, "period": "day"}, "t2": {"minutes": 0}, "t3": 4},
            "boxes": {
                "b1": {"minutes": 600, "period": "week"},
                "b2": {"minutes": 9999, "period": "day"},
            },
        }
    )
    limits = Limits(store)
    await limits.async_load()
    assert limits.blocked("t1")
    assert limits.tonie("t1") == Limit(30, "day")
    assert limits.tonie("t2") is None
    assert limits.box("b1") == Limit(600, "week")
    assert limits.box("b2") is None
    await limits.async_set_blocked("t1", False)
    await limits.async_set_tonie("t1", None)
    await limits.async_set_box("b3", Limit(10, "day"))
    again = Limits(store)
    await again.async_load()
    assert not again.blocked("t1")
    assert again.tonie("t1") is None
    assert again.box("b3") == Limit(10, "day")
    await store.async_save([])  # type: ignore[arg-type]
    empty = Limits(store)
    await empty.async_load()
    assert empty.box("b1") is None


async def test_listened_counts_what_plays_now(hass: HomeAssistant) -> None:
    """Booked days in the span and the playing not booked yet, from the first midnight on."""
    clock = [datetime(2026, 11, 29, 0, 10, tzinfo=dt_util.get_default_time_zone())]
    store: Store[AnalyticsData] = Store(hass, 1, "storybox_plus.test.analytics")
    await store.async_save(
        {
            "days": {
                "2026-11-28": {"b1": {"t1": 600, "t2": 60}, "b2": {"t1": 30}},
                "2026-11-20": {"b1": {"t1": 9000}},
            }
        }
    )
    analytics = Analytics(store, lambda: clock[0])
    await analytics.async_load()
    assert analytics.listened(1, tonie_id="t1") == 0
    assert analytics.listened(7, tonie_id="t1") == 630
    assert analytics.listened(7, box_id="b1") == 660
    assert analytics.listened(7, tonie_id="t1", box_id="b2") == 30
    # Playing since yesterday 23:50: today counts from midnight only
    clock[0] = clock[0] - timedelta(minutes=20)
    analytics.observe("b1", "t1", True)
    clock[0] = clock[0] + timedelta(minutes=20)
    assert analytics.listened(1, tonie_id="t1") == 600
    assert analytics.listened(1, box_id="b1") == 600
    assert analytics.listened(1, box_id="b2") == 0
    assert analytics.listened(7, tonie_id="t2") == 60


async def test_blocked_figure_is_paused(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Paused as soon as it plays, again after a moment, never twice at once."""
    client = await hass_ws_client(hass)
    result = await _call(
        client, {"type": f"{DOMAIN}/figure/limits", "tonie_id": TONIE_ID, "blocked": True}
    )
    assert result["result"] == {"blocked": True, "limit": None}
    channel = push.last
    channel.connect()
    channel.playback(TONIE_ID)
    await hass.async_block_till_done()
    assert _pauses(push) == 1
    channel.playback(TONIE_ID, position=51.0)
    await hass.async_block_till_done()
    assert _pauses(push) == 1
    overview = await _call(client, {"type": f"{DOMAIN}/overview"})
    box = next(b for b in overview["result"]["boxes"] if b["id"] == BOX_ID)
    assert box["limit"]["reason"] == "blocked"
    classic = next(b for b in overview["result"]["boxes"] if b["id"] == CLASSIC_BOX_ID)
    assert classic["limit"] is None
    freezer.tick(timedelta(seconds=6))
    channel.playback(TONIE_ID, position=57.0)
    await hass.async_block_till_done()
    assert _pauses(push) == 2
    # Paused: nothing more to do
    channel.playback(TONIE_ID, paused=True)
    await hass.async_block_till_done()
    assert _pauses(push) == 2
    # Another figure plays on
    freezer.tick(timedelta(seconds=6))
    channel.playback(CREATIVE_ID, chapter=0)
    await hass.async_block_till_done()
    assert _pauses(push) == 2
    library = await _call(client, {"type": f"{DOMAIN}/library"})
    figure = next(t for t in library["result"]["tonies"] if t["id"] == TONIE_ID)
    assert figure["blocked"] is True
    result = await _call(
        client, {"type": f"{DOMAIN}/figure/limits", "tonie_id": TONIE_ID, "blocked": False}
    )
    assert result["result"]["blocked"] is False
    channel.playback(TONIE_ID)
    await hass.async_block_till_done()
    assert _pauses(push) == 2


async def test_figure_limit_pauses_once_used_up(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The box plays until the minute is up, then is paused when the time runs out."""
    client = await hass_ws_client(hass)
    # Far from midnight, so the day does not change on the way
    freezer.move_to(dt_util.now().replace(hour=10, minute=0))
    result = await _call(
        client,
        {
            "type": f"{DOMAIN}/figure/limits",
            "tonie_id": TONIE_ID,
            "limit_minutes": 1,
            "limit_period": "day",
        },
    )
    assert result["result"] == {
        "blocked": False,
        "limit": {"minutes": 1, "period": "day", "listened": 0},
    }
    channel = push.last
    channel.connect()
    channel.playback(TONIE_ID)
    await hass.async_block_till_done()
    assert _pauses(push) == 0
    freezer.tick(timedelta(seconds=30))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert _pauses(push) == 0
    freezer.tick(timedelta(seconds=32))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert _pauses(push) == 1
    library = await _call(client, {"type": f"{DOMAIN}/library"})
    figure = next(t for t in library["result"]["tonies"] if t["id"] == TONIE_ID)
    assert figure["limit"]["listened"] >= 60
    # Played again: paused again
    channel.playback(TONIE_ID, paused=True)
    freezer.tick(timedelta(seconds=6))
    channel.playback(TONIE_ID)
    await hass.async_block_till_done()
    assert _pauses(push) == 2
    # A longer limit lets it play
    freezer.tick(timedelta(seconds=6))
    result = await _call(
        client,
        {
            "type": f"{DOMAIN}/figure/limits",
            "tonie_id": TONIE_ID,
            "limit_minutes": 60,
            "limit_period": "week",
        },
    )
    assert result["result"]["limit"]["period"] == "week"
    channel.playback(TONIE_ID, position=60.0)
    await hass.async_block_till_done()
    assert _pauses(push) == 2
    result = await _call(
        client, {"type": f"{DOMAIN}/figure/limits", "tonie_id": TONIE_ID, "limit_minutes": None}
    )
    assert result["result"]["limit"] is None


async def test_figure_limits_refused(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """An unknown figure, nothing to change or a limit longer than its span are refused."""
    client = await hass_ws_client(hass)
    result = await _call(
        client, {"type": f"{DOMAIN}/figure/limits", "tonie_id": "nope", "blocked": True}
    )
    assert result["error"]["code"] == "unknown_figure"
    result = await _call(client, {"type": f"{DOMAIN}/figure/limits", "tonie_id": TONIE_ID})
    assert result["error"]["code"] == "invalid_format"
    result = await _call(
        client,
        {
            "type": f"{DOMAIN}/figure/limits",
            "tonie_id": TONIE_ID,
            "limit_minutes": 2000,
            "limit_period": "day",
        },
    )
    assert result["error"]["code"] == "invalid_format"


async def test_box_limit(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Kept for a Toniebox 2 only; once used up, every figure on it is paused."""
    client = await hass_ws_client(hass)
    # Far from midnight, so the day does not change on the way
    freezer.move_to(dt_util.now().replace(hour=10, minute=0))
    message = {"type": f"{DOMAIN}/box/settings", "limit_minutes": 1, "limit_period": "day"}
    result = await _call(client, {**message, "box_id": CLASSIC_BOX_ID})
    assert result["error"]["code"] == "not_supported"
    result = await _call(client, {**message, "box_id": BOX_ID, "limit_minutes": 1441})
    assert result["error"]["code"] == "invalid_format"
    result = await _call(client, {**message, "box_id": BOX_ID})
    assert result["result"]["limit"] == {
        "minutes": 1,
        "period": "day",
        "listened": 0,
        "reason": None,
    }
    channel = push.last
    channel.connect()
    channel.playback(CREATIVE_ID, chapter=0)
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=62))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert _pauses(push) == 1
    freezer.tick(timedelta(seconds=6))
    channel.playback(TONIE_ID)
    await hass.async_block_till_done()
    assert _pauses(push) == 2
    overview = await _call(client, {"type": f"{DOMAIN}/overview"})
    box = next(b for b in overview["result"]["boxes"] if b["id"] == BOX_ID)
    assert box["limit"]["reason"] == "box"
    result = await _call(
        client, {"type": f"{DOMAIN}/box/settings", "box_id": BOX_ID, "limit_minutes": None}
    )
    assert result["result"]["limit"]["minutes"] is None


async def test_limits_without_listening_time(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """Without the sums a limit counts nothing; a blocked figure is paused all the same."""
    coordinator = setup_entry.runtime_data.coordinator
    coordinator.analytics = None
    client = await hass_ws_client(hass)
    await _call(
        client,
        {
            "type": f"{DOMAIN}/figure/limits",
            "tonie_id": TONIE_ID,
            "limit_minutes": 1,
            "limit_period": "day",
        },
    )
    assert coordinator.tonie_listened(TONIE_ID) is None
    assert coordinator.box_listened(BOX_ID) is None
    assert coordinator.limit_reason(BOX_ID, TONIE_ID) is None
    await coordinator.limits.async_set_blocked(TONIE_ID, True)
    assert coordinator.limit_reason(BOX_ID, TONIE_ID) == "blocked"


async def test_pause_failure_is_logged(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    caplog: Any,
) -> None:
    """A pause the cloud refuses is noted; the next report tries again."""
    from custom_components.storybox_plus.cloud import CloudError

    coordinator = setup_entry.runtime_data.coordinator
    await coordinator.limits.async_set_blocked(TONIE_ID, True)

    async def _refuse(mac: str) -> None:
        raise CloudError("down")

    channel = push.last
    channel.async_pause = _refuse  # type: ignore[method-assign]
    channel.connect()
    channel.playback(TONIE_ID)
    await hass.async_block_till_done()
    assert "The box was not paused" in caplog.text

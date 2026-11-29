"""Blocked figures and listening limits for figures and boxes."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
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
    freezer.tick(timedelta(seconds=3))
    channel.playback(TONIE_ID, position=57.0)
    await hass.async_block_till_done()
    assert _pauses(push) == 2
    # Paused: nothing more to do
    channel.playback(TONIE_ID, paused=True)
    await hass.async_block_till_done()
    assert _pauses(push) == 2
    # Another figure plays on
    freezer.tick(timedelta(seconds=3))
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
    freezer.tick(timedelta(seconds=3))
    channel.playback(TONIE_ID)
    await hass.async_block_till_done()
    assert _pauses(push) == 2
    # A longer limit lets it play
    freezer.tick(timedelta(seconds=3))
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
        "free_at": None,
    }
    channel = push.last
    channel.connect()
    channel.playback(CREATIVE_ID, chapter=0)
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=62))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert _pauses(push) == 1
    freezer.tick(timedelta(seconds=3))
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


async def test_started_again_right_after_a_pause(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Played on within the moment no second pause is sent: it follows once that is over."""
    coordinator = setup_entry.runtime_data.coordinator
    await coordinator.limits.async_set_blocked(TONIE_ID, True)
    channel = push.last
    channel.connect()
    channel.playback(TONIE_ID)
    await hass.async_block_till_done()
    assert _pauses(push) == 1
    channel.playback(TONIE_ID, paused=True)
    freezer.tick(timedelta(seconds=1))
    channel.playback(TONIE_ID, position=52.0)
    await hass.async_block_till_done()
    assert _pauses(push) == 1
    freezer.tick(timedelta(seconds=2))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert _pauses(push) == 2


async def test_player_says_why_and_until_when(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The media player names the reason and when the figure may play again, for the card."""
    freezer.move_to(dt_util.now().replace(hour=10, minute=0, second=0))
    coordinator = setup_entry.runtime_data.coordinator
    channel = push.last
    channel.connect()
    channel.playback(TONIE_ID)
    await hass.async_block_till_done()
    player = "media_player.kinderzimmer"
    assert hass.states.get(player).attributes["limit_reason"] is None
    assert hass.states.get(player).attributes["limit_free_at"] is None
    await coordinator.limits.async_set_blocked(TONIE_ID, True)
    channel.playback(TONIE_ID, position=51.0)
    await hass.async_block_till_done()
    attributes = hass.states.get(player).attributes
    assert attributes["limit_reason"] == "blocked"
    assert attributes["limit_free_at"] is None
    await coordinator.limits.async_set_blocked(TONIE_ID, False)
    await coordinator.async_set_figure_limits(TONIE_ID, {"limit": Limit(1, "day")})
    freezer.tick(timedelta(seconds=65))
    channel.playback(TONIE_ID, position=60.0)
    await hass.async_block_till_done()
    attributes = hass.states.get(player).attributes
    assert attributes["limit_reason"] == "figure"
    tomorrow = (dt_util.now() + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    assert attributes["limit_free_at"] == tomorrow.isoformat()


async def test_free_again_once_days_drop_out(hass: HomeAssistant) -> None:
    """Over 7 days the first midnight that brings the sum below the limit counts."""
    zone = dt_util.get_default_time_zone()
    clock = [datetime(2026, 11, 29, 10, 0, tzinfo=zone)]
    store: Store[AnalyticsData] = Store(hass, 1, "storybox_plus.test.free")
    await store.async_save(
        {
            "days": {
                "2026-11-24": {"b1": {"t1": 1800}},
                "2026-11-26": {"b1": {"t1": 1200}, "b2": {"t2": 600}},
                "2026-11-29": {"b1": {"t1": 600}},
            }
        }
    )
    analytics = Analytics(store, lambda: clock[0])
    await analytics.async_load()
    # 3600 s in the span; 3000 s is the limit: the 24th must drop out (midnight of the 1st)
    assert analytics.free_at(7, 3000, tonie_id="t1") == datetime(2026, 12, 1, tzinfo=zone)
    # A limit of 1500: also the 26th must go (midnight of the 3rd)
    assert analytics.free_at(7, 1500, tonie_id="t1") == datetime(2026, 12, 3, tzinfo=zone)
    # Today itself never drops out within the span: the last midnight it can be
    assert analytics.free_at(7, 100, box_id="b1") == datetime(2026, 12, 6, tzinfo=zone)
    assert analytics.free_at(1, 60, tonie_id="t1") == datetime(2026, 11, 30, tzinfo=zone)


async def test_nothing_starts_what_may_not_play(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """Play, chapters, seeking and favourites are refused; pausing is not."""
    from homeassistant.exceptions import ServiceValidationError

    coordinator = setup_entry.runtime_data.coordinator
    channel = push.last
    channel.connect()
    channel.playback(TONIE_ID, paused=True)
    await hass.async_block_till_done()
    await coordinator.limits.async_set_blocked(TONIE_ID, True)
    player = {"entity_id": "media_player.kinderzimmer"}
    sent = len(channel.commands)
    for service, data in (
        ("media_play", {}),
        ("media_next_track", {}),
        ("media_previous_track", {}),
        ("media_seek", {"seek_position": 10}),
        (
            "play_media",
            {"media_content_type": "track", "media_content_id": f"chapter:{TONIE_ID}:0"},
        ),
    ):
        with pytest.raises(ServiceValidationError) as err:
            await hass.services.async_call(
                "media_player", service, {**player, **data}, blocking=True
            )
        assert err.value.translation_key == "limited_blocked", service
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(DOMAIN, "play_favourite", player, blocking=True)
    assert err.value.translation_key == "limited_blocked"
    client = await hass_ws_client(hass)
    result = await _call(
        client, {"type": f"{DOMAIN}/box/command", "box_id": BOX_ID, "command": "play"}
    )
    assert result["error"]["code"] == "limited_blocked"
    assert len(channel.commands) == sent
    await hass.services.async_call("media_player", "media_pause", player, blocking=True)
    assert channel.commands[-1] == PAUSE
    # Its time used up instead: the same, by its own reason
    await coordinator.limits.async_set_blocked(TONIE_ID, False)
    await coordinator.async_set_figure_limits(TONIE_ID, {"limit": Limit(1, "day")})
    assert coordinator.analytics is not None
    coordinator.analytics._days[dt_util.now().date().isoformat()] = {BOX_ID: {TONIE_ID: 120}}
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call("media_player", "media_play", player, blocking=True)
    assert err.value.translation_key == "limited_figure"
    # A repeat sends nothing either
    await coordinator._async_play_from(coordinator.data.boxes[BOX_ID], 0)
    assert channel.commands[-1] == PAUSE


async def test_listening_of_one_figure(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The figure's view gets its sums, first and last played, boxes, chapters and place."""
    client = await hass_ws_client(hass)
    freezer.move_to(dt_util.now().replace(hour=10, minute=0, second=0))
    result = await _call(client, {"type": f"{DOMAIN}/figure/listening", "tonie_id": "nope"})
    assert result["error"]["code"] == "unknown_figure"
    channel = push.last
    channel.connect()
    channel.playback(TONIE_ID, chapter=1)
    await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=3))
    result = await _call(client, {"type": f"{DOMAIN}/figure/listening", "tonie_id": TONIE_ID})
    s = result["result"]
    assert s["enabled"] is True
    assert s["totals"]["today"] == s["totals"]["all"] == 180
    assert s["playing"] is True and s["exact"] is True
    assert s["boxes"] == [{"box_id": BOX_ID, "name": s["boxes"][0]["name"], "seconds": 180}]
    assert s["chapters"][0]["chapter"] == 1 and s["chapters"][0]["seconds"] == 180
    assert len(s["days"]) == 30 and s["days"][-1]["seconds"] == 180
    # What plays is booked before the answer: its place counts it already
    assert (s["rank_30"], s["ranked_30"]) == (1, 1)
    coordinator = setup_entry.runtime_data.coordinator
    # Counting switched off: said so
    coordinator.analytics = None
    setup_entry.runtime_data.analytics = None
    result = await _call(client, {"type": f"{DOMAIN}/figure/listening", "tonie_id": TONIE_ID})
    assert result["result"]["enabled"] is False


async def test_page_and_figure_show_the_same_while_playing(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """What plays right now counts on the listening page as in the figure's tab."""
    client = await hass_ws_client(hass)
    freezer.move_to(dt_util.now().replace(hour=10, minute=0, second=0))
    channel = push.last
    channel.connect()
    channel.playback(TONIE_ID, chapter=1)
    await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=3))
    page = (await _call(client, {"type": f"{DOMAIN}/analytics", "days": 7}))["result"]
    figure = (await _call(client, {"type": f"{DOMAIN}/figure/listening", "tonie_id": TONIE_ID}))[
        "result"
    ]
    assert page["total_seconds"] == figure["totals"]["7"] == 180
    assert page["top"][0]["seconds"] == 180
    assert figure["rank_30"] == 1


async def test_midnight_and_the_favourites(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
) -> None:
    """Midnight is watched once a limit exists; the favourites start nothing blocked."""
    coordinator = setup_entry.runtime_data.coordinator
    assert coordinator._midnight_unsub is None
    await coordinator.async_set_figure_limits(TONIE_ID, {"blocked": True})
    assert coordinator._midnight_unsub is not None
    coordinator._limits_at_midnight(dt_util.now())
    channel = push.last
    channel.connect()
    channel.playback(TONIE_ID, paused=True)
    await hass.async_block_till_done()
    sent = len(channel.commands)
    box_state = coordinator.data.boxes[BOX_ID]
    await coordinator._async_steer(box_state, ("play", 1))
    assert len(channel.commands) == sent
    await coordinator._async_steer(box_state, ("pause", None))  # type: ignore[arg-type]
    assert channel.commands[-1] == PAUSE
    await hass.config_entries.async_unload(setup_entry.entry_id)
    assert coordinator._midnight_unsub is None


def test_first_and_last_across_accounts() -> None:
    """The earliest first and the latest last; on the same day a time beats a day."""
    from custom_components.storybox_plus.websocket import _better

    assert _better("2026-11-01", "2026-11-02T10:00", later=False)
    assert not _better("2026-11-03", "2026-11-02T10:00", later=False)
    assert _better("2026-11-02T10:00", "2026-11-02", later=False)
    assert _better("2026-11-02T10:00", "2026-11-02", later=True)
    assert not _better("2026-11-02", "2026-11-02T10:00", later=True)
    assert _better("2026-11-03", "2026-11-02T10:00", later=True)

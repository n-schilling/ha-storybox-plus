"""The events of a creative figure: converted, and nearly full."""

from __future__ import annotations

from typing import Any

from pytest_homeassistant.common import MockConfigEntry

from homeassistant.core import HomeAssistant

from .conftest import CREATIVE_ID, CREATIVE_NAME, HOUSEHOLD_ID, FakeCloud

CREATIVE = "event.familie_muster_creative_figure"


def _figure(cloud: FakeCloud) -> dict[str, Any]:
    figure: dict[str, Any] = cloud.main.creative_tonies[HOUSEHOLD_ID][0]
    return figure


async def _poll(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()


def _last(hass: HomeAssistant) -> tuple[str | None, dict[str, Any]]:
    state = hass.states.get(CREATIVE)
    assert state is not None
    data = {
        k: v
        for k, v in state.attributes.items()
        if k not in {"event_type", "event_types", "friendly_name", "icon"}
    }
    return state.attributes.get("event_type"), data


async def test_nothing_at_the_start(
    hass: HomeAssistant, cloud: FakeCloud, setup_entry: MockConfigEntry
) -> None:
    """The figures as they are at the start are the baseline: no event, also not on a poll."""
    await _poll(hass, setup_entry)
    state = hass.states.get(CREATIVE)
    assert state is not None
    assert state.state == "unknown"


async def test_converted_after_converting(
    hass: HomeAssistant, cloud: FakeCloud, setup_entry: MockConfigEntry
) -> None:
    """Converting, then done: one event with the chapters, the room left and no failure."""
    figure = _figure(cloud)
    figure["transcoding"] = True
    await _poll(hass, setup_entry)
    assert _last(hass)[0] is None
    figure["transcoding"] = False
    figure["chapters"].append({"id": "ch2", "title": "Two", "file": "f2", "seconds": 60})
    figure["secondsRemaining"] = 4000
    await _poll(hass, setup_entry)
    assert _last(hass) == (
        "converted",
        {
            "tonie_id": CREATIVE_ID,
            "tonie": CREATIVE_NAME,
            "chapters": 2,
            "minutes_left": 66,
            "failed": [],
        },
    )
    first = hass.states.get(CREATIVE)
    await _poll(hass, setup_entry)
    assert hass.states.get(CREATIVE) == first


async def test_converted_between_two_polls_with_a_failure(
    hass: HomeAssistant, cloud: FakeCloud, setup_entry: MockConfigEntry
) -> None:
    """A change converted between two polls counts by its chapters; a failure is named."""
    figure = _figure(cloud)
    figure["chapters"] = []
    figure["transcodingErrors"] = [{"reason": "tooLong"}]
    await _poll(hass, setup_entry)
    kind, data = _last(hass)
    assert kind == "converted"
    assert data["chapters"] == 0
    assert data["failed"] == ["tooLong"]


async def test_nearly_full_once(
    hass: HomeAssistant, cloud: FakeCloud, setup_entry: MockConfigEntry
) -> None:
    """Under 10 minutes left fires once; again only after it had more room."""
    figure = _figure(cloud)
    figure["secondsRemaining"] = 599
    figure["chaptersRemaining"] = 3
    await _poll(hass, setup_entry)
    assert _last(hass) == (
        "nearly_full",
        {"tonie_id": CREATIVE_ID, "tonie": CREATIVE_NAME, "minutes_left": 9, "chapters_left": 3},
    )
    first = hass.states.get(CREATIVE)
    figure["secondsRemaining"] = 300
    await _poll(hass, setup_entry)
    assert hass.states.get(CREATIVE) == first
    figure["secondsRemaining"] = 3000
    await _poll(hass, setup_entry)
    figure["secondsRemaining"] = 100
    await _poll(hass, setup_entry)
    again = hass.states.get(CREATIVE)
    assert again is not None
    assert first is not None
    assert again.state != first.state
    assert again.attributes["minutes_left"] == 1

"""The picture of a Toniebox 2 as an image entity."""

from __future__ import annotations

from pytest_homeassistant.common import MockConfigEntry

from homeassistant.components.image import DATA_COMPONENT
from homeassistant.core import HomeAssistant

PICTURE = "image.kinderzimmer_picture"


async def test_picture_follows_the_colour(
    hass: HomeAssistant, setup_entry: MockConfigEntry
) -> None:
    """The box's picture by its colour; a new address is a new picture, the same one is not."""
    entity = hass.data[DATA_COMPONENT].get_entity(PICTURE)
    assert entity is not None
    assert entity.image_url == "https://img.example.com/box-red.png"
    first = hass.states.get(PICTURE)
    assert first is not None
    assert first.state not in ("unknown", "unavailable")

    coordinator = setup_entry.runtime_data.coordinator
    coordinator.async_update_listeners()
    await hass.async_block_till_done()
    same = hass.states.get(PICTURE)
    assert same is not None
    assert same.state == first.state

    coordinator.box_pictures = {"red": "https://img.example.com/box-red-2.png"}
    coordinator.async_update_listeners()
    await hass.async_block_till_done()
    assert entity.image_url == "https://img.example.com/box-red-2.png"
    moved = hass.states.get(PICTURE)
    assert moved is not None
    assert moved.state > first.state


async def test_without_a_picture_unavailable(
    hass: HomeAssistant, setup_entry: MockConfigEntry
) -> None:
    """A box the cloud names no picture for has none to show."""
    coordinator = setup_entry.runtime_data.coordinator
    coordinator.box_pictures = {}
    box = next(iter(coordinator.data.boxes.values())).box
    object.__setattr__(box, "image_url", None)
    coordinator.async_update_listeners()
    await hass.async_block_till_done()
    state = hass.states.get(PICTURE)
    assert state is not None
    assert state.state == "unavailable"

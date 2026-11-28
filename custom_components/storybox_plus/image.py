"""The picture of a Toniebox 2, in its colour, as the cloud shows it."""

from __future__ import annotations

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import BoxState, StoryboxConfigEntry, StoryboxCoordinator
from .entity import BoxEntity, async_follow_boxes

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: StoryboxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the pictures of the boxes."""

    def _factory(coordinator: StoryboxCoordinator, box_state: BoxState) -> list[Entity]:
        # A Toniebox 1 gets no entities of its own
        if not box_state.box.live:
            return []
        return [BoxPicture(hass, coordinator, box_state.box.id)]

    async_follow_boxes(entry, async_add_entities, _factory)


class BoxPicture(BoxEntity, ImageEntity):
    """The picture of the box; Home Assistant fetches it once and serves it itself."""

    def __init__(self, hass: HomeAssistant, coordinator: StoryboxCoordinator, box_id: str) -> None:
        """Initialize."""
        BoxEntity.__init__(self, coordinator, box_id, "picture")
        ImageEntity.__init__(self, hass, verify_ssl=True)
        self._attr_image_url = self._url()
        self._attr_image_last_updated = dt_util.utcnow()

    def _url(self) -> str | None:
        box_state = self.box_state
        return self.coordinator.box_picture(box_state.box) if box_state else None

    @property
    def available(self) -> bool:
        """Return whether the cloud names a picture for the box."""
        return super().available and bool(self._attr_image_url)

    @callback
    def _handle_coordinator_update(self) -> None:
        """A new colour or a new address is a new picture."""
        url = self._url()
        if url != self._attr_image_url:
            self._attr_image_url = url
            self._attr_image_last_updated = dt_util.utcnow()
            self._cached_image = None
        super()._handle_coordinator_update()

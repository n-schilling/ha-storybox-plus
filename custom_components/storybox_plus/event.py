"""Events: the figure on a Toniebox 2 changes, the cloud has a notification, a creative figure."""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .cloud import CloudNotice, Tonie, TonieKind
from .const import (
    ATTR_ALBUM,
    ATTR_ALBUM_ID,
    ATTR_CHAPTERS,
    ATTR_CHAPTERS_LEFT,
    ATTR_FAILED,
    ATTR_FAVOURITE_TONIE,
    ATTR_KIND,
    ATTR_LISTS,
    ATTR_MINUTES_LEFT,
    ATTR_REASON,
    ATTR_TEXT,
    ATTR_TIME,
    ATTR_TONIE,
    ATTR_TONIE_ID,
    ATTR_TUNE,
    ATTR_TUNE_ID,
    ATTR_UPLOAD_AGAIN,
    EVENT_CONVERSION_STUCK,
    EVENT_CONVERTED,
    EVENT_FIGURE_PLACED,
    EVENT_FIGURE_REMOVED,
    EVENT_NEARLY_FULL,
    EVENT_NOTICE,
    NEARLY_FULL_SECONDS,
    TUNE_PREFIX,
)
from .coordinator import BoxState, StoryboxConfigEntry, StoryboxCoordinator
from .entity import BoxEntity, account_device_info, async_follow_boxes

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: StoryboxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the figure events of the boxes that have the push channel."""

    def _factory(coordinator: StoryboxCoordinator, box_state: BoxState) -> list[Entity]:
        if not box_state.box.live:
            return []
        return [FigureEvent(coordinator, box_state.box.id)]

    async_follow_boxes(entry, async_add_entities, _factory)
    async_add_entities([NoticeEvent(entry), CreativeFigureEvent(entry)])


class FigureEvent(BoxEntity, EventEntity):
    """Fires when a figure is placed on the box or taken off, and names it."""

    _attr_event_types = [EVENT_FIGURE_PLACED, EVENT_FIGURE_REMOVED]

    def __init__(self, coordinator: StoryboxCoordinator, box_id: str) -> None:
        """Initialize."""
        super().__init__(coordinator, box_id, "figure")

    async def async_added_to_hass(self) -> None:
        """Listen for the figure changing."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.coordinator.async_add_placement_listener(self._box_id, self._changed)
        )

    def _figure(self, tonie_id: str) -> dict[str, Any]:
        """The figure by ID, name and the user's lists it is in (None: not of the account).

        With the Tune that lies on it, by name and key (TUNE_PREFIX and its ID), and
        the creative album likewise.
        """
        tonie = self.coordinator.tonie(tonie_id)
        tune = self.coordinator.tune_on(tonie_id) if tonie else None
        album = self.coordinator.album_on(tonie_id) if tonie and tune is None else None
        return {
            ATTR_TONIE_ID: tonie_id,
            ATTR_TONIE: tonie.name if tonie else None,
            ATTR_LISTS: self.coordinator.figure_lists(tonie_id) if tonie else None,
            # Of what plays: the Tune while one lies on the figure
            ATTR_FAVOURITE_TONIE: (
                self.coordinator.favourite_figure(self.coordinator.played_id(tonie_id))
                if tonie
                else None
            ),
            ATTR_TUNE: tune.title if tune else None,
            ATTR_TUNE_ID: TUNE_PREFIX + tune.id if tune else None,
            # The creative album that lies on it, by name and key (ALBUM_PREFIX and its ID)
            ATTR_ALBUM: album.name if album else None,
            ATTR_ALBUM_ID: album.key if album else None,
        }

    @callback
    def _changed(self, before: str | None, after: str | None) -> None:
        if after is not None:
            self._trigger_event(EVENT_FIGURE_PLACED, self._figure(after))
        elif before is not None:
            self._trigger_event(EVENT_FIGURE_REMOVED, self._figure(before))
        else:
            return
        self.async_write_ha_state()


class NoticeEvent(EventEntity):
    """Fires once for every unread notification the cloud keeps for the account.

    It belongs to a device of the account, not to a box: notifications are
    about the account (figures, invitations, news).
    """

    _attr_event_types = [EVENT_NOTICE]
    _attr_has_entity_name = True
    _attr_translation_key = "notification"

    def __init__(self, entry: StoryboxConfigEntry) -> None:
        """Initialize for the account."""
        self._coordinator = entry.runtime_data.coordinator
        self._attr_unique_id = f"{entry.entry_id}_notification"
        self._attr_device_info = account_device_info(entry)

    async def async_added_to_hass(self) -> None:
        """Take the notifications, those that came before the entity first."""
        await super().async_added_to_hass()
        self.async_on_remove(self._coordinator.async_set_notice_listener(self._notice))

    @callback
    def _notice(self, notice: CloudNotice) -> None:
        tonie = self._coordinator.tonie(notice.tonie_id)
        self._trigger_event(
            EVENT_NOTICE,
            {
                ATTR_KIND: notice.kind,
                ATTR_TEXT: notice.text,
                ATTR_TIME: notice.timestamp.isoformat() if notice.timestamp else None,
                ATTR_TONIE_ID: notice.tonie_id,
                ATTR_TONIE: tonie.name if tonie else None,
                ATTR_REASON: notice.reason,
            },
        )
        self.async_write_ha_state()


def _minutes(seconds: float | None) -> int | None:
    """Whole minutes, rounded down: the room a chapter may still take."""
    return None if seconds is None else int(seconds // 60)


class CreativeFigureEvent(EventEntity):
    """Fires when a creative figure is converted, is nearly full, or has a stuck chapter.

    It compares each poll with the one before. The first data after a start
    is the baseline, so a restart repeats nothing and also misses what
    happened while Home Assistant was down. A conversion counts once the
    cloud no longer converts and the chapters differ from before or it was
    converting before: a change made in the app may be converted between
    two polls. A chapter the cloud does not finish converting is told once,
    as soon as it counts as stuck; which ones were told is kept in the store,
    so that one is told after a restart too, but only once.
    """

    _attr_event_types = [EVENT_CONVERTED, EVENT_NEARLY_FULL, EVENT_CONVERSION_STUCK]
    _attr_has_entity_name = True
    _attr_translation_key = "creative_figure"

    def __init__(self, entry: StoryboxConfigEntry) -> None:
        """Initialize for the account."""
        self._coordinator = entry.runtime_data.coordinator
        self._attr_unique_id = f"{entry.entry_id}_creative_figure"
        self._attr_device_info = account_device_info(entry)
        # Per creative figure: its chapters, whether it converts, whether it is nearly full
        self._seen: dict[str, tuple[tuple[str, ...], bool, bool]] | None = None

    async def async_added_to_hass(self) -> None:
        """Take the figures as they are now as the baseline, then follow them."""
        await super().async_added_to_hass()
        self._seen = self._snapshot()
        self.async_on_remove(self._coordinator.async_add_listener(self._compare))

    def _creative(self) -> list[Tonie]:
        data = self._coordinator.data
        tonies = data.tonies.values() if data else ()
        return [t for t in tonies if t.kind is TonieKind.CREATIVE]

    def _snapshot(self) -> dict[str, tuple[tuple[str, ...], bool, bool]]:
        return {
            t.id: (
                tuple(c.id for c in t.chapters),
                t.transcoding,
                t.seconds_remaining is not None and t.seconds_remaining < NEARLY_FULL_SECONDS,
            )
            for t in self._creative()
        }

    @callback
    def _compare(self) -> None:
        # Each event is written on its own, so none hides another
        before = self._seen or {}
        now = self._snapshot()
        self._seen = now
        tonies = {t.id: t for t in self._creative()}
        for tonie in tonies.values():
            stuck = self._coordinator.stuck_chapters(tonie)
            if not (new := self._coordinator.conversions.untold(stuck)):
                continue
            self._trigger_event(
                EVENT_CONVERSION_STUCK,
                {
                    ATTR_TONIE_ID: tonie.id,
                    ATTR_TONIE: tonie.name,
                    ATTR_CHAPTERS: [c.title for c in tonie.chapters if c.id in new],
                    ATTR_UPLOAD_AGAIN: all(stuck[c] for c in new),
                },
            )
            self.async_write_ha_state()
        for tonie_id, (chapters, converting, full) in now.items():
            if (was := before.get(tonie_id)) is None:
                continue
            tonie = tonies[tonie_id]
            if not converting and (was[1] or chapters != was[0]):
                self._trigger_event(
                    EVENT_CONVERTED,
                    {
                        ATTR_TONIE_ID: tonie_id,
                        ATTR_TONIE: tonie.name,
                        ATTR_CHAPTERS: len(tonie.chapters),
                        ATTR_MINUTES_LEFT: _minutes(tonie.seconds_remaining),
                        ATTR_FAILED: list(tonie.transcoding_errors),
                    },
                )
                self.async_write_ha_state()
            if full and not was[2]:
                self._trigger_event(
                    EVENT_NEARLY_FULL,
                    {
                        ATTR_TONIE_ID: tonie_id,
                        ATTR_TONIE: tonie.name,
                        ATTR_MINUTES_LEFT: _minutes(tonie.seconds_remaining),
                        ATTR_CHAPTERS_LEFT: tonie.chapters_remaining,
                    },
                )
                self.async_write_ha_state()

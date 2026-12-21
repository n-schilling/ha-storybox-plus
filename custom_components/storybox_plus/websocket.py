"""The WebSocket commands of the page.

For administrators only: the page shows the whole account, the figures and
the listening statistics, and changes the chapters of creative figures.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Coroutine
from datetime import timedelta
import functools
import logging
from pathlib import Path
from typing import Any

import probatio

from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.components.websocket_api import async_register_command
from homeassistant.components.websocket_api.connection import ActiveConnection
from homeassistant.components.websocket_api.decorators import (
    async_response,
    require_admin,
    websocket_command,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.hassio import is_hassio
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from . import bedtime, collection, export, fetcher, speech, upload
from .albums import (
    AGE_MAX,
    GENRE_MAX,
    LANGUAGE,
    NAME_MAX as ALBUM_NAME_MAX,
    Album,
    AlbumError,
    read_image,
)
from .cloud import (
    ALARM_TONES,
    SLEEP_TIMER_MAX_MINUTES,
    VOLUME_LEVELS,
    WEEKDAYS,
    Alarm,
    BedtimeSchedule,
    CloudError,
    Member,
    Playback,
    Tonie,
    TonieKind,
    Tune,
)
from .cloud.models import SETTING_FIELDS
from .const import (
    ALBUM_PREFIX,
    AUDIO_TYPES,
    BUILD_FILE,
    DOMAIN,
    OWN_KEYS,
    TESTED_BACKEND_RELEASE,
    TUNE_PREFIX,
)
from .coordinator import (
    BoxError,
    BoxState,
    ChapterError,
    CloudState,
    StoryboxConfigEntry,
    StoryboxCoordinator,
    box_owner,
    setting_supported,
    tonie_owner,
)
from .favourites import MODES as FAVOURITE_MODES
from .fetcher import FetchCancelled, FetcherError, FetcherUnavailable
from .ids import box_unique_id
from .limits import MAX_MINUTES, PERIODS, Limit, valid_limit
from .lists import NAME_MAX, ListError
from .log import LEVELS, MAX_CAPTURE_HOURS, MAX_DAYS, async_get_log
from .night import NightMode
from .preferences import (
    ANALYTICS_DAYS,
    FETCH_MAX_MB,
    KEEP_AWAKE_MODES,
    PRESENCE_DOMAINS,
    PRESENCE_LAG,
)
from .repeat import MODES
from .suggest import choices

_LOGGER = logging.getLogger(__name__)

DATA_WEBSOCKET: HassKey[bool] = HassKey(f"{DOMAIN}_websocket")
DATA_ABOUT: HassKey[dict[str, str | None]] = HassKey(f"{DOMAIN}_about")

# What the page is told when a chapter change is refused
_CHAPTER_MESSAGES = {
    "unknown_figure": "The figure is not in any account",
    "not_creative": "Only creative figures can be changed here",
    "unknown_chapter": "The chapter list names chapters the figure does not have",
    "unknown_file": "The uploaded file is not there any more",
    "empty_file": "The uploaded file is empty",
    "fetcher_missing": "The Media Fetcher app is not installed or not running",
    "speech_missing": "No voice for texts is set up in Home Assistant",
    "invalid_url": "Only web links (http or https) can be fetched",
    "not_lockable": "Only bought figures and discs are locked to a household",
    "unknown_tune": "The account has no such Tune",
    "unsuitable_tune": "The Tune does not fit this figure",
    "no_tune": "No Tune lies on this figure",
    "tune_on": "A Tune lies on the figure; take it off first",
    "tune_not_changed": "The cloud took the Tune change but does not show it yet",
    "chapter_missing": "The cloud answered, but the chapter is not on the figure",
    "unknown_album": "The account has no such creative album",
    "no_album": "No creative album lies on this figure",
    "album_on": "A creative album lies on the figure; take it off first",
    "album_busy": "A creative album is being laid on the figure",
    "empty_album": "The creative album has no files",
    "missing_items": "Files of the creative album are no longer in the library",
    "not_audio": "The cloud takes only the audio formats my.tonies.com lists",
    "nothing_stuck": "No chapter of the figure waits for a conversion the library could redo",
}


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    """Register the commands once per run of Home Assistant."""
    if DATA_WEBSOCKET in hass.data:
        return
    hass.data[DATA_WEBSOCKET] = True
    async_register_command(hass, websocket_overview)
    async_register_command(hass, websocket_library)
    async_register_command(hass, websocket_analytics)
    async_register_command(hass, websocket_arrange_chapters)
    async_register_command(hass, websocket_add_chapter)
    async_register_command(hass, websocket_add_link)
    async_register_command(hass, websocket_add_text)
    async_register_command(hass, websocket_add_from_collection)
    async_register_command(hass, websocket_upload_again)
    async_register_command(hass, websocket_collection_add)
    async_register_command(hass, websocket_collection_rename)
    async_register_command(hass, websocket_collection_remove)
    async_register_command(hass, websocket_collection_export)
    async_register_command(hass, websocket_upload_access)
    async_register_command(hass, websocket_upload_allowed)
    async_register_command(hass, websocket_fetcher_set)
    async_register_command(hass, websocket_refresh_figure)
    async_register_command(hass, websocket_set_favourites)
    async_register_command(hass, websocket_star)
    async_register_command(hass, websocket_favourite_figure)
    async_register_command(hass, websocket_refresh)
    async_register_command(hass, websocket_box_favourites)
    async_register_command(hass, websocket_cloud_check)
    async_register_command(hass, websocket_update_figure)
    async_register_command(hass, websocket_figure_volume)
    async_register_command(hass, websocket_figure_lock)
    async_register_command(hass, websocket_figure_limits)
    async_register_command(hass, websocket_figure_listening)
    async_register_command(hass, websocket_figure_tune)
    async_register_command(hass, websocket_album_create)
    async_register_command(hass, websocket_album_update)
    async_register_command(hass, websocket_album_image)
    async_register_command(hass, websocket_album_remove)
    async_register_command(hass, websocket_figure_album)
    async_register_command(hass, websocket_shuffle_on_swap)
    async_register_command(hass, websocket_preferences)
    async_register_command(hass, websocket_box_repeat)
    async_register_command(hass, websocket_box_keep_awake)
    async_register_command(hass, websocket_log)
    async_register_command(hass, websocket_log_set)
    async_register_command(hass, websocket_rename_household)
    async_register_command(hass, websocket_box_command)
    async_register_command(hass, websocket_redeem_token)
    async_register_command(hass, websocket_save_schedule)
    async_register_command(hass, websocket_delete_schedule)
    async_register_command(hass, websocket_set_wake_up_light)
    async_register_command(hass, websocket_clear_wake_up_light)
    async_register_command(hass, websocket_box_settings)
    async_register_command(hass, websocket_night_mode)
    async_register_command(hass, websocket_list_create)
    async_register_command(hass, websocket_list_update)
    async_register_command(hass, websocket_list_delete)
    async_register_command(hass, websocket_list_assign)


def _loaded_entries(hass: HomeAssistant) -> list[StoryboxConfigEntry]:
    entries: list[StoryboxConfigEntry] = hass.config_entries.async_entries(DOMAIN)
    return [e for e in entries if e.state is ConfigEntryState.LOADED]


def _entry_for_tonie(hass: HomeAssistant, tonie_id: str) -> StoryboxConfigEntry | None:
    """Return the account that owns the figure."""
    return next(
        (e for e in _loaded_entries(hass) if tonie_id in e.runtime_data.coordinator.data.tonies),
        None,
    )


def _entry_for_content(hass: HomeAssistant, content_id: str) -> StoryboxConfigEntry | None:
    """Return the account of a figure, or of a Tune by what its stars are kept under."""
    if not content_id.startswith(OWN_KEYS):
        return _entry_for_tonie(hass, content_id)
    return next(
        (e for e in _loaded_entries(hass) if e.runtime_data.coordinator.content(content_id)),
        None,
    )


def _on_box(data: CloudState, tonie_id: str) -> str | None:
    return next((b.box.id for b in data.boxes.values() if b.tonie_id == tonie_id), None)


def _tonie_dict(
    tonie: Tonie,
    on_box: str | None,
    favourites: dict[str, Any] | None = None,
    volume: int | None = None,
    favourite_figure: bool = False,
    stuck: dict[str, bool] | None = None,
) -> dict[str, Any]:
    stuck = stuck or {}
    return {
        "id": tonie.id,
        "household_id": tonie.household_id,
        "kind": tonie.kind.value,
        "name": tonie.name,
        "series": tonie.series,
        "image_url": tonie.image_url,
        "language": tonie.language,
        "locked": tonie.locked,
        "seconds": tonie.seconds,
        "chapters": [
            {
                "id": c.id,
                "title": c.title,
                "seconds": c.seconds,
                "transcoding": c.transcoding,
                # The cloud does not finish converting it; True: the library can upload it again
                **({"stuck": stuck[c.id]} if c.id in stuck else {}),
            }
            for c in tonie.chapters
        ],
        "seconds_remaining": tonie.seconds_remaining,
        "chapters_remaining": tonie.chapters_remaining,
        "transcoding": tonie.transcoding,
        "transcoding_errors": list(tonie.transcoding_errors),
        "live": tonie.live,
        "on_box": on_box,
        "favourites": favourites,
        # The whole figure marked as a favourite
        "favourite_figure": favourite_figure,
        "volume": volume,
        # Bought figures only: genre (key and title) and the age it is meant from
        "genre": (
            {"key": tonie.genre_key, "title": tonie.genre_title or tonie.genre_key}
            if tonie.genre_key
            else None
        ),
        "min_age": tonie.min_age,
    }


def _tune_dict(tune: Tune, coordinator: StoryboxCoordinator) -> dict[str, Any]:
    return {
        "id": tune.id,
        "title": tune.title,
        "image_url": tune.image_url,
        "series": tune.series,
        "seconds": tune.seconds,
        "remaining": tune.remaining,
        "assigned": list(tune.assigned),
        "suitable": coordinator.tune_fits(tune),
        # What it stands as among the figures (see _tune_figure)
        "key": TUNE_PREFIX + tune.id,
    }


def _tune_figure(tune: Tune, coordinator: StoryboxCoordinator) -> dict[str, Any]:
    """A Tune among the figures of the library, as a bought figure of its own kind."""
    played = coordinator.tune_as_tonie(tune)
    favourites = coordinator.favourites
    return {
        **_tonie_dict(
            played,
            # The box the figure it lies on stands on
            next(filter(None, (_on_box(coordinator.data, c) for c in tune.assigned)), None),
            favourites.describe(played),
            coordinator.volumes.get(played.id),
            favourites.figure(played.id),
        ),
        "kind": "tune",
        "household_id": None,
        "tune_id": tune.id,
        "remaining": tune.remaining,
        "assigned": list(tune.assigned),
        "suitable": coordinator.tune_fits(tune),
        "shuffle_on_swap": False,
        **_figure_limits(coordinator, played.id),
    }


def _album_dict(
    album: Album, coordinator: StoryboxCoordinator, entry: StoryboxConfigEntry
) -> dict[str, Any]:
    """A creative album of an account: its files and where it lies, as the page edits it."""
    library = coordinator.hass.data.get(collection.DATA_COLLECTION)
    states = {t: coordinator.album_state(t) for t in coordinator.albums.placed_on(album.id)}
    return {
        "id": album.id,
        "entry_id": entry.entry_id,
        # What it stands as among the figures (see _album_figure)
        "key": album.key,
        "name": album.name,
        "image_url": album.image_url,
        "items": list(album.items),
        # Files of the album the library no longer has: it cannot be laid on until they leave
        "missing": [i for i in album.items if library is None or library.item(i) is None],
        "genre": {"key": album.genre_key, "title": album.genre_title or album.genre_key}
        if album.genre_key
        else None,
        "min_age": album.min_age,
        "language": album.language,
        # The figures it was put on: "current", "outdated" (changed since), "changed"
        # (their chapters were changed elsewhere)
        "placed": {t: state[1] for t, state in states.items() if state is not None},
    }


def _album_figure(album: Album, coordinator: StoryboxCoordinator) -> dict[str, Any]:
    """A creative album among the figures of the library, as a bought figure of its own kind."""
    played = coordinator.album_as_tonie(album)
    favourites = coordinator.favourites
    holding = coordinator.album_figures(album.id)
    stuck_items, stuck_on = coordinator.album_stuck(album)
    return {
        **_tonie_dict(
            played,
            next(filter(None, (_on_box(coordinator.data, c) for c in holding)), None),
            favourites.describe(played),
            coordinator.volumes.get(played.id),
            favourites.figure(played.id),
            dict.fromkeys(stuck_items, True),
        ),
        # The creative figures holding it whose chapters do not finish converting
        "stuck_on": stuck_on,
        "kind": "album",
        "household_id": None,
        "album_id": album.id,
        # The account that keeps it
        "entry_id": coordinator.config_entry.entry_id,
        "own_image": album.image_url is not None,
        "assigned": holding,
        "shuffle_on_swap": False,
        **_figure_limits(coordinator, played.id),
    }


def _figure_answer(coordinator: StoryboxCoordinator, tonie: Tonie) -> dict[str, Any]:
    """A changed figure as the page shows it, with its volume, shuffling and limits."""
    return {
        **_tonie_dict(
            tonie,
            _on_box(coordinator.data, tonie.id),
            coordinator.stars(tonie.id).describe(tonie),
            coordinator.volumes.get(tonie.id),
            coordinator.stars(tonie.id).figure(tonie.id),
            coordinator.stuck_chapters(tonie),
        ),
        "shuffle_on_swap": coordinator.shuffles.enabled(tonie.id),
        **_figure_limits(coordinator, tonie.id),
    }


def _figure_limits(coordinator: StoryboxCoordinator, tonie_id: str) -> dict[str, Any]:
    """Whether a figure is blocked, and its limit with the seconds it played in the span."""
    limit = coordinator.limits.tonie(tonie_id)
    return {
        "blocked": coordinator.limits.blocked(tonie_id),
        "limit": (
            {**limit.as_dict(), "listened": coordinator.tonie_listened(tonie_id)} if limit else None
        ),
    }


def _box_limit(coordinator: StoryboxCoordinator, box_state: BoxState) -> dict[str, Any] | None:
    """The limit of a Toniebox 2 with the seconds it played in the span, and why it may not play."""
    box_id = box_state.box.id
    limit = coordinator.limits.box(box_id)
    tonie_id = box_state.tonie_id
    # Why the figure on the box may not play now (blocked, figure, box) and from when it may,
    # as far as this account counts the box: the one that enforces it
    reason, free = (
        coordinator.limit_status(box_id, tonie_id)
        if tonie_id and coordinator.counts_box(box_id)
        else (None, None)
    )
    return {
        "minutes": limit.minutes if limit else None,
        "period": limit.period if limit else None,
        "listened": coordinator.box_listened(box_id),
        "reason": reason,
        "free_at": free.isoformat() if free else None,
    }


def _chapter_list(
    tonie: Tonie | None, favourites: tuple[int, ...] | None = ()
) -> list[dict[str, Any]]:
    """The chapters by name and length; favourites None: which have a star is not known."""
    return (
        [
            {
                "title": c.title or None,
                "seconds": c.seconds,
                "favourite": None if favourites is None else i in favourites,
            }
            for i, c in enumerate(tonie.chapters)
        ]
        if tonie
        else []
    )


def _box_favourites(
    coordinator: StoryboxCoordinator, box_state: BoxState, tonie: Tonie | None
) -> dict[str, Any] | None:
    """The favourites of the figure on a Toniebox 2 and how they play on it now."""
    chapters = coordinator.playing_stars(tonie)
    if tonie is None or chapters is None or not box_state.box.live:
        return None
    suspended = coordinator.runs(box_state.box.id).suspended(box_state.box.id, tonie.id)
    plan = coordinator.favourite_plan(box_state, tonie.id)
    return {
        "chapters": list(chapters),
        # The mode at work ("first", "random", "only"); None while nothing is steered
        "mode": plan.mode if plan and not suspended else None,
        # The mode that would be at work if the figure did not play everything
        "paused_mode": plan.mode if plan and suspended else None,
        "suspended": suspended,
    }


def _playback_dict(
    coordinator: StoryboxCoordinator,
    box_state: BoxState,
    tonie_id: str,
    play: Playback | None,
) -> dict[str, Any]:
    """What plays on a box: the figure, and the Tune on it whose chapters play then."""
    tonie = coordinator.tonie(tonie_id)
    played = coordinator.content(tonie_id)
    tune = coordinator.tune_on(tonie_id)
    album = coordinator.album_playing(tonie_id)
    chapter = play.chapter if play else None
    chapters = played.chapters if played else ()
    return {
        "tonie_id": tonie_id,
        "tonie_name": tonie.name if tonie else None,
        # The Tune that lies on the figure, and what its stars are kept under
        "tune_title": tune.title if tune else None,
        "content_id": played.id if played else tonie_id,
        "image_url": tonie.image_url if tonie else None,
        # The Tune's picture: the player shows half of each
        "tune_image_url": tune.image_url if tune else None,
        # The creative album that lies on it: the player names only the album, and shows
        # half of its picture where it has one; "outdated": it changed since it was laid on
        "album_title": album[0].name if album else None,
        "album_image_url": album[0].image_url if album else None,
        "album_outdated": album[1] if album else None,
        "chapter": chapter,
        "chapter_title": (
            chapters[chapter].title
            if chapter is not None and 0 <= chapter < len(chapters)
            else None
        ),
        "chapters": len(chapters) if played else None,
        # For the page's chapter list: every chapter by name and length, and its star
        "chapter_list": _chapter_list(played, coordinator.playing_stars(tonie)),
        "favourites": _box_favourites(coordinator, box_state, tonie),
        # What plays (the figure or its Tune) as a favourite as a whole
        "favourite_figure": coordinator.favourite_figure(played.id) if played else None,
        "playing": play.playing if play else False,
        "paused": play.paused if play else None,
        "ended": play.ended if play else None,
        "position": play.position if play else None,
        "duration": play.duration if play else None,
        "received_at": play.received_at.isoformat() if play else None,
    }


def _box_dict(
    entry: StoryboxConfigEntry, coordinator: StoryboxCoordinator, box_state: BoxState
) -> dict[str, Any]:
    box = box_state.box
    playback: dict[str, Any] | None = None
    play = box_state.playback
    if play is not None and play.tonie_id is not None:
        playback = _playback_dict(coordinator, box_state, play.tonie_id, play)
    elif box.placed_tonie_id is not None and play is None:
        playback = _playback_dict(coordinator, box_state, box.placed_tonie_id, None)
    household = coordinator.data.households.get(box.household_id)
    return {
        "id": box.id,
        "entry_id": entry.entry_id,
        "name": box.name,
        "household": household.name if household else None,
        "generation": box.generation.value,
        "image_url": coordinator.box_picture(box),
        "firmware": box.firmware,
        "online": box_state.online,
        # A Toniebox 1 only: the entity its online state and active time come from
        "presence_entity": coordinator.presence_entity(box),
        # The minutes taken off each stretch of its active time
        "presence_lag": None if box.live else entry.runtime_data.preferences.presence_lag(box.id),
        "last_seen": box.last_seen.isoformat() if box.last_seen else None,
        "battery": box_state.battery.percent if box_state.battery else None,
        "charging": box_state.battery.charging if box_state.battery else None,
        "volume": box_state.volume.level if box_state.volume else None,
        "volume_max": VOLUME_LEVELS,
        "volume_percent": box_state.volume.percent if box_state.volume else None,
        "headphones": (
            {
                "connected": box_state.headphones.connected,
                "kind": box_state.headphones.kind,
                "battery": box_state.headphones.battery,
            }
            if box_state.headphones and box_state.online is not False
            else None
        ),
        "sleep_timer": (
            {
                "state": box_state.sleep_timer.state,
                # The alarm the box carries, as it reports it
                "alarm": _alarm_dict(box_state.sleep_timer.alarm),
                "until": (
                    box_state.sleep_timer.until.isoformat() if box_state.sleep_timer.until else None
                ),
            }
            if box_state.sleep_timer
            else None
        ),
        # The tone the box's alarm rings right now
        "ringing": box_state.ringing,
        "playback": playback,
        # A Toniebox 2 only: the figure on it repeats ("all") or one chapter of it ("one")
        "repeat": coordinator.repeat_mode(box.id),
        # A Toniebox 2 only: the player's button "keep awake" (mode, on, active); None without it
        "keep_awake": coordinator.keep_awake(box.id) if box.live else None,
        "battery_stats": coordinator.battery_stats.summary(box.id) if box.live else None,
        # How long the battery lasts from now, by the past charges; not while charging
        "battery_remaining_hours": (
            coordinator.battery_stats.remaining_hours(box.id, box_state.battery.percent)
            if box.live
            and box_state.battery is not None
            and not box_state.battery.charging
            and box_state.online is not False
            else None
        ),
        "bedtime": _bedtime_dict(coordinator, box_state),
        "settings": _settings_dict(box_state),
        "night": _night_dict(coordinator, box_state),
        # A Toniebox 2 only: its listening limit
        "limit": _box_limit(coordinator, box_state) if box.live else None,
        "entities": _box_entities(entry, coordinator, box_state),
    }


def _box_entities(
    entry: StoryboxConfigEntry, coordinator: StoryboxCoordinator, box_state: BoxState
) -> dict[str, str | None]:
    """The entity IDs automations need of a box: its media player, figure event and battery."""
    registry = er.async_get(coordinator.hass)
    box_id = box_state.box.id
    return {
        "player": registry.async_get_entity_id(
            "media_player", DOMAIN, box_unique_id(entry, box_id)
        ),
        "figure": registry.async_get_entity_id(
            "event", DOMAIN, box_unique_id(entry, box_id, "figure")
        ),
        "battery": registry.async_get_entity_id(
            "sensor", DOMAIN, box_unique_id(entry, box_id, "battery")
        ),
    }


def _night_dict(coordinator: StoryboxCoordinator, box_state: BoxState) -> dict[str, Any] | None:
    """The night mode of a Toniebox 2's light ring and the phase it is in now."""
    if not box_state.box.live:
        return None
    mode = coordinator.night_modes.get(box_state.box.id)
    return {
        "mode": mode.as_dict() if mode else None,
        "phase": coordinator.night_phase(box_state),
    }


def _settings_dict(box_state: BoxState) -> dict[str, Any]:
    """The settings the box has and the cloud named, with the read-only state beside them."""
    box = box_state.box
    values = {
        name: getattr(box.settings, name)
        for name in SETTING_FIELDS
        if setting_supported(box, name) and getattr(box.settings, name) is not None
    }
    return {
        "values": values,
        "offline_mode": box.settings.offline_mode,
        "applied": box.settings.settings_applied,
    }


def _schedule_dict(schedule: BedtimeSchedule) -> dict[str, Any]:
    alarm = schedule.alarm
    return {
        "id": schedule.id,
        "name": schedule.name,
        "sleep_time": schedule.sleep_time,
        "wakeup_time": schedule.wakeup_time,
        "days": list(schedule.days),
        "enabled": schedule.enabled,
        "alarm_enabled": schedule.alarm_enabled,
        "alarm_tone": alarm.tone,
        "alarm_volume": alarm.volume,
        "alarm_morning_light": alarm.morning_light,
    }


def _bedtime_dict(coordinator: StoryboxCoordinator, box_state: BoxState) -> dict[str, Any] | None:
    """The schedules of a box that rings alarms, the next wake-up and whether it is armed."""
    if not box_state.box.alarm_capable:
        return None
    schedules = box_state.schedules
    upcoming = coordinator.next_alarm(box_state)
    light = coordinator.wake_up_light(box_state.box.id)
    return {
        # None: the schedules could not be read yet
        "schedules": None if schedules is None else [_schedule_dict(s) for s in schedules],
        "wake_up_light": (
            {
                # The box's own time, as the page shows and takes it
                "at": light.at.astimezone(coordinator.now_at(box_state.box).tzinfo).isoformat(),
                "tone": light.alarm.tone,
                "volume": light.alarm.volume,
                "morning_light": light.alarm.morning_light,
            }
            if light
            else None
        ),
        "next_alarm": (
            {
                "at": upcoming.at.isoformat(),
                # None: the wake-up light
                "schedule_id": upcoming.schedule.id if upcoming.schedule else None,
                "armed": bedtime.armed_for(box_state.sleep_timer, upcoming.at),
                "due": coordinator.due_alarm(box_state.box.id) is not None,
                **(_alarm_dict(upcoming.alarm) or {}),
            }
            if upcoming
            else None
        ),
    }


def _alarm_dict(alarm: Alarm | None) -> dict[str, Any] | None:
    if alarm is None:
        return None
    return {"tone": alarm.tone, "volume": alarm.volume, "morning_light": alarm.morning_light}


async def _about(hass: HomeAssistant) -> dict[str, str | None]:
    """The version the page shows at its bottom, and the commit of a test deployment.

    The version is the manifest's; only scripts/deploy.sh writes a commit,
    so a release shows none.
    """
    if (about := hass.data.get(DATA_ABOUT)) is None:
        integration = await async_get_integration(hass, DOMAIN)
        commit = await hass.async_add_executor_job(_read_commit)
        about = hass.data[DATA_ABOUT] = {"version": str(integration.version), "commit": commit}
    return about


def _read_commit() -> str | None:
    try:
        return (Path(__file__).parent / BUILD_FILE).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def _member_dict(member: Member) -> dict[str, Any]:
    return {
        "id": member.id,
        "name": member.display_name,
        "first_name": member.first_name,
        "last_name": member.last_name,
        "email": member.email,
        "role": member.role,
        "self": member.is_self,
    }


def _lists_of(entry: StoryboxConfigEntry) -> list[dict[str, Any]]:
    """The lists of an account with the figures it has; one that left shows no more."""
    coordinator = entry.runtime_data.coordinator
    known = {
        *coordinator.data.tonies,
        *(t.id for t in coordinator.own_contents()),
    }
    return entry.runtime_data.lists.describe(known)


def _entry_extras(entry: StoryboxConfigEntry) -> dict[str, Any]:
    """The page's settings of an account and the version its cloud runs."""
    coordinator = entry.runtime_data.coordinator
    return {
        "households": [
            {
                "id": h.id,
                "name": h.name,
                "members": (
                    None
                    if h.id not in coordinator.members
                    else [_member_dict(m) for m in coordinator.members[h.id]]
                ),
            }
            for h in coordinator.data.households.values()
        ],
        "preferences": entry.runtime_data.preferences.as_dict(),
        # The user's lists, each with the figures of the account in it
        "lists": _lists_of(entry),
        # The voice that speaks texts while none is chosen: Piper, if it is set up
        "speech_auto": speech.find_piper(coordinator.hass),
        "cloud": {
            "version": coordinator.backend_version,
            "release": coordinator.backend_release,
            "tested": TESTED_BACKEND_RELEASE,
            "matches": coordinator.backend_tested,
            # What the last check of the interface found, and against which release
            "check": entry.runtime_data.preferences.cloud_check,
        },
    }


@require_admin
@websocket_command({probatio.Required("type"): f"{DOMAIN}/overview"})
@async_response
async def websocket_overview(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return the accounts and their boxes with the live state, and the version for the page."""
    all_entries: list[StoryboxConfigEntry] = hass.config_entries.async_entries(DOMAIN)
    boxes: list[dict[str, Any]] = []
    push_connected = False
    for entry in _loaded_entries(hass):
        coordinator = entry.runtime_data.coordinator
        push_connected = push_connected or coordinator.data.push_connected
        # A box shared by two accounts of one household shows once
        boxes.extend(
            _box_dict(entry, coordinator, b)
            for b in coordinator.data.boxes.values()
            if box_owner(hass, b.box.id) is entry
        )
    connection.send_result(
        msg["id"],
        {
            "entries": [
                {
                    "entry_id": e.entry_id,
                    "title": e.title,
                    "loaded": e.state is ConfigEntryState.LOADED,
                    **(_entry_extras(e) if e.state is ConfigEntryState.LOADED else {}),
                }
                for e in all_entries
            ],
            "push_connected": push_connected,
            "boxes": boxes,
            "about": await _about(hass),
            # Who may upload into the library from other devices, a setting of the integration
            "upload_access": hass.data[upload.DATA_UPLOAD].access,
            # Where the Media Fetcher app answers without the Supervisor; none with it
            "fetcher_setting": _fetcher_setting(hass),
        },
    )


@require_admin
@websocket_command({probatio.Required("type"): f"{DOMAIN}/library"})
@async_response
async def websocket_library(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return the households and figures of all accounts, and whether links can be fetched."""
    households: list[dict[str, Any]] = []
    tonies: list[dict[str, Any]] = []
    owned: list[Tonie] = []
    tunes: list[dict[str, Any]] = []
    seen_tunes: set[str] = set()
    albums: list[dict[str, Any]] = []
    for entry in _loaded_entries(hass):
        data = entry.runtime_data.coordinator.data
        owned.extend(t for t in data.tonies.values() if tonie_owner(hass, t.id) is entry)
        households.extend(
            {"id": h.id, "name": h.name, "entry_id": entry.entry_id}
            for h in data.households.values()
            if h.id not in {known["id"] for known in households}
        )
        favourites = entry.runtime_data.favourites
        volumes = entry.runtime_data.volumes
        shuffles = entry.runtime_data.shuffles
        coordinator = entry.runtime_data.coordinator
        tonies.extend(
            {
                **_tonie_dict(
                    t,
                    _on_box(data, t.id),
                    favourites.describe(t),
                    volumes.get(t.id),
                    favourites.figure(t.id),
                    coordinator.stuck_chapters(t),
                ),
                "shuffle_on_swap": shuffles.enabled(t.id),
                **_figure_limits(coordinator, t.id),
            }
            for t in data.tonies.values()
            # A figure of a household shared by two accounts shows once
            if tonie_owner(hass, t.id) is entry
        )
        # A Tune two accounts of one household both see shows once, under the first
        new_tunes = [t for t in coordinator.tunes or () if t.id not in seen_tunes]
        seen_tunes.update(t.id for t in new_tunes)
        tunes.extend(_tune_dict(t, coordinator) for t in new_tunes)
        # The bought Tunes stand among the figures, a kind of their own
        tonies.extend(_tune_figure(t, coordinator) for t in new_tunes)
        # So do the creative albums of the account
        albums.extend(_album_dict(a, coordinator, entry) for a in coordinator.albums.all())
        tonies.extend(_album_figure(a, coordinator) for a in coordinator.albums.all())
    tonies.sort(key=lambda t: str(t["name"]).lower())
    items, found = await asyncio.gather(_collection(hass), fetcher.async_find(hass))
    connection.send_result(
        msg["id"],
        {
            "households": households,
            "tonies": tonies,
            # The genres, ages and languages the figures carry, as the suggestion offers them
            "choices": choices(
                [
                    *owned,
                    *(
                        t
                        for e in _loaded_entries(hass)
                        for t in e.runtime_data.coordinator.own_contents()
                    ),
                ]
            ),
            "tunes": tunes,
            "albums": albums,
            "collection": items,
            # Who may upload into the library from other devices
            "upload_access": hass.data[upload.DATA_UPLOAD].access,
            # The page offers links only while the Media Fetcher app is there,
            # chapters from text only while the voice of an account can speak
            "fetcher": found is not None,
            "speech": any(
                speech.find_engine(hass, e.runtime_data.preferences.speech_engine) is not None
                for e in _loaded_entries(hass)
            ),
        },
    )


# ---------------------------------------------------------------- chapters


def _chapter_message(err: ChapterError) -> str:
    return err.text or _CHAPTER_MESSAGES.get(err.code, err.code)


async def _answer_with_figure(
    connection: ActiveConnection,
    msg: dict[str, Any],
    coordinator: StoryboxCoordinator,
    change: Coroutine[Any, Any, Tonie],
) -> None:
    """Run a change to a creative figure and answer with the figure as the cloud left it."""
    try:
        tonie = await change
    except ChapterError as err:
        connection.send_error(msg["id"], err.code, _chapter_message(err))
    except CloudError as err:
        connection.send_error(msg["id"], "cloud_error", str(err))
    else:
        connection.send_result(msg["id"], _figure_answer(coordinator, tonie))


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/chapters/arrange",
        probatio.Required("tonie_id"): str,
        probatio.Required("chapters"): [str],
        probatio.Optional("titles"): {
            str: probatio.All(str, probatio.Strip, probatio.Length(min=1, max=128))
        },
    }
)
@async_response
async def websocket_arrange_chapters(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Keep only the named chapters of a creative figure, in the given order."""
    entry = _entry_for_tonie(hass, msg["tonie_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_figure", _CHAPTER_MESSAGES["unknown_figure"])
        return
    coordinator = entry.runtime_data.coordinator
    await _answer_with_figure(
        connection,
        msg,
        coordinator,
        coordinator.async_arrange_chapters(msg["tonie_id"], msg["chapters"], msg.get("titles")),
    )


def _read_upload(hass: HomeAssistant, file_id: str) -> tuple[bytes, str]:
    """Take the file the page uploaded to Home Assistant; it is deleted afterwards."""
    with process_uploaded_file(hass, file_id) as path:
        return path.read_bytes(), path.name


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/chapters/add",
        probatio.Required("tonie_id"): str,
        probatio.Required("file_id"): str,
        probatio.Optional("title"): str,
    }
)
@async_response
async def websocket_add_chapter(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Append a file the page uploaded (through /api/file_upload) as a chapter."""
    entry = _entry_for_tonie(hass, msg["tonie_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_figure", _CHAPTER_MESSAGES["unknown_figure"])
        return
    try:
        data, filename = await hass.async_add_executor_job(_read_upload, hass, msg["file_id"])
    except ValueError:
        connection.send_error(msg["id"], "unknown_file", _CHAPTER_MESSAGES["unknown_file"])
        return
    if not data:
        connection.send_error(msg["id"], "empty_file", _CHAPTER_MESSAGES["empty_file"])
        return
    if Path(filename).suffix.lower() not in AUDIO_TYPES:
        connection.send_error(msg["id"], "not_audio", _CHAPTER_MESSAGES["not_audio"])
        return
    title = (msg.get("title") or "").strip() or Path(filename).stem or filename
    audio_type = collection.content_type(filename)
    coordinator = entry.runtime_data.coordinator
    await _answer_with_figure(
        connection,
        msg,
        coordinator,
        coordinator.async_add_chapter(msg["tonie_id"], title, data, filename, audio_type),
    )


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/chapters/add_from_collection",
        probatio.Required("tonie_id"): str,
        probatio.Required("item_id"): str,
    }
)
@async_response
async def websocket_add_from_collection(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Append a file of the library as a chapter, named after its title; the file stays."""
    entry = _entry_for_tonie(hass, msg["tonie_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_figure", _CHAPTER_MESSAGES["unknown_figure"])
        return
    try:
        data, item = await hass.data[collection.DATA_COLLECTION].async_read(msg["item_id"])
    except collection.CollectionError as err:
        connection.send_error(msg["id"], err.code, err.message)
        return
    coordinator = entry.runtime_data.coordinator
    await _answer_with_figure(
        connection,
        msg,
        coordinator,
        coordinator.async_add_chapter(
            msg["tonie_id"],
            item.title,
            data,
            item.original,
            collection.content_type(item.file),
            item_id=item.id,
        ),
    )


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/chapters/upload_again",
        probatio.Required("tonie_id"): str,
    }
)
@async_response
async def websocket_upload_again(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Upload the chapters the cloud does not finish converting again, from the library."""
    entry = _entry_for_tonie(hass, msg["tonie_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_figure", _CHAPTER_MESSAGES["unknown_figure"])
        return
    coordinator = entry.runtime_data.coordinator
    await _answer_with_figure(
        connection, msg, coordinator, coordinator.async_upload_again(msg["tonie_id"])
    )


# ---------------------------------------------------------------- library


async def _collection(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Return the files of the library as the page reads them."""
    items = await hass.data[collection.DATA_COLLECTION].async_items()
    return [collection.item_dict(i) for i in items]


async def _answer_with_collection(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
    change: Coroutine[Any, Any, object],
) -> None:
    """Run a change to the library and answer with the library as it is then."""
    try:
        await change
    except collection.CollectionError as err:
        connection.send_error(msg["id"], err.code, err.message)
        return
    except OSError as err:
        _LOGGER.warning("The library could not be changed: %s", err)
        connection.send_error(msg["id"], "collection_failed", str(err))
        return
    connection.send_result(msg["id"], {"collection": await _collection(hass)})


_TITLE = probatio.All(str, probatio.Strip, probatio.Length(min=1, max=collection.TITLE_MAX))


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/collection/add",
        probatio.Required("file_id"): str,
        # The page sends the file's name, which may be long or empty: it is cut to fit
        probatio.Optional("title"): probatio.All(str, probatio.Strip, probatio.Length(max=1024)),
    }
)
@async_response
async def websocket_collection_add(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Keep a file the page uploaded (through /api/file_upload) in the library."""
    library = hass.data[collection.DATA_COLLECTION]

    def stage() -> tuple[Path, str]:
        try:
            with process_uploaded_file(hass, msg["file_id"]) as path:
                return collection.stage(library.base, path), path.name
        except ValueError as err:
            raise collection.CollectionError("unknown_file") from err

    async def take() -> None:
        partial, original = await hass.async_add_executor_job(stage)
        item = await library.async_take(partial, msg.get("title") or None, original)
        _LOGGER.info("Added %r to the library", item.title)

    await _answer_with_collection(hass, connection, msg, take())


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/collection/rename",
        probatio.Required("item_id"): str,
        probatio.Required("title"): _TITLE,
    }
)
@async_response
async def websocket_collection_rename(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Give a file of the library a new title; its file keeps its name."""
    library = hass.data[collection.DATA_COLLECTION]
    await _answer_with_collection(
        hass, connection, msg, library.async_rename(msg["item_id"], msg["title"])
    )


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/collection/remove",
        probatio.Required("item_id"): str,
    }
)
@async_response
async def websocket_collection_remove(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Delete a file of the library; chapters made from it stay on their figures."""
    library = hass.data[collection.DATA_COLLECTION]
    await _answer_with_collection(hass, connection, msg, library.async_remove(msg["item_id"]))


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/collection/export",
        probatio.Required("item_id"): str,
        probatio.Required("format"): probatio.In(list(export.FORMATS)),
    }
)
@async_response
async def websocket_collection_export(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Convert a file of the library into a format; answers with a signed address to save it from."""
    exports = hass.data[export.DATA_EXPORT]
    try:
        made = await exports.async_convert(msg["item_id"], msg["format"])
    except collection.CollectionError as err:
        connection.send_error(msg["id"], err.code, err.message)
        return
    except OSError as err:
        _LOGGER.warning("A file of the library could not be converted: %s", err)
        connection.send_error(msg["id"], "convert_failed", str(err))
        return
    connection.send_result(msg["id"], {"url": exports.signed_url(made), "name": made.name})


@websocket_command({probatio.Required("type"): f"{DOMAIN}/upload/allowed"})
@callback
def websocket_upload_allowed(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Tell any signed-in user whether uploading from other devices is open at all.

    The upload card asks it and says uploading is switched off while nobody may.
    """
    allowed = hass.data[upload.DATA_UPLOAD].access != upload.ACCESS_OFF
    connection.send_result(msg["id"], {"allowed": allowed})


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/collection/access",
        probatio.Required("access"): probatio.In(upload.ACCESSES),
    }
)
@async_response
async def websocket_upload_access(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Set who may upload into the library from other devices: off, users or local."""
    settings = hass.data[upload.DATA_UPLOAD]
    await settings.async_set(msg["access"])
    connection.send_result(msg["id"], {"upload_access": settings.access})


def _fetcher_setting(hass: HomeAssistant) -> dict[str, Any] | None:
    """The address of the Media Fetcher app as the page shows it; none with the Supervisor.

    The token never goes back to the page, only whether one is set.
    """
    if is_hassio(hass):
        return None
    settings = hass.data[fetcher.DATA_FETCHER]
    return {"url": settings.url, "token": settings.token is not None}


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/fetcher/set",
        probatio.Required("url"): probatio.Any(
            None, probatio.All(str, probatio.Length(max=fetcher.SETTING_MAX))
        ),
        # Left out, the set token stays; empty, it goes
        probatio.Optional("token"): probatio.Any(
            None, probatio.All(str, probatio.Length(max=fetcher.SETTING_MAX))
        ),
    }
)
@async_response
async def websocket_fetcher_set(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Set where the Media Fetcher app answers, for Home Assistant without the Supervisor."""
    if is_hassio(hass):
        connection.send_error(
            msg["id"], "not_supported", "The Supervisor finds the Media Fetcher app itself"
        )
        return
    settings = hass.data[fetcher.DATA_FETCHER]
    token = msg.get("token", settings.token)
    try:
        await settings.async_set(msg["url"], token)
    except ValueError:
        connection.send_error(
            msg["id"], "invalid_url", "The address must be http://<host> with an optional port"
        )
        return
    connection.send_result(msg["id"], {"fetcher_setting": _fetcher_setting(hass)})


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/chapters/add_text",
        probatio.Required("tonie_id"): str,
        probatio.Required("text"): probatio.All(
            str, probatio.Strip, probatio.Length(min=1, max=speech.TEXT_MAX)
        ),
        probatio.Optional("title"): probatio.All(str, probatio.Strip, probatio.Length(max=128)),
    }
)
@async_response
async def websocket_add_text(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Let Piper speak a text and append it as a chapter; named after its title or first words."""
    entry = _entry_for_tonie(hass, msg["tonie_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_figure", _CHAPTER_MESSAGES["unknown_figure"])
        return
    text: str = msg["text"]
    title = msg.get("title") or " ".join(text.split()[:6])
    coordinator = entry.runtime_data.coordinator
    await _answer_with_figure(
        connection,
        msg,
        coordinator,
        coordinator.async_add_chapter_from_text(msg["tonie_id"], text, title),
    )


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/chapters/add_link",
        probatio.Required("tonie_id"): str,
        probatio.Required("url"): probatio.All(str, probatio.Length(min=1, max=2048)),
    }
)
@async_response
async def websocket_add_link(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Fetch the audio of a video as a chapter; the page hears the progress as events.

    The command subscribes: the result confirms the subscription, the events
    name the stage ("probe", "download" with the bytes, "convert", "upload")
    and end with "done" and the figure, or "error" with a code and a
    message. The page unsubscribes then; unsubscribing earlier, or losing
    the connection, gives up a running download.
    """
    entry = _entry_for_tonie(hass, msg["tonie_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_figure", _CHAPTER_MESSAGES["unknown_figure"])
        return
    coordinator = entry.runtime_data.coordinator
    msg_id: int = msg["id"]
    cancelled = asyncio.Event()

    @callback
    def tell(event: dict[str, Any]) -> None:
        if event.get("stage") == "error":
            _LOGGER.warning(
                "Adding a chapter from a link failed: %s (%s)",
                event.get("message"),
                event.get("code"),
            )
        elif event.get("stage") == "done":
            _LOGGER.info("Adding a chapter from a link is done")
        if msg_id in connection.subscriptions:
            connection.send_event(msg_id, event)

    async def run() -> None:
        try:
            tonie = await coordinator.async_add_chapter_from_link(
                msg["tonie_id"], msg["url"], tell, cancelled
            )
        except ChapterError as err:
            tell({"stage": "error", "code": err.code, "message": _chapter_message(err)})
        except CloudError as err:
            tell({"stage": "error", "code": "cloud_error", "message": str(err)})
        except FetchCancelled:
            _LOGGER.debug("A fetch of a link was given up")
        except asyncio.CancelledError:
            # The entry unloads: the page hears the end before the task goes
            tell({"stage": "error", "code": "unloaded", "message": "Storybox Plus was reloaded"})
            raise
        except FetcherUnavailable as err:
            tell({"stage": "error", "code": "fetcher_unavailable", "message": err.message})
        except FetcherError as err:
            tell({"stage": "error", "code": err.code, "message": err.message})
        except Exception as err:  # The page must hear the end either way
            _LOGGER.exception("Adding a chapter from a link failed")
            tell({"stage": "error", "code": "unknown_error", "message": str(err)})
        else:
            tell({"stage": "done", "figure": _figure_answer(coordinator, tonie)})

    @callback
    def stop() -> None:
        cancelled.set()

    connection.subscriptions[msg_id] = stop
    connection.send_result(msg_id)
    # Bound to the entry, so a reload or a removal ends it with the coordinator it uses
    entry.async_create_background_task(hass, run(), f"{DOMAIN} chapter from link")


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/favourites/set",
        probatio.Required("tonie_id"): str,
        # Without them the stars stay as they are and only the mode changes
        probatio.Optional("chapters"): [probatio.All(int, probatio.Range(min=0))],
        # None: the figure follows the mode of the account
        probatio.Required("mode"): probatio.Any(None, probatio.In(list(FAVOURITE_MODES))),
    }
)
@async_response
async def websocket_set_favourites(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Keep the favourite chapters of a figure or a Tune (from 0) and the mode they play by."""
    entry = _entry_for_content(hass, msg["tonie_id"])
    tonie_id = msg["tonie_id"]
    # A Tune by its key; a figure always as itself, also while a Tune lies on it
    tonie = (
        None
        if entry is None
        else entry.runtime_data.coordinator.content(tonie_id)
        if tonie_id.startswith(OWN_KEYS)
        else entry.runtime_data.coordinator.data.tonies.get(tonie_id)
    )
    if entry is None or tonie is None:
        connection.send_error(msg["id"], "unknown_figure", _CHAPTER_MESSAGES["unknown_figure"])
        return
    coordinator = entry.runtime_data.coordinator
    known = tonie.chapters or tonie.kind is TonieKind.CREATIVE
    chapters: list[int] | None = msg.get("chapters")
    if known and any(c >= len(tonie.chapters) for c in chapters or ()):
        connection.send_error(msg["id"], "unknown_chapter", _CHAPTER_MESSAGES["unknown_chapter"])
        return
    stars = coordinator.stars(tonie.id)
    if chapters is None:
        await stars.async_set_mode(tonie, msg["mode"])
    else:
        await stars.async_set(tonie, chapters, msg["mode"])
    coordinator.async_update_listeners()
    connection.send_result(msg["id"], {"favourites": stars.describe(tonie)})


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/favourites/star",
        probatio.Required("tonie_id"): str,
        probatio.Required("chapter"): probatio.All(int, probatio.Range(min=0)),
        # Without it the star changes sides
        probatio.Optional("favourite"): bool,
    }
)
@async_response
async def websocket_star(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Mark one chapter of a figure or a Tune (from 0) as a favourite, or take its star off.

    A figure that carries a Tune stars the Tune's chapter.
    """
    entry = _entry_for_content(hass, msg["tonie_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_figure", _CHAPTER_MESSAGES["unknown_figure"])
        return
    coordinator = entry.runtime_data.coordinator
    try:
        await coordinator.async_star(msg["tonie_id"], msg["chapter"], msg.get("favourite"))
    except ChapterError as err:
        connection.send_error(msg["id"], err.code, _chapter_message(err))
        return
    played = coordinator.content(msg["tonie_id"])
    assert played is not None
    connection.send_result(
        msg["id"],
        {"content_id": played.id, "favourites": coordinator.stars(played.id).describe(played)},
    )


_BOX_MESSAGES = {
    "unknown_box": "The box is not in any account",
    "no_alarm": "This box has no bedtime schedules",
    "unknown_schedule": "The box has no such bedtime schedule",
    "not_supported": "This box does not have that setting",
    "invalid_value": "A classic box takes 25, 50, 75 or 100 percent",
    "unknown_household": "The account has no such household",
    "alarm_due": "The alarm of a bedtime is due; the sleep timer would cancel it",
    "alarm_too_soon": "That time is less than 5 minutes away",
    "nothing_plays": "No figure is on the box",
    "box_asleep": "The box is asleep; it wakes only when it is used at the box",
    "unknown_chapter": "The figure has no such chapter",
    "invalid_command": "The command needs a value",
    "other_figure": "Another figure is on the box now",
    "limited_blocked": "This figure may not be played",
    "limited_figure": "The listening time for this figure is over",
    "limited_box": "The listening time on this box is over",
    "keep_awake_off": "Keeping the box awake is switched off in its settings",
}


def _setting_schema() -> dict[Any, Any]:
    """The values each setting takes, from the cloud layer's table."""
    schema: dict[Any, Any] = {}
    for name, (_api, allowed) in SETTING_FIELDS.items():
        if allowed is bool:
            check: Any = bool
        elif isinstance(allowed[0], str):
            check = probatio.In(allowed)
        else:
            check = probatio.All(int, probatio.Range(min=allowed[0], max=allowed[1]))
        schema[probatio.Optional(name)] = check
    return schema


# A listening limit as both the box's settings and a figure's take it (minutes None: none)
_LIMIT_SCHEMA: dict[Any, Any] = {
    probatio.Optional("limit_minutes"): probatio.Any(
        None, probatio.All(int, probatio.Range(min=1, max=max(MAX_MINUTES.values())))
    ),
    probatio.Optional("limit_period"): probatio.In(PERIODS),
}
_LIMIT_TOO_LONG = "The limit is longer than its span"


def _limit_in(msg: dict[str, Any]) -> Limit | None:
    """Return the limit a message asks for (None: none); ValueError when it is longer than its span."""
    if msg["limit_minutes"] is None:
        return None
    limit = valid_limit(msg["limit_minutes"], msg.get("limit_period"))
    if limit is None:
        raise ValueError(_LIMIT_TOO_LONG)
    return limit


_PRESENCE_ENTITY = probatio.All(
    str,
    probatio.Length(max=255),
    probatio.Match(rf"^({'|'.join(PRESENCE_DOMAINS)})\.[a-z0-9_]+$"),
)
_CLOCK = probatio.Match(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
# The page's names and the cloud's
_SCHEDULE_FIELDS = {
    "name": "name",
    "sleep_time": "sleepTime",
    "wakeup_time": "wakeupTime",
    "days": "days",
    "enabled": "enabled",
    "alarm_enabled": "alarmEnabled",
    "alarm_tone": "alarmTone",
    "alarm_volume": "alarmVolume",
    "alarm_morning_light": "alarmMorningLight",
}


def _entry_for_box(hass: HomeAssistant, box_id: str) -> StoryboxConfigEntry | None:
    return next(
        (e for e in _loaded_entries(hass) if box_id in e.runtime_data.coordinator.data.boxes),
        None,
    )


async def _answer_with_box(
    connection: ActiveConnection,
    msg: dict[str, Any],
    entry: StoryboxConfigEntry,
    change: Coroutine[Any, Any, BoxState],
) -> None:
    """Run a change to the schedules of a box and answer with the box as it is then."""
    try:
        box_state = await change
    except BoxError as err:
        connection.send_error(msg["id"], err.code, _BOX_MESSAGES[err.code])
    except CloudError as err:
        connection.send_error(msg["id"], "cloud_error", str(err))
    else:
        connection.send_result(
            msg["id"], _box_dict(entry, entry.runtime_data.coordinator, box_state)
        )


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/bedtime/save",
        probatio.Required("box_id"): str,
        probatio.Optional("schedule_id"): str,
        probatio.Optional("name"): probatio.All(str, probatio.Length(max=100)),
        probatio.Optional("sleep_time"): _CLOCK,
        probatio.Optional("wakeup_time"): _CLOCK,
        probatio.Optional("days"): [probatio.In(WEEKDAYS)],
        probatio.Optional("enabled"): bool,
        probatio.Optional("alarm_enabled"): bool,
        probatio.Optional("alarm_tone"): probatio.In(ALARM_TONES),
        probatio.Optional("alarm_volume"): probatio.All(int, probatio.Range(min=0, max=100)),
        probatio.Optional("alarm_morning_light"): bool,
    }
)
@async_response
async def websocket_save_schedule(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Create a bedtime schedule of a box, or change the given fields of one.

    A new schedule needs its times and days; the alarm is armed by the
    integration as soon as the schedule asks for one.
    """
    entry = _entry_for_box(hass, msg["box_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_box", _BOX_MESSAGES["unknown_box"])
        return
    fields = {cloud: msg[page] for page, cloud in _SCHEDULE_FIELDS.items() if page in msg}
    if "days" in fields:
        # In the order of the week, each day once
        fields["days"] = [d for d in WEEKDAYS if d in fields["days"]]
    schedule_id: str | None = msg.get("schedule_id")
    if schedule_id is None:
        missing = [f for f in ("sleep_time", "wakeup_time", "days") if not msg.get(f)]
        if missing:
            connection.send_error(
                msg["id"], "invalid_format", f"A new schedule needs {', '.join(missing)}"
            )
            return
        fields.setdefault("name", "")
        fields.setdefault("enabled", True)
        fields.setdefault("alarmEnabled", False)
    coordinator = entry.runtime_data.coordinator
    await _answer_with_box(
        connection,
        msg,
        entry,
        coordinator.async_save_schedule(msg["box_id"], schedule_id, fields),
    )


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/box/settings",
        probatio.Required("box_id"): str,
        probatio.Optional("name"): probatio.All(
            str, probatio.Strip, probatio.Length(min=1, max=100)
        ),
        probatio.Optional("presence_entity"): probatio.Any(None, _PRESENCE_ENTITY),
        probatio.Optional("presence_lag"): probatio.All(
            int, probatio.Range(min=PRESENCE_LAG[0], max=PRESENCE_LAG[1])
        ),
        # Kept in Home Assistant: what the player's button "keep awake" of a Toniebox 2 does
        probatio.Optional("keep_awake_mode"): probatio.In(["off", *KEEP_AWAKE_MODES]),
        # Kept in Home Assistant: the listening limit of a Toniebox 2 (minutes None: none)
        **_LIMIT_SCHEMA,
        **_setting_schema(),
    }
)
@async_response
async def websocket_box_settings(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Change the name or settings of a box; only the given ones are sent to the cloud."""
    entry = _entry_for_box(hass, msg["box_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_box", _BOX_MESSAGES["unknown_box"])
        return
    changes = {k: v for k, v in msg.items() if k == "name" or k in SETTING_FIELDS}
    presence = "presence_entity" in msg
    lag = "presence_lag" in msg
    limited = "limit_minutes" in msg
    awake = "keep_awake_mode" in msg
    if not changes and not presence and not lag and not limited and not awake:
        connection.send_error(msg["id"], "invalid_format", "Nothing to change")
        return
    try:
        limit = _limit_in(msg) if limited else None
    except ValueError:
        connection.send_error(msg["id"], "invalid_format", _LIMIT_TOO_LONG)
        return
    coordinator = entry.runtime_data.coordinator

    async def _change() -> BoxState:
        # The entity is kept in Home Assistant only; the cloud hears of the rest
        box_state = coordinator.data.boxes[msg["box_id"]]
        if presence:
            box_state = await coordinator.async_set_presence(msg["box_id"], msg["presence_entity"])
        if lag:
            box_state = await coordinator.async_set_presence_lag(msg["box_id"], msg["presence_lag"])
        if limited:
            box_state = await coordinator.async_set_box_limit(msg["box_id"], limit)
        if awake:
            mode = msg["keep_awake_mode"]
            box_state = await coordinator.async_set_keep_awake_mode(
                msg["box_id"], None if mode == "off" else mode
            )
        if changes:
            box_state = await coordinator.async_change_settings(msg["box_id"], changes)
        return box_state

    await _answer_with_box(connection, msg, entry, _change())


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/night/set",
        probatio.Required("box_id"): str,
        probatio.Required("enabled"): bool,
        probatio.Required("start"): _CLOCK,
        probatio.Required("end"): _CLOCK,
        probatio.Required("night"): probatio.All(int, probatio.Range(min=0, max=100)),
        probatio.Required("day"): probatio.All(int, probatio.Range(min=0, max=100)),
    }
)
@async_response
async def websocket_night_mode(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Keep the night mode of a box's light ring; the ring is set as the mode asks now."""
    entry = _entry_for_box(hass, msg["box_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_box", _BOX_MESSAGES["unknown_box"])
        return
    if msg["start"] == msg["end"]:
        connection.send_error(msg["id"], "invalid_format", "Start and end are the same time")
        return
    mode = NightMode(
        enabled=msg["enabled"],
        start=msg["start"],
        end=msg["end"],
        night=msg["night"],
        day=msg["day"],
    )
    coordinator = entry.runtime_data.coordinator
    await _answer_with_box(
        connection, msg, entry, coordinator.async_set_night_mode(msg["box_id"], mode)
    )


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/alarm/set",
        probatio.Required("box_id"): str,
        # The box's own time: "YYYY-MM-DDTHH:MM", as the schedules are local to the box;
        # or that many minutes from now (the page's shortcuts)
        probatio.Exclusive("at", "when"): probatio.Match(
            r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?$"
        ),
        probatio.Exclusive("in_minutes", "when"): probatio.All(
            int, probatio.Range(min=5, max=SLEEP_TIMER_MAX_MINUTES)
        ),
        # Left out: as the box's last wake-up light rang
        probatio.Optional("tone"): probatio.In(ALARM_TONES),
        probatio.Optional("volume"): probatio.All(int, probatio.Range(min=0, max=100)),
        probatio.Optional("morning_light"): bool,
    }
)
@async_response
async def websocket_set_wake_up_light(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Set the wake-up light of a box: one alarm at a time of its own."""
    entry = _entry_for_box(hass, msg["box_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_box", _BOX_MESSAGES["unknown_box"])
        return
    coordinator = entry.runtime_data.coordinator
    box = coordinator.data.boxes[msg["box_id"]].box
    if "in_minutes" in msg:
        at = bedtime.in_minutes(msg["in_minutes"], dt_util.utcnow())
    else:
        local = dt_util.parse_datetime(msg.get("at") or "")
        if local is None:
            connection.send_error(msg["id"], "invalid_format", "No valid time")
            return
        at = local.replace(tzinfo=coordinator.now_at(box).tzinfo)
    last = coordinator.preferences.light_alarm(box.id)
    alarm = Alarm(
        msg.get("tone", last.tone),
        msg.get("volume", last.volume),
        msg.get("morning_light", last.morning_light),
    )
    await _answer_with_box(
        connection, msg, entry, coordinator.async_set_wake_up_light(box.id, at, alarm)
    )


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/alarm/clear",
        probatio.Required("box_id"): str,
    }
)
@async_response
async def websocket_clear_wake_up_light(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Drop the wake-up light of a box."""
    entry = _entry_for_box(hass, msg["box_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_box", _BOX_MESSAGES["unknown_box"])
        return
    coordinator = entry.runtime_data.coordinator
    await _answer_with_box(
        connection, msg, entry, coordinator.async_clear_wake_up_light(msg["box_id"])
    )


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/bedtime/delete",
        probatio.Required("box_id"): str,
        probatio.Required("schedule_id"): str,
    }
)
@async_response
async def websocket_delete_schedule(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Delete a bedtime schedule of a box."""
    entry = _entry_for_box(hass, msg["box_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_box", _BOX_MESSAGES["unknown_box"])
        return
    coordinator = entry.runtime_data.coordinator
    await _answer_with_box(
        connection,
        msg,
        entry,
        coordinator.async_delete_schedule(msg["box_id"], msg["schedule_id"]),
    )


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/figure/volume",
        probatio.Required("tonie_id"): str,
        probatio.Required("level"): probatio.Any(
            None, probatio.All(int, probatio.Range(min=1, max=VOLUME_LEVELS))
        ),
    }
)
@async_response
async def websocket_figure_volume(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Keep the volume level of a figure or a Tune (None: the box's own volume)."""
    entry = _entry_for_content(hass, msg["tonie_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_figure", _CHAPTER_MESSAGES["unknown_figure"])
        return
    await entry.runtime_data.coordinator.async_set_figure_volume(msg["tonie_id"], msg["level"])
    connection.send_result(msg["id"], {"volume": entry.runtime_data.volumes.get(msg["tonie_id"])})


def _better(new: str, old: str, later: bool) -> bool:
    """Whether a day or time (ISO) is the earlier (or later) one; on the same day a time wins."""
    if new[:10] != old[:10]:
        return new[:10] > old[:10] if later else new[:10] < old[:10]
    return len(new) > len(old)


@require_admin
@websocket_command(
    {probatio.Required("type"): f"{DOMAIN}/figure/listening", probatio.Required("tonie_id"): str}
)
@callback
def websocket_figure_listening(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return the listening time of one figure: sums, boxes, chapters, first and last played."""
    tonie_id = msg["tonie_id"]
    owner = _entry_for_content(hass, tonie_id)
    if owner is None:
        connection.send_error(msg["id"], "unknown_figure", _CHAPTER_MESSAGES["unknown_figure"])
        return
    # A Tune by what its listening is counted under; a figure by its own chapters
    tonie = (
        owner.runtime_data.coordinator.content(tonie_id)
        if tonie_id.startswith(OWN_KEYS)
        else owner.runtime_data.coordinator.data.tonies[tonie_id]
    )
    per_day: dict[str, int] = {}
    per_box: dict[str, int] = {}
    chapters: dict[int, int] = {}
    placed: dict[str, int] = {}
    box_names: dict[str, str] = {}
    first: str | None = None
    last: str | None = None
    exact = True
    playing = False
    since: str | None = None
    ranking: dict[str, int] = {}
    enabled = False
    for entry in _loaded_entries(hass):
        box_names.update(
            {b.box.id: b.box.name for b in entry.runtime_data.coordinator.data.boxes.values()}
        )
        analytics = entry.runtime_data.analytics
        if analytics is None:
            continue
        enabled = True
        # What plays right now is booked first, as for the listening page: the same sums
        analytics.tick()
        analytics.save_soon()
        if analytics.first_day and (since is None or analytics.first_day.isoformat() < since):
            since = analytics.first_day.isoformat()
        for figure_id, seconds in analytics.per_tonie(30).items():
            ranking[figure_id] = ranking.get(figure_id, 0) + seconds
        known = analytics.figure(tonie_id)
        for target, values in (
            (per_day, known["per_day"]),
            (per_box, known["per_box"]),
            (chapters, known["chapters"]),
            (placed, known["placed"]),
        ):
            for key, value in values.items():
                target[key] = target.get(key, 0) + value
        # The earliest first and the latest last; on the same day a time beats a day only
        if known["first"] and (first is None or _better(known["first"], first, False)):
            first = known["first"]
        if known["last"] and (last is None or _better(known["last"], last, True)):
            last = known["last"]
        if known["first"]:
            exact = exact and known["exact"]
        playing = playing or known["playing"]
    exact = exact and first is not None
    today = dt_util.now().date()

    def since_days(days: int | None, sums: dict[str, int]) -> int:
        start = None if days is None else (today - timedelta(days=days - 1)).isoformat()
        return sum(v for day, v in sums.items() if start is None or day >= start)

    ranked = sorted(ranking.items(), key=lambda item: (-item[1], item[0]))
    rank = next((i + 1 for i, (t, sec) in enumerate(ranked) if t == tonie_id and sec), None)
    connection.send_result(
        msg["id"],
        {
            "enabled": enabled,
            "since": since,
            "totals": {
                key: since_days(days, per_day)
                for key, days in (("today", 1), ("7", 7), ("30", 30), ("365", 365), ("all", None))
            },
            "placed": {
                key: since_days(days, placed) for key, days in (("7", 7), ("30", 30), ("all", None))
            },
            # The last 30 days, oldest first, each with its seconds
            "days": [
                {"day": day, "seconds": per_day.get(day, 0)}
                for day in ((today - timedelta(days=29 - i)).isoformat() for i in range(30))
            ],
            "boxes": [
                {"box_id": box_id, "name": box_names.get(box_id), "seconds": seconds}
                for box_id, seconds in sorted(per_box.items(), key=lambda item: -item[1])
            ],
            "chapters": [
                {"chapter": index, "title": _chapter_title(tonie, index), "seconds": seconds}
                for index, seconds in sorted(chapters.items(), key=lambda item: (-item[1], item[0]))
            ],
            "first": first,
            "last": last,
            "exact": exact,
            "playing": playing,
            # Its place among the figures by listening time over the last 30 days
            "rank_30": rank,
            "ranked_30": sum(1 for _t, sec in ranked if sec),
        },
    )


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/figure/limits",
        probatio.Required("tonie_id"): str,
        probatio.Optional("blocked"): bool,
        # minutes None takes the limit away
        **_LIMIT_SCHEMA,
    }
)
@async_response
async def websocket_figure_limits(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Block a figure or a Tune or let it play, and set or take away its listening limit."""
    entry = _entry_for_content(hass, msg["tonie_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_figure", _CHAPTER_MESSAGES["unknown_figure"])
        return
    changes: dict[str, Any] = {}
    if "blocked" in msg:
        changes["blocked"] = msg["blocked"]
    if "limit_minutes" in msg:
        try:
            changes["limit"] = _limit_in(msg)
        except ValueError:
            connection.send_error(msg["id"], "invalid_format", _LIMIT_TOO_LONG)
            return
    if not changes:
        connection.send_error(msg["id"], "invalid_format", "Nothing to change")
        return
    coordinator = entry.runtime_data.coordinator
    await coordinator.async_set_figure_limits(msg["tonie_id"], changes)
    connection.send_result(msg["id"], _figure_limits(coordinator, msg["tonie_id"]))


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/figure/lock",
        probatio.Required("tonie_id"): str,
        probatio.Required("locked"): bool,
    }
)
@async_response
async def websocket_figure_lock(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Lock a bought figure or disc to the household, or unlock it for good."""
    entry = _entry_for_tonie(hass, msg["tonie_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_figure", _CHAPTER_MESSAGES["unknown_figure"])
        return
    try:
        tonie = await entry.runtime_data.coordinator.async_set_lock(msg["tonie_id"], msg["locked"])
    except ChapterError as err:
        connection.send_error(msg["id"], err.code, _chapter_message(err))
    except CloudError as err:
        connection.send_error(msg["id"], "cloud_error", str(err))
    else:
        connection.send_result(msg["id"], {"locked": tonie.locked})


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/figure/shuffle_on_swap",
        probatio.Required("tonie_id"): str,
        probatio.Required("enabled"): bool,
    }
)
@async_response
async def websocket_shuffle_on_swap(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Shuffle a creative figure whenever another figure replaces it on a Toniebox 2."""
    entry = _entry_for_tonie(hass, msg["tonie_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_figure", _CHAPTER_MESSAGES["unknown_figure"])
        return
    tonie = entry.runtime_data.coordinator.data.tonies[msg["tonie_id"]]
    if tonie.kind is not TonieKind.CREATIVE:
        connection.send_error(msg["id"], "not_creative", _CHAPTER_MESSAGES["not_creative"])
        return
    shuffles = entry.runtime_data.shuffles
    await shuffles.async_set(msg["tonie_id"], msg["enabled"])
    connection.send_result(msg["id"], {"shuffle_on_swap": shuffles.enabled(msg["tonie_id"])})


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/figure/tune",
        probatio.Required("tonie_id"): str,
        probatio.Required("tune_id"): probatio.Any(None, str),
    }
)
@async_response
async def websocket_figure_tune(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Lay a bought Tune on a figure, or take it off (tune_id null); answers with the Tunes."""
    entry = _entry_for_tonie(hass, msg["tonie_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_figure", _CHAPTER_MESSAGES["unknown_figure"])
        return
    coordinator = entry.runtime_data.coordinator
    try:
        await coordinator.async_set_tune(msg["tonie_id"], msg["tune_id"])
    except ChapterError as err:
        connection.send_error(msg["id"], err.code, _chapter_message(err))
    except CloudError as err:
        connection.send_error(msg["id"], "cloud_error", str(err))
    else:
        tonie = coordinator.data.tonies.get(msg["tonie_id"])
        connection.send_result(
            msg["id"],
            {
                "tunes": [_tune_dict(t, coordinator) for t in coordinator.tunes or ()],
                "figure": _figure_answer(coordinator, tonie) if tonie else None,
            },
        )


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/figure/redeem_token",
        probatio.Required("tonie_id"): str,
        probatio.Required("token"): probatio.All(
            str, probatio.Strip, probatio.Length(min=1, max=100)
        ),
    }
)
@async_response
async def websocket_redeem_token(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Put the content of a content token on a creative figure; answers with the figure."""
    entry = _entry_for_tonie(hass, msg["tonie_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_figure", _CHAPTER_MESSAGES["unknown_figure"])
        return
    coordinator = entry.runtime_data.coordinator
    await _answer_with_figure(
        connection, msg, coordinator, coordinator.async_redeem_token(msg["tonie_id"], msg["token"])
    )


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/box/repeat",
        probatio.Required("box_id"): str,
        probatio.Required("mode"): probatio.Any(None, probatio.In(list(MODES))),
    }
)
@callback
def websocket_box_repeat(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Let the figure on a Toniebox 2 repeat, or one chapter of it, or end the repeat."""
    entry = _entry_for_box(hass, msg["box_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_box", _BOX_MESSAGES["unknown_box"])
        return
    coordinator = entry.runtime_data.coordinator
    try:
        box_state = coordinator.set_repeat(msg["box_id"], msg["mode"])
    except BoxError as err:
        connection.send_error(msg["id"], err.code, _BOX_MESSAGES[err.code])
        return
    connection.send_result(msg["id"], _box_dict(entry, coordinator, box_state))


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/box/keep_awake",
        probatio.Required("box_id"): str,
        probatio.Required("on"): bool,
    }
)
@async_response
async def websocket_box_keep_awake(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Switch the player's button "keep awake" of a Toniebox 2 on or off.

    For the page, as its other commands for administrators only; every user may
    switch it through the media player's action, as the dashboard card does.
    """
    entry = _entry_for_box(hass, msg["box_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_box", _BOX_MESSAGES["unknown_box"])
        return
    coordinator = entry.runtime_data.coordinator
    try:
        box_state = await coordinator.async_set_keep_awake(msg["box_id"], msg["on"])
    except BoxError as err:
        connection.send_error(msg["id"], err.code, _BOX_MESSAGES[err.code])
        return
    connection.send_result(msg["id"], _box_dict(entry, coordinator, box_state))


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/box/favourites",
        probatio.Required("box_id"): str,
        probatio.Required("suspended"): bool,
    }
)
@callback
def websocket_box_favourites(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Let the figure on a Toniebox 2 play everything until it is taken off, or steer it again."""
    entry = _entry_for_box(hass, msg["box_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_box", _BOX_MESSAGES["unknown_box"])
        return
    coordinator = entry.runtime_data.coordinator
    try:
        box_state = coordinator.suspend_favourites(msg["box_id"], msg["suspended"])
    except BoxError as err:
        connection.send_error(msg["id"], err.code, _BOX_MESSAGES[err.code])
        return
    connection.send_result(msg["id"], _box_dict(entry, coordinator, box_state))


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/box/command",
        probatio.Required("box_id"): str,
        probatio.Required("command"): probatio.In(
            ["play", "pause", "next", "previous", "chapter", "volume", "sleep", "sleep_clear"]
        ),
        probatio.Optional("value"): probatio.All(
            int, probatio.Range(min=0, max=SLEEP_TIMER_MAX_MINUTES)
        ),
        # With "chapter": the figure the chapter is meant for; another one on the box refuses it
        probatio.Optional("tonie_id"): str,
    }
)
@async_response
async def websocket_box_command(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Play, pause, skip, change the volume or the sleep timer of a Toniebox 2 from the page."""
    entry = _entry_for_box(hass, msg["box_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_box", _BOX_MESSAGES["unknown_box"])
        return
    value = msg.get("value")
    if msg["command"] == "volume" and value is not None and value > VOLUME_LEVELS:
        connection.send_error(
            msg["id"], "invalid_format", "The box knows the volume levels 0 to 12"
        )
        return
    if msg["command"] == "sleep" and not value:
        connection.send_error(msg["id"], "invalid_command", _BOX_MESSAGES["invalid_command"])
        return
    try:
        await entry.runtime_data.coordinator.async_box_command(
            msg["box_id"], msg["command"], value, msg.get("tonie_id")
        )
    except BoxError as err:
        connection.send_error(msg["id"], err.code, _BOX_MESSAGES[err.code])
    except CloudError as err:
        connection.send_error(msg["id"], "cloud_error", str(err))
    else:
        connection.send_result(msg["id"])


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/household/rename",
        probatio.Required("household_id"): str,
        probatio.Required("name"): probatio.All(
            str, probatio.Strip, probatio.Length(min=1, max=100)
        ),
    }
)
@async_response
async def websocket_rename_household(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Rename a household of an account."""
    entry = next(
        (
            e
            for e in _loaded_entries(hass)
            if msg["household_id"] in e.runtime_data.coordinator.data.households
        ),
        None,
    )
    if entry is None:
        connection.send_error(msg["id"], "unknown_household", _BOX_MESSAGES["unknown_household"])
        return
    try:
        await entry.runtime_data.coordinator.async_rename_household(
            msg["household_id"], msg["name"]
        )
    except BoxError as err:
        connection.send_error(msg["id"], err.code, _BOX_MESSAGES[err.code])
    except CloudError as err:
        connection.send_error(msg["id"], "cloud_error", str(err))
    else:
        connection.send_result(msg["id"], {"entry_title": entry.title})


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/preferences/set",
        probatio.Required("entry_id"): str,
        probatio.Optional("auto_lock"): bool,
        probatio.Optional("mark_read"): bool,
        probatio.Optional("analytics"): bool,
        probatio.Optional("analytics_days"): probatio.In(list(ANALYTICS_DAYS)),
        probatio.Optional("speech_engine"): probatio.Any(
            None, probatio.All(str, probatio.Match(r"^tts\.[a-z0-9_]{1,200}$"))
        ),
        probatio.Optional("voice"): probatio.Any(None, probatio.All(str, probatio.Length(max=200))),
        probatio.Optional("voice_language"): probatio.Any(
            None, probatio.All(str, probatio.Length(max=20))
        ),
        probatio.Optional("fetch_max_mb"): probatio.All(
            int, probatio.Range(min=FETCH_MAX_MB[0], max=FETCH_MAX_MB[1])
        ),
        probatio.Optional("favourites_mode"): probatio.In(list(FAVOURITE_MODES)),
    }
)
@async_response
async def websocket_preferences(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Change the settings of an account from the page's settings tab."""
    entry = next((e for e in _loaded_entries(hass) if e.entry_id == msg["entry_id"]), None)
    if entry is None:
        connection.send_error(msg["id"], "unknown_entry", "The account is not loaded")
        return
    preferences = entry.runtime_data.preferences
    counting = preferences.analytics
    changes = {k: v for k, v in msg.items() if k not in ("id", "type", "entry_id")}
    try:
        await preferences.async_set(**changes)
    except ValueError:
        connection.send_error(msg["id"], "invalid_format", "A voice needs its language")
        return
    if "favourites_mode" in changes:
        # The boxes show the mode at work
        entry.runtime_data.coordinator.async_update_listeners()
    if "analytics_days" in changes and entry.runtime_data.analytics is not None:
        entry.runtime_data.analytics.set_keep_days(preferences.analytics_days)
    _LOGGER.info("Preferences of %s changed: %s", entry.title, ", ".join(sorted(changes)))
    connection.send_result(msg["id"], preferences.as_dict())
    if preferences.analytics != counting:
        # Counting starts or ends with the entry: it is set up anew
        hass.config_entries.async_schedule_reload(entry.entry_id)


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/cloud/check",
        probatio.Required("entry_id"): str,
    }
)
@async_response
async def websocket_cloud_check(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Compare what the cloud answers with what the integration relies on; reads only."""
    entry = next((e for e in _loaded_entries(hass) if e.entry_id == msg["entry_id"]), None)
    if entry is None:
        connection.send_error(msg["id"], "unknown_entry", "The account is not loaded")
        return
    try:
        report = await entry.runtime_data.coordinator.async_check_cloud()
    except CloudError as err:
        connection.send_error(msg["id"], "cloud_error", str(err))
        return
    connection.send_result(msg["id"], report)


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/log",
        # Without a limit, every line kept on disk (for the download)
        probatio.Optional("limit"): probatio.All(int, probatio.Range(min=1)),
    }
)
@async_response
async def websocket_log(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """The integration's log settings and its latest lines, newest first."""
    log = await async_get_log(hass)
    connection.send_result(msg["id"], await log.async_as_dict(msg.get("limit")))


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/log/set",
        probatio.Optional("level"): probatio.In(list(LEVELS)),
        probatio.Optional("days"): probatio.All(int, probatio.Range(min=0, max=MAX_DAYS)),
        # Record the live channel for that many hours from now; 0 ends a recording
        probatio.Optional("capture_hours"): probatio.All(
            int, probatio.Range(min=0, max=MAX_CAPTURE_HOURS)
        ),
    }
)
@async_response
async def websocket_log_set(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Change the log level, how many days the lines are kept, or the recording of the live channel."""
    log = await async_get_log(hass)
    await log.async_set(msg.get("level"), msg.get("days"), msg.get("capture_hours"))
    _LOGGER.info("Log level %s, lines kept for %s days", log.level, log.days)
    if "capture_hours" in msg:
        if log.capture_until is not None:
            _LOGGER.info("Live channel recorded until %s", log.capture_until.isoformat())
        else:
            _LOGGER.info("Recording of the live channel ended")
    connection.send_result(msg["id"], await log.async_as_dict(0))


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/figure/update",
        probatio.Required("tonie_id"): str,
        probatio.Optional("name"): probatio.All(
            str, probatio.Strip, probatio.Length(min=1, max=100)
        ),
        probatio.Optional("live"): bool,
    }
)
@async_response
async def websocket_update_figure(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Change name or live mode of a creative figure; only the given ones are sent."""
    entry = _entry_for_tonie(hass, msg["tonie_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_figure", _CHAPTER_MESSAGES["unknown_figure"])
        return
    fields: dict[str, Any] = {k: msg[k] for k in ("name", "live") if k in msg}
    if not fields:
        connection.send_error(msg["id"], "invalid_format", "Nothing to change")
        return
    coordinator = entry.runtime_data.coordinator
    await _answer_with_figure(
        connection, msg, coordinator, coordinator.async_update_figure(msg["tonie_id"], fields)
    )


@require_admin
@websocket_command(
    {probatio.Required("type"): f"{DOMAIN}/figure/refresh", probatio.Required("tonie_id"): str}
)
@async_response
async def websocket_refresh_figure(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Read one creative figure from the cloud again, while it converts the chapters."""
    entry = _entry_for_tonie(hass, msg["tonie_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_figure", _CHAPTER_MESSAGES["unknown_figure"])
        return
    coordinator = entry.runtime_data.coordinator
    await _answer_with_figure(
        connection, msg, coordinator, coordinator.async_refresh_creative(msg["tonie_id"])
    )


# A favourite heard for less than this many seconds over the days counts as hardly heard
UNHEARD_SECONDS = 60


def _kind_of(names: dict[str, Any], tonie_id: str) -> str | None:
    """The kind of a figure in the statistics; a Tune is one of its own."""
    if tonie_id.startswith(TUNE_PREFIX):
        return "tune"
    if tonie_id.startswith(ALBUM_PREFIX):
        return "album"
    return names[tonie_id].kind.value if tonie_id in names else None


def _chapter_title(tonie: Tonie | None, index: int) -> str | None:
    if tonie is None or not 0 <= index < len(tonie.chapters):
        return None
    return tonie.chapters[index].title or None


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/analytics",
        probatio.Optional("days"): probatio.Any(
            None, probatio.All(int, probatio.Range(min=1, max=3660))
        ),
        probatio.Optional("limit", default=10): probatio.All(int, probatio.Range(min=1, max=100)),
    }
)
@callback
def websocket_analytics(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return the listening statistics over the last days (None: since the setup)."""
    days: int | None = msg.get("days")
    limit: int = msg["limit"]
    enabled = False
    first_day: str | None = None
    per_tonie: dict[str, int] = {}
    per_box: dict[str, int] = {}
    active_per_box: dict[str, int] = {}
    per_day: dict[str, int] = {}
    placements: dict[str, int] = {}
    names: dict[str, Any] = {}
    box_names: dict[str, str] = {}
    for entry in _loaded_entries(hass):
        runtime = entry.runtime_data
        data = runtime.coordinator.data
        names.update({t.id: t for t in data.tonies.values()})
        # The Tunes and albums as well: their listening is counted under them (see content)
        names.update({t.id: t for t in runtime.coordinator.own_contents()})
        box_names.update({b.box.id: b.box.name for b in data.boxes.values()})
        if runtime.analytics is None:
            continue
        enabled = True
        # What plays right now is booked first, so every view shows the same sums
        runtime.analytics.tick()
        runtime.analytics.save_soon()
        if runtime.analytics.first_day and (
            first_day is None or runtime.analytics.first_day.isoformat() < first_day
        ):
            first_day = runtime.analytics.first_day.isoformat()
        for tonie_id, seconds in runtime.analytics.per_tonie(days).items():
            per_tonie[tonie_id] = per_tonie.get(tonie_id, 0) + seconds
        for box_id, seconds in runtime.analytics.per_box(days).items():
            per_box[box_id] = per_box.get(box_id, 0) + seconds
        for box_id, seconds in runtime.analytics.active_per_box(days).items():
            active_per_box[box_id] = active_per_box.get(box_id, 0) + seconds
        for day, seconds in runtime.analytics.per_day(days).items():
            per_day[day] = per_day.get(day, 0) + seconds
        for tonie_id, times in runtime.analytics.placements_per_tonie(days).items():
            placements[tonie_id] = placements.get(tonie_id, 0) + times
    top = sorted(per_tonie.items(), key=lambda item: (-item[1], item[0]))[:limit]
    top_placed = sorted(placements.items(), key=lambda item: (-item[1], item[0]))[:limit]
    per_chapter: dict[tuple[str, int], int] = {}
    heatmap = [[0] * 24 for _ in range(7)]
    heatmap_boxes: list[dict[str, Any]] = []
    previous: int | None = 0 if days else None
    for entry in _loaded_entries(hass):
        analytics = entry.runtime_data.analytics
        if analytics is None:
            continue
        for key, seconds in analytics.per_chapter(days).items():
            per_chapter[key] = per_chapter.get(key, 0) + seconds
        for weekday, hours in enumerate(analytics.per_weekday_hour(days)):
            for hour, seconds in enumerate(hours):
                heatmap[weekday][hour] += seconds
        heatmap_boxes.extend(
            {
                "box_id": box_id,
                "name": box_names.get(box_id),
                "grid": analytics.per_weekday_hour(days, box_id),
            }
            for box_id in sorted(analytics.hour_boxes(days))
        )
        if days and previous is not None:
            before = analytics.total_before(days)
            previous = None if before is None else previous + before
    ranked = sorted(per_chapter.items(), key=lambda item: (-item[1], item[0]))
    top_chapters = ranked[:limit]
    # The favourites over the same days: by the stars as they are now
    starred: set[tuple[str, int]] = set()
    for entry in _loaded_entries(hass):
        coordinator = entry.runtime_data.coordinator
        for tonie in [*coordinator.data.tonies.values(), *coordinator.own_contents()]:
            # The stars of a figure are kept by one account, also where several have it
            stars = coordinator.stars(tonie.id).indexes(tonie)
            starred.update((tonie.id, index) for index in stars)

    def chapter_row(tonie_id: str, index: int, seconds: int) -> dict[str, Any]:
        tonie = names.get(tonie_id)
        length = tonie.chapters[index].seconds if tonie and index < len(tonie.chapters) else None
        return {
            "tonie_id": tonie_id,
            "name": tonie.name if tonie else None,
            "image_url": tonie.image_url if tonie else None,
            "chapter": index,
            "title": _chapter_title(tonie, index),
            "seconds": seconds,
            # How often the chapter ran through, where its length is known
            "plays": round(seconds / length, 1) if length else None,
        }

    def exists(tonie_id: str, index: int) -> bool:
        tonie = names.get(tonie_id)
        return tonie is not None and (not tonie.chapters or index < len(tonie.chapters))

    counted = sum(per_chapter.values())
    on_favourites = sum(s for key, s in per_chapter.items() if key in starred)
    with_stars = {tonie_id for tonie_id, _ in starred}
    share_per_tonie: dict[str, list[int]] = {}
    for (tonie_id, index), seconds in per_chapter.items():
        if tonie_id in with_stars:
            sums = share_per_tonie.setdefault(tonie_id, [0, 0])
            sums[0] += seconds
            sums[1] += seconds if (tonie_id, index) in starred else 0
    unheard = sorted(
        (
            (per_chapter.get(key, 0), key)
            for key in starred
            # A figure nobody listened to in these days says nothing about its stars
            if key[0] in share_per_tonie and per_chapter.get(key, 0) < UNHEARD_SECONDS
        ),
        key=lambda item: (item[0], item[1]),
    )
    favourite_stats = {
        "count": len(starred),
        "seconds": on_favourites,
        # Of the listening time whose chapter is known
        "counted_seconds": counted,
        "share": round(on_favourites / counted, 3) if counted and starred else None,
        "per_tonie": [
            {
                "tonie_id": tonie_id,
                "name": names[tonie_id].name if tonie_id in names else None,
                "image_url": names[tonie_id].image_url if tonie_id in names else None,
                "seconds": sums[0],
                "favourite_seconds": sums[1],
                "share": round(sums[1] / sums[0], 3) if sums[0] else None,
            }
            for tonie_id, sums in sorted(
                share_per_tonie.items(), key=lambda item: (-item[1][0], item[0])
            )[:limit]
        ],
        # The chapters heard most that have no star: favourites nobody marked yet
        "hidden": [
            chapter_row(tonie_id, index, seconds)
            for (tonie_id, index), seconds in [
                item for item in ranked if item[0] not in starred and exists(*item[0])
            ][:limit]
        ],
        # Stars on chapters that were hardly heard, of figures that were listened to in these days
        "unheard": [
            chapter_row(tonie_id, index, seconds) for seconds, (tonie_id, index) in unheard[:limit]
        ],
    }
    connection.send_result(
        msg["id"],
        {
            "enabled": enabled,
            "days": days,
            "first_day": first_day,
            "total_seconds": sum(per_day.values()),
            "top": [
                {
                    "tonie_id": tonie_id,
                    "name": names[tonie_id].name if tonie_id in names else None,
                    "image_url": names[tonie_id].image_url if tonie_id in names else None,
                    "kind": _kind_of(names, tonie_id),
                    "seconds": seconds,
                }
                for tonie_id, seconds in top
            ],
            "top_placed": [
                {
                    "tonie_id": tonie_id,
                    "name": names[tonie_id].name if tonie_id in names else None,
                    "image_url": names[tonie_id].image_url if tonie_id in names else None,
                    "kind": _kind_of(names, tonie_id),
                    "times": times,
                }
                for tonie_id, times in top_placed
            ],
            "top_chapters": [
                {
                    "tonie_id": tonie_id,
                    "name": names[tonie_id].name if tonie_id in names else None,
                    "image_url": names[tonie_id].image_url if tonie_id in names else None,
                    "chapter": index,
                    "title": _chapter_title(names.get(tonie_id), index),
                    "seconds": seconds,
                }
                for (tonie_id, index), seconds in top_chapters
            ],
            "favourites": favourite_stats if enabled else None,
            # Monday first, 24 hours each; all boxes, and each box on its own
            "heatmap": heatmap,
            "heatmap_boxes": heatmap_boxes,
            # The window of the same length right before, while it was counted in full
            "previous_total_seconds": previous if enabled else None,
            "per_day": [{"day": d, "seconds": s} for d, s in sorted(per_day.items())],
            "per_box": [
                {"box_id": b, "name": box_names.get(b), "seconds": s}
                for b, s in sorted(per_box.items(), key=lambda item: -item[1])
            ],
            # How long each Toniebox 1 was in the network: an indication, no listening time
            "active_per_box": [
                {"box_id": b, "name": box_names.get(b), "seconds": s}
                for b, s in sorted(active_per_box.items(), key=lambda item: -item[1])
            ],
        },
    )


# ---------------------------------------------------------------- lists

_LIST_MESSAGES = {
    "name_empty": "A list needs a name",
    "name_too_long": f"A list's name has at most {NAME_MAX} characters",
    "name_taken": "Another list has this name",
    "too_many_lists": "No more lists fit",
    "invalid_icon": "The icon is no icon of Home Assistant (mdi:…)",
    "unknown_list": "The list is not there any more",
    "unknown_figure": _CHAPTER_MESSAGES["unknown_figure"],
    "no_account": "No account is loaded",
    "other_account": "The figure belongs to another account than the list",
}

type _ListHandler = Callable[[HomeAssistant, dict[str, Any]], Awaitable[StoryboxConfigEntry]]


def _list_command(
    handler: _ListHandler,
) -> Callable[[HomeAssistant, ActiveConnection, dict[str, Any]], Coroutine[Any, Any, None]]:
    """Run a change of the lists; answer with the account's lists, or with why it was refused.

    The player's attribute follows the change.
    """

    @functools.wraps(handler)
    async def run(hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]) -> None:
        try:
            entry = await handler(hass, msg)
        except ListError as err:
            connection.send_error(msg["id"], err.code, _LIST_MESSAGES.get(err.code, err.code))
            return
        entry.runtime_data.coordinator.async_update_listeners()
        answer = {"entry_id": entry.entry_id, "lists": _lists_of(entry)}
        if "list_id" in msg:
            answer["list_id"] = msg["list_id"]
        connection.send_result(msg["id"], answer)

    return run


def _entry_for_list(hass: HomeAssistant, list_id: str) -> StoryboxConfigEntry:
    """Return the account that keeps the list."""
    entry = next((e for e in _loaded_entries(hass) if e.runtime_data.lists.has(list_id)), None)
    if entry is None:
        raise ListError("unknown_list")
    return entry


def _figure_of(hass: HomeAssistant, entry: StoryboxConfigEntry | None, tonie_id: str) -> None:
    """Refuse a figure that is not one of the account's (of any account, of another one)."""
    if entry is not None and entry.runtime_data.coordinator.content(tonie_id) is not None:
        return
    raise ListError(
        "unknown_figure" if _entry_for_content(hass, tonie_id) is None else "other_account"
    )


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/lists/create",
        probatio.Optional("entry_id"): str,
        probatio.Required("name"): str,
        probatio.Optional("icon"): probatio.Any(None, str),
        # A figure to put into the new list at once
        probatio.Optional("tonie_id"): str,
    }
)
@async_response
@_list_command
async def websocket_list_create(hass: HomeAssistant, msg: dict[str, Any]) -> StoryboxConfigEntry:
    """Make a list in an account: the figure's, the one named, or the only one loaded."""
    entries = _loaded_entries(hass)
    tonie_id: str | None = msg.get("tonie_id")
    if "entry_id" in msg:
        entry = next((e for e in entries if e.entry_id == msg["entry_id"]), None)
    elif tonie_id is not None:
        entry = _entry_for_content(hass, tonie_id)
    else:
        entry = entries[0] if len(entries) == 1 else None
    if tonie_id is not None:
        _figure_of(hass, entry, tonie_id)
    if entry is None:
        raise ListError("no_account")
    msg["list_id"] = await entry.runtime_data.lists.async_create(
        msg["name"], msg.get("icon"), tonie_id
    )
    return entry


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/lists/update",
        probatio.Required("list_id"): str,
        probatio.Required("name"): str,
        probatio.Optional("icon"): probatio.Any(None, str),
    }
)
@async_response
@_list_command
async def websocket_list_update(hass: HomeAssistant, msg: dict[str, Any]) -> StoryboxConfigEntry:
    """Rename a list and set its icon (none: no icon)."""
    entry = _entry_for_list(hass, msg["list_id"])
    await entry.runtime_data.lists.async_update(msg["list_id"], msg["name"], msg.get("icon"))
    return entry


@require_admin
@websocket_command(
    {probatio.Required("type"): f"{DOMAIN}/lists/delete", probatio.Required("list_id"): str}
)
@async_response
@_list_command
async def websocket_list_delete(hass: HomeAssistant, msg: dict[str, Any]) -> StoryboxConfigEntry:
    """Delete a list; the figures in it stay as they are."""
    entry = _entry_for_list(hass, msg["list_id"])
    await entry.runtime_data.lists.async_remove(msg["list_id"])
    return entry


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/lists/assign",
        probatio.Required("list_id"): str,
        probatio.Required("tonie_id"): str,
        probatio.Required("member"): bool,
    }
)
@async_response
@_list_command
async def websocket_list_assign(hass: HomeAssistant, msg: dict[str, Any]) -> StoryboxConfigEntry:
    """Put a figure of the account into one of its lists, or take it out (any figure)."""
    entry = _entry_for_list(hass, msg["list_id"])
    if msg["member"]:
        _figure_of(hass, entry, msg["tonie_id"])
    await entry.runtime_data.lists.async_assign(msg["list_id"], msg["tonie_id"], msg["member"])
    return entry


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/favourites/figure",
        probatio.Required("tonie_id"): str,
        probatio.Required("favourite"): bool,
    }
)
@async_response
async def websocket_favourite_figure(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Mark a whole figure (or Tune) of an account as a favourite, or take the mark off."""
    entry = _entry_for_content(hass, msg["tonie_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_figure", _CHAPTER_MESSAGES["unknown_figure"])
        return
    coordinator = entry.runtime_data.coordinator
    stars = coordinator.stars(msg["tonie_id"])
    await stars.async_set_figure(msg["tonie_id"], msg["favourite"])
    # The player's attribute follows
    coordinator.async_update_listeners()
    connection.send_result(msg["id"], {"favourite_figure": stars.figure(msg["tonie_id"])})


@require_admin
@websocket_command({probatio.Required("type"): f"{DOMAIN}/refresh"})
@async_response
async def websocket_refresh(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Read every account from the cloud now, not at the next poll: the figures, discs and Tunes.

    The page reads the library and the overview anew afterwards.
    """
    coordinators = [e.runtime_data.coordinator for e in _loaded_entries(hass)]
    await asyncio.gather(*(c.async_refresh() for c in coordinators))
    if coordinators and all(c.last_poll_failed for c in coordinators):
        connection.send_error(msg["id"], "cloud_error", "The cloud did not answer")
        return
    connection.send_result(msg["id"], {"accounts": len(coordinators)})


# ------------------------------------------------------------ creative albums


def _entry_for_album(hass: HomeAssistant, album_id: str) -> StoryboxConfigEntry | None:
    """Return the account that keeps a creative album."""
    return next(
        (e for e in _loaded_entries(hass) if e.runtime_data.albums.get(album_id) is not None),
        None,
    )


async def _answer_with_album(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
    entry: StoryboxConfigEntry,
    change: Coroutine[Any, Any, Album],
) -> None:
    """Run a change to a creative album and answer with the album as it is then."""
    try:
        album = await change
    except AlbumError as err:
        connection.send_error(msg["id"], err.code, err.message)
        return
    except OSError as err:
        _LOGGER.warning("A creative album could not be changed: %s", err)
        connection.send_error(msg["id"], "album_failed", str(err))
        return
    entry.runtime_data.coordinator.async_update_listeners()
    connection.send_result(
        msg["id"], {"album": _album_dict(album, entry.runtime_data.coordinator, entry)}
    )


_ALBUM_NAME = probatio.All(str, probatio.Strip, probatio.Length(min=1, max=ALBUM_NAME_MAX))


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/album/create",
        probatio.Required("entry_id"): str,
        probatio.Required("name"): _ALBUM_NAME,
    }
)
@async_response
async def websocket_album_create(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Make an empty creative album for an account."""
    entry = next((e for e in _loaded_entries(hass) if e.entry_id == msg["entry_id"]), None)
    if entry is None:
        connection.send_error(msg["id"], "unknown_entry", "No such account is loaded")
        return
    await _answer_with_album(
        hass, connection, msg, entry, entry.runtime_data.albums.async_create(msg["name"])
    )


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/album/update",
        probatio.Required("album_id"): str,
        probatio.Optional("name"): _ALBUM_NAME,
        # Library IDs in the order the figure plays them
        probatio.Optional("items"): [str],
        # As the bought figures name them; None: none
        probatio.Optional("genre"): probatio.Any(
            None,
            {
                probatio.Required("key"): probatio.All(str, probatio.Length(min=1, max=GENRE_MAX)),
                probatio.Optional("title"): probatio.Any(
                    None, probatio.All(str, probatio.Length(max=GENRE_MAX))
                ),
            },
        ),
        probatio.Optional("min_age"): probatio.Any(
            None, probatio.All(int, probatio.Range(min=0, max=AGE_MAX))
        ),
        probatio.Optional("language"): probatio.Any(
            None, probatio.All(str, probatio.Match(LANGUAGE))
        ),
    }
)
@async_response
async def websocket_album_update(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Change a creative album: name, files and their order, genre, age, language.

    Figures it lies on keep playing it as it was until they are brought up to date.
    """
    entry = _entry_for_album(hass, msg["album_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_album", _CHAPTER_MESSAGES["unknown_album"])
        return
    library = hass.data[collection.DATA_COLLECTION]
    changes = {k: msg[k] for k in ("name", "items", "genre", "min_age", "language") if k in msg}
    # The page offers only files it listed, so the entries as last read suffice
    known = [i for i in changes.get("items", ()) if library.item(i) is not None]
    await _answer_with_album(
        hass,
        connection,
        msg,
        entry,
        entry.runtime_data.albums.async_update(msg["album_id"], known, **changes),
    )


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/album/image",
        probatio.Required("album_id"): str,
        # Uploaded through /api/file_upload; None takes the picture away
        probatio.Required("file_id"): probatio.Any(None, str),
    }
)
@async_response
async def websocket_album_image(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Give a creative album a picture of its own, or take it away: the figure's shows then."""
    entry = _entry_for_album(hass, msg["album_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_album", _CHAPTER_MESSAGES["unknown_album"])
        return

    def read() -> tuple[bytes, str]:
        try:
            with process_uploaded_file(hass, msg["file_id"]) as path:
                return read_image(path)
        except ValueError as err:
            raise AlbumError("unknown_file") from err

    async def change() -> Album:
        image = await hass.async_add_executor_job(read) if msg["file_id"] else None
        return await entry.runtime_data.albums.async_set_image(hass, msg["album_id"], image)

    await _answer_with_album(hass, connection, msg, entry, change())


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/album/remove",
        probatio.Required("album_id"): str,
    }
)
@async_response
async def websocket_album_remove(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Delete a creative album; figures it lies on keep their chapters as creative ones."""
    entry = _entry_for_album(hass, msg["album_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_album", _CHAPTER_MESSAGES["unknown_album"])
        return
    await entry.runtime_data.albums.async_remove(hass, msg["album_id"])
    entry.runtime_data.coordinator.async_update_listeners()
    _LOGGER.info("Deleted a creative album")
    connection.send_result(msg["id"])


@require_admin
@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/figure/album",
        probatio.Required("tonie_id"): str,
        # The album to lay on or bring up to date; None takes the one there off
        probatio.Required("album_id"): probatio.Any(None, str),
        # With album_id None: forget the album the figure was given and leave its
        # chapters as they are, after they were changed elsewhere
        probatio.Optional("forget", default=False): bool,
    }
)
@async_response
async def websocket_figure_album(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Lay a creative album on a creative figure, bring it up to date or take it off.

    The command subscribes, as adding from a link does: the events name the
    stage ("clear", "upload" with the file and how many are done, "arrange")
    and end with "done" and the figure, or "error" with a code and a message.
    Leaving early does not stop it: chapters half uploaded would be lost.
    """
    entry = _entry_for_tonie(hass, msg["tonie_id"])
    if entry is None:
        connection.send_error(msg["id"], "unknown_figure", _CHAPTER_MESSAGES["unknown_figure"])
        return
    coordinator = entry.runtime_data.coordinator
    msg_id: int = msg["id"]
    if msg["forget"] and msg["album_id"] is None:
        await coordinator.async_forget_album(msg["tonie_id"])
        connection.subscriptions[msg_id] = lambda: None
        connection.send_result(msg_id)
        tonie = coordinator.data.tonies.get(msg["tonie_id"])
        connection.send_event(
            msg_id,
            {"stage": "done", "figure": _figure_answer(coordinator, tonie) if tonie else None},
        )
        return

    @callback
    def tell(event: dict[str, Any]) -> None:
        if event.get("stage") == "error":
            _LOGGER.warning(
                "Laying a creative album on a figure failed: %s (%s)",
                event.get("message"),
                event.get("code"),
            )
        if msg_id in connection.subscriptions:
            connection.send_event(msg_id, event)

    async def run() -> None:
        try:
            tonie = await coordinator.async_set_album(msg["tonie_id"], msg["album_id"], tell)
        except ChapterError as err:
            tell({"stage": "error", "code": err.code, "message": _chapter_message(err)})
        except CloudError as err:
            tell({"stage": "error", "code": "cloud_error", "message": str(err)})
        except collection.CollectionError as err:
            tell({"stage": "error", "code": err.code, "message": err.message})
        except asyncio.CancelledError:
            tell({"stage": "error", "code": "unloaded", "message": "Storybox Plus was reloaded"})
            raise
        except Exception as err:  # The page must hear the end either way
            _LOGGER.exception("Laying a creative album on a figure failed")
            tell({"stage": "error", "code": "unknown_error", "message": str(err)})
        else:
            tell({"stage": "done", "figure": _figure_answer(coordinator, tonie)})

    connection.subscriptions[msg_id] = lambda: None
    connection.send_result(msg_id)
    entry.async_create_background_task(hass, run(), f"{DOMAIN} creative album")

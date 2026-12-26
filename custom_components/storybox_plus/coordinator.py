"""Polling of the cloud and the live state from the push channel."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
import logging
from typing import Any

from yarl import URL

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_HOME, STATE_NOT_HOME, STATE_OFF, STATE_ON
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.event import (
    async_call_later,
    async_track_point_in_utc_time,
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import bedtime, collection, fetcher, night, repeat, speech
from .albums import Album, CreativeAlbums, Placed, Placement
from .analytics import Analytics
from .battery import BatteryStats
from .cloud import (
    TOPIC_ALARM,
    TOPIC_BATTERY,
    TOPIC_FRESH_TONIES,
    TOPIC_HEADPHONES,
    TOPIC_ONLINE,
    TOPIC_PLAYBACK,
    TOPIC_SETTINGS_APPLIED,
    TOPIC_SLEEP_TIMER,
    TOPIC_VOLUME,
    Alarm,
    AlarmRing,
    Auth,
    Battery,
    BedtimeSchedule,
    Box,
    Chapter,
    CloudAuthError,
    CloudClient,
    CloudError,
    CloudNotice,
    FreshTonie,
    Headphones,
    Household,
    Member,
    Playback,
    PushClient,
    PushEvent,
    SleepTimer,
    Tonie,
    TonieDetails,
    TonieKind,
    Tune,
    Volume,
    contract,
)
from .cloud.models import (
    CLASSIC_SETTINGS,
    FEATURE_SETTINGS,
    LIVE_SETTINGS,
    SETTING_FIELDS,
    STEPPED_SETTINGS,
    VOLUME_STEPS,
)
from .cloud.rest import CHAPTER_TITLE_MAX, short_ids
from .const import (
    ALBUM_PREFIX,
    CLASSIC_ONLINE_WINDOW,
    CLOUD_INFO_INTERVAL,
    DOMAIN,
    OWN_KEYS,
    RETRY_INTERVAL,
    STALE_AFTER_POLLS,
    TESTED_BACKEND_RELEASE,
    TUNE_PREFIX,
    UNAVAILABLE_AFTER_FAILURES,
    UPDATE_INTERVAL,
)
from .conversions import Conversions
from .favourites import Action, FavouriteChapters, Plan, Steering
from .ids import account_identifier, box_of
from .limits import Limit, Limits
from .lists import FigureLists
from .night import NightMode, NightModes
from .notices import CloudNotices
from .preferences import LOCKABLE, Preferences
from .shuffle import MIN_CHAPTERS, ShuffleOnSwap, new_order
from .volumes import FigureVolumes

_LOGGER = logging.getLogger(__name__)
# A box paused for a limit is paused again after this long at the earliest; started again
# sooner, it is paused once the time is over, so it never plays on longer
LIMIT_RETRY = timedelta(seconds=2)
LIMIT_REASONS = {
    "blocked": "the figure is blocked",
    "figure": "the figure reached its listening limit",
    "box": "the box reached its listening limit",
}


@dataclass(frozen=True, slots=True)
class _Usage:
    """A limit that counts for a figure on a box, and how much of it is used."""

    reason: str  # figure or box
    limit: Limit
    used: int
    key: dict[str, str]  # how analytics names the figure or the box


# The recorded live channel (log.py): its lines go to the page, not to Home Assistant's log
_LIVE = logging.getLogger(f"{__package__}.live")

# A box that is still offline this long after it said so went to sleep
ASLEEP_AFTER = timedelta(seconds=30)

type PlacementListener = Callable[[str | None, str | None], None]
type NoticeListener = Callable[[CloudNotice], None]

# Bought figures asked for their chapters per poll, when the library gave none
DETAILS_PER_POLL = 5
# A box that told nothing about a figure's chapters is asked again after this
# long, or as soon as the figure is placed again
LENGTHS_RETRY = timedelta(hours=1)
# A chapter that plays may be this many seconds off the length kept for it
# (the box names whole seconds); further off, it is another chapter
LENGTH_TOLERANCE = 2.0
# A figure whose chapters were written while the cloud converted them is written once more
# when it is done: how often it is read for that, how many reads at that pace, the pace
# after them (a conversion that hangs), and how many failures end it
SAVE_AGAIN_PAUSE = 20.0
SAVE_AGAIN_QUICK = 30
SAVE_AGAIN_SLOW = 300.0
SAVE_AGAIN_FAILURES = 3


class BoxError(HomeAssistantError):
    """A change to a box's settings or bedtimes that is refused before the cloud is asked.

    The code names why: "unknown_box", "no_alarm" (the box rings no alarms),
    "unknown_schedule", "not_supported" (a setting this box does not have) or
    "alarm_too_soon" (a wake-up light less than five minutes ahead).
    """

    def __init__(self, code: str) -> None:
        """Keep the code; it is the message as well."""
        super().__init__(code)
        self.code = code


# The cloud carries out a Tune change after answering it: it is read this often,
# this many seconds apart, before the change counts as not done
TUNE_CONFIRM_TRIES = 6
TUNE_CONFIRM_PAUSE = 2.0
# The cloud may answer an added chapter with the figure as it was and show the
# chapter a moment later: the figure is read again this often, this many
# seconds apart, before the chapter counts as missing
CHAPTER_CONFIRM_TRIES = 5
CHAPTER_CONFIRM_PAUSE = 2.0
# After an alarm stopped, the box may stay at the alarm's volume (seen 29.11.2026: a
# story at level 1 went on at level 12). A louder level reported this soon after is
# set back to the one from before the alarm.
AFTER_RING = timedelta(seconds=15)
# As its alarm starts to ring the box reports no figure, and the same figure again once
# the alarm stopped (seen 29.11.2026: 0.5 s after the alarm's time, before the box says
# the timer completed). Within these seconds of the alarm's time a figure that leaves keeps
# its level; one that is not back this many seconds after the alarm stopped is taken off.
RING_WINDOW = 60.0
BACK_AFTER_RING = 10.0
# A Toniebox 2 falls asleep 300 s after its last use, to the second (30.11.2026), and no
# command but a change of its settings counts as use: setPosition, pause, the sleep timer
# do not; alarm-preview does, but sounds. Its light ring brightness, written back
# unchanged this often, holds it awake without a sound (tested for 20 minutes).
KEEP_AWAKE_EVERY = timedelta(minutes=4)
# A chapter the cloud does not show yet, though it told a box the figure changed,
# is looked for again this many seconds later
FRESH_READ_AGAIN = 30.0
# In a recording of the live channel: who sent a command (None: not a command)
_SENDER = {None: "", True: " · from Storybox Plus", False: " · from the app or another client"}


@dataclass(slots=True)
class _Ring:
    """A box's level around an alarm: the one before it, whether the box reported
    one while it rang, and once it stopped, until when a louder one is set back."""

    before: int
    heard: bool = False
    until: datetime | None = None


@dataclass(slots=True)
class _Heard:
    """What a box reported of the creative figure on it: the content version, the length
    per chapter it played, and whether the figure was read again as they did not fit."""

    tonie_id: str
    version: int | None
    seconds: dict[int, float] = field(default_factory=dict)
    read: bool = False


class ChapterError(HomeAssistantError):
    """A change to the chapters of a figure that is refused before the cloud is asked.

    The code names why: "unknown_figure", "not_creative" (only creative
    figures take chapters), "unknown_chapter", "fetcher_missing" (no app to
    fetch a link with) or "too_long". A text says more where the code alone
    does not.
    """

    def __init__(self, code: str, text: str | None = None) -> None:
        """Keep the code; without a text it is the message as well."""
        super().__init__(text or code)
        self.code = code
        self.text = text


@dataclass(slots=True)
class BoxState:
    """A box: what the REST API says plus what the push channel reported since."""

    box: Box
    online: bool | None = None
    battery: Battery | None = None
    playback: Playback | None = None
    volume: Volume | None = None
    sleep_timer: SleepTimer | None = None
    headphones: Headphones | None = None
    # The tone the box's alarm rings right now; None while none rings
    ringing: str | None = None
    last_push: datetime | None = None
    # When the push channel last said the box came online
    online_since: datetime | None = None
    # The bedtime schedules of a box that rings alarms; None until read once
    schedules: tuple[BedtimeSchedule, ...] | None = None

    @property
    def tonie_id(self) -> str | None:
        """Return the figure on the box, from the push channel if it has one."""
        if self.playback is not None:
            return self.playback.tonie_id
        return self.box.placed_tonie_id

    @property
    def playing(self) -> bool:
        """Return whether the box plays right now."""
        return self.playback is not None and self.playback.playing


@dataclass(slots=True)
class CloudState:
    """Everything the integration knows."""

    households: dict[str, Household] = field(default_factory=dict)
    boxes: dict[str, BoxState] = field(default_factory=dict)
    tonies: dict[str, Tonie] = field(default_factory=dict)
    push_connected: bool = False
    polled_at: datetime | None = None

    def box_by_mac(self, mac: str) -> BoxState | None:
        """Return the box with the MAC the push channel named."""
        return next((b for b in self.boxes.values() if b.box.mac == mac), None)


@dataclass(slots=True)
class RuntimeData:
    """Objects shared by the platforms of one entry."""

    auth: Auth
    client: CloudClient
    push: PushClient
    coordinator: StoryboxCoordinator
    analytics: Analytics | None
    battery_stats: BatteryStats
    favourites: FavouriteChapters
    night_modes: NightModes
    volumes: FigureVolumes
    notices: CloudNotices
    preferences: Preferences
    shuffles: ShuffleOnSwap
    limits: Limits
    lists: FigureLists
    albums: CreativeAlbums


type StoryboxConfigEntry = ConfigEntry[RuntimeData]


class StoryboxCoordinator(DataUpdateCoordinator[CloudState]):
    """Reads the cloud every 5 minutes and takes the live state as it comes.

    A single failed poll keeps the last values and is repeated after a minute;
    only several failed polls in a row make the entities unavailable.
    """

    config_entry: StoryboxConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: StoryboxConfigEntry,
        client: CloudClient,
        push: PushClient,
        analytics: Analytics | None,
        details_store: Store[dict[str, Any]],
        battery_stats: BatteryStats,
        favourites: FavouriteChapters,
        night_modes: NightModes,
        volumes: FigureVolumes,
        notices: CloudNotices,
        preferences: Preferences,
        shuffles: ShuffleOnSwap,
        limits: Limits,
        albums: CreativeAlbums | None = None,
        conversions: Conversions | None = None,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=UPDATE_INTERVAL
        )
        self.client = client
        self.push = push
        self.favourites = favourites
        self.night_modes = night_modes
        self.volumes = volumes
        self.notices = notices
        self.preferences = preferences
        self.shuffles = shuffles
        self.limits = limits
        # The account's creative albums and what they put on its figures
        self.albums = albums if albums is not None else CreativeAlbums(None)
        # Since when chapters convert, and the library files chapters came from
        self.conversions = conversions if conversions is not None else Conversions(None)
        # Creative figures an album is being laid on, brought up to date or taken off
        self._album_busy: set[str] = set()
        # Per box: the check when a limit runs out, and when it was last paused for one
        self._limit_timers: dict[str, CALLBACK_TYPE] = {}
        self._limit_paused: dict[str, datetime] = {}
        # Creative figures being shuffled right now
        self._shuffling: set[str] = set()
        # Read now and then: the box pictures by colour and the cloud backend's version
        self.box_pictures: dict[str, str] = {}
        # The members of each household, read with the cloud info
        self.members: dict[str, list[Member]] = {}
        # The Tunes the account bought; None until read once
        self.tunes: list[Tune] | None = None
        self.backend_version: str | None = None
        self._cloud_info_at: datetime | None = None
        # Notifications of the cloud waiting for the event entity, and the entity's listener
        self._notice_listener: NoticeListener | None = None
        self._notices_waiting: list[CloudNotice] = []
        # Per box: the next change of the night mode, and a change being sent
        self._night_timers: dict[str, CALLBACK_TYPE] = {}
        self._night_busy: set[str] = set()
        # box_id -> the timer that holds a box awake, while it does
        self._keep_awake: dict[str, CALLBACK_TYPE] = {}
        self.analytics = analytics
        self.battery_stats = battery_stats
        self._failures = 0
        # Polls in a row a box with a device was missing from
        self._missing_polls: dict[str, int] = {}
        self._placement_listeners: dict[str, list[PlacementListener]] = defaultdict(list)
        # The chapters of bought figures come only from the box they stand on
        # (playback info); they are kept so the page knows them afterwards.
        # Creative figures are left out: the cloud names and times their
        # chapters itself, with the IDs a change of them needs.
        self._details_store = details_store
        self._details: dict[str, TonieDetails] = {}
        # Figures the app's detail query knew nothing about, for this run
        self._details_missing: set[str] = set()
        # Figures a box told nothing (more) about, with the time it was asked
        self._lengths_asked: dict[str, datetime] = {}
        # Figures whose kept chapters did not fit what a box plays: the content
        # version it named, whether the chapter that played differed (else only the
        # version did) and when the chapters were read again for it
        self._reread: dict[str, tuple[int | None, bool, datetime]] = {}
        # Per figure: when the cloud last told a box that its content changed, and the
        # read of a figure the cloud showed a change of late
        self._fresh: dict[str, datetime] = {}
        self._fresh_timers: dict[str, CALLBACK_TYPE] = {}
        # Per figure to be written once more: the next look, the looks and failures so far
        self._save_again_timers: dict[str, CALLBACK_TYPE] = {}
        self._save_again_looks: dict[str, tuple[int, int]] = {}
        # Reading a figure and writing it back leaves no gap for a chapter added meanwhile
        self._chapters_lock = asyncio.Lock()
        # Per box: the lengths it reported of the creative figure on it
        self._heard: dict[str, _Heard] = {}
        # Per box: the wake-up the integration armed last, when it last sent a command,
        # how often it tried for which step since the box came online, and the next check
        self._armed: dict[str, datetime] = {}
        self._alarm_sent: dict[str, datetime] = {}
        self._alarm_tries: dict[str, tuple[datetime | None, int]] = {}
        self._alarm_timers: dict[str, CALLBACK_TYPE] = {}
        # Per box: its level around the alarm that rings or just stopped
        self._ring: dict[str, _Ring] = {}
        # Per box: the figure with a level the box dropped as its alarm rang, kept until
        # it is back, and the look whether it came back after the alarm stopped
        self._held: dict[str, CALLBACK_TYPE | None] = {}
        # One check of the cloud's interface at a time
        self._cloud_check_lock = asyncio.Lock()
        # Per box: the look whether it stayed offline, for the favourites
        self._asleep_timers: dict[str, CALLBACK_TYPE] = {}
        # Per box: the playback report before the last, for the repeat (kept in the preferences)
        self._repeat_last: dict[str, Playback] = {}
        # Per Toniebox 1 the entity that tells whether it is in the network, as watched now
        self._presence_watched: dict[str, str] = {}
        self._presence_unsub: CALLBACK_TYPE | None = None
        # The first poll has put its boxes together: from then on there is data
        self._polled = False
        entry.async_on_unload(self._cancel_alarm_timers)
        entry.async_on_unload(self._cancel_fresh_timers)
        entry.async_on_unload(self._cancel_save_again_timers)
        entry.async_on_unload(self._cancel_asleep_timers)
        entry.async_on_unload(self._cancel_held_timers)
        entry.async_on_unload(self._cancel_night_timers)
        entry.async_on_unload(self._cancel_keep_awake)
        entry.async_on_unload(self._unwatch_presence)
        entry.async_on_unload(self._cancel_limit_timers)
        # Watched only while a figure is blocked or something has a limit
        self._midnight_unsub: CALLBACK_TYPE | None = None
        entry.async_on_unload(self._unwatch_midnight)

    @callback
    def async_update_listeners(self) -> None:
        """Note the chapters that convert, then tell the entities."""
        if self.data is not None:
            self.conversions.note(self.data.tonies.values())
            # Also those a restart interrupted
            for tonie_id in self.conversions.save_again - self._save_again_timers.keys():
                if tonie_id not in self._save_again_looks:
                    self._save_again_later(tonie_id)
        super().async_update_listeners()

    async def async_load_details(self) -> None:
        """Read the chapters learned in earlier runs."""
        data = await self._details_store.async_load()
        if data and isinstance(data.get("tonies"), dict):
            for tonie_id, raw in data["tonies"].items():
                if isinstance(raw, dict) and (details := _details_from_dict(raw)).chapters:
                    self._details[tonie_id] = details

    # ------------------------------------------------------------ polling

    @property
    def last_poll_failed(self) -> bool:
        """Return whether the last poll of the cloud failed (its values were kept)."""
        return self._failures > 0

    async def _async_update_data(self) -> CloudState:
        try:
            library = await self.client.async_library()
        except CloudAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except CloudError as err:
            self._failures += 1
            self.update_interval = RETRY_INTERVAL
            if self.data is None or self._failures >= UNAVAILABLE_AFTER_FAILURES:
                raise UpdateFailed(
                    translation_domain=DOMAIN,
                    translation_key="update_failed",
                    translation_placeholders={"error": str(err)},
                ) from err
            _LOGGER.debug("Poll %s failed, keeping the last values: %s", self._failures, err)
            return self.data
        self._failures = 0
        self.update_interval = UPDATE_INTERVAL

        previous = self.data
        state = CloudState(
            households={h.id: h for h in library.households},
            tonies={t.id: t for t in library.tonies},
            push_connected=self.push.connected,
            polled_at=dt_util.utcnow(),
        )
        for box in library.boxes:
            placed = box.placed_tonie_id
            tonie = state.tonies.get(placed) if placed is not None else None
            if placed is not None and self._needs_lengths(tonie):
                await self._async_fetch_details(
                    box.id, placed, named=bool(tonie and tonie.chapters)
                )
        await self._async_ask_library_details(state.tonies)
        state.tonies = {t.id: self._with_details(t) for t in library.tonies}
        for box in library.boxes:
            before = previous.boxes.get(box.id) if previous else None
            if before is not None:
                box_state = replace(before, box=box)
                if not box.live or before.last_push is None:
                    box_state.online = _online_from_rest(box)
            else:
                box_state = BoxState(box=box, online=_online_from_rest(box))
            if (entity_id := self.presence_entity(box)) is not None:
                box_state.online = self._presence_online(entity_id)
            state.boxes[box.id] = box_state
            if box.alarm_capable:
                await self._async_read_schedules(box_state)
            else:
                box_state.schedules = None
        self.push.set_boxes(b.box.mac for b in state.boxes.values() if b.box.live and b.box.mac)
        self._remove_stale_devices(state)
        self._drop_stale_repeats(state)
        now = dt_util.utcnow().timestamp()
        # The stars of the Tunes are kept as those of figures of the account
        tunes = {TUNE_PREFIX + t.id for t in self.tunes or ()} | self.albums.keys()
        # Before the first read of the Tunes succeeded, their stars are not judged
        self.favourites.keep(
            set(state.boxes),
            set(state.tonies) | tunes,
            now,
            unknown=TUNE_PREFIX if self.tunes is None else None,
        )
        for box_state in state.boxes.values():
            # A Toniebox 2 that is switched off: the figure it wakes with counts as placed
            if box_state.box.live and box_state.online is False and not box_state.playing:
                self.runs(box_state.box.id).away(box_state.box.id, now)
            self._check_keep_awake(box_state)
        for gone in set(self._keep_awake) - set(state.boxes):
            self._keep_awake.pop(gone)()
        self._watch_presence(state)
        if self.analytics is not None:
            self.analytics.tick()
            self.analytics.save_soon()
        self.battery_stats.tick()
        self.battery_stats.save_soon()
        for box_state in state.boxes.values():
            self._check_alarm(box_state, state)
            self._check_night(box_state)
            self._enforce_limits(box_state)
        self._watch_midnight()
        await self._async_read_notices()
        await self._async_auto_lock(state)
        await self.async_read_tunes()
        await self._async_read_cloud_info(state)
        self._follow_box_names(state)
        self._settle_presence(state)
        return state

    async def async_read_tunes(self) -> bool:
        """Read the bought Tunes now; a failed read keeps the last ones and answers False.

        A Tune that came onto a figure or left one since the last read is
        logged, whoever laid it on or took it off.
        """
        try:
            tunes = await self.client.async_tunes()
        except CloudError as err:
            _LOGGER.debug("Tunes not read: %s", err)
            return False
        if self.tunes is not None:
            before = {t.id: set(t.assigned) for t in self.tunes}
            for tune in tunes:
                was = before.get(tune.id, set())
                for tonie_id in sorted(set(tune.assigned) - was):
                    _LOGGER.info("Tune %r lies on %s now", tune.title, self._figure_name(tonie_id))
                for tonie_id in sorted(was - set(tune.assigned)):
                    _LOGGER.info("Tune %r left %s", tune.title, self._figure_name(tonie_id))
        self.tunes = tunes
        return True

    def _figure_name(self, tonie_id: str) -> str:
        """A figure as the log names it: its name and the start of its ID."""
        tonie = self.data.tonies.get(tonie_id) if self.data else None
        name = tonie.name if tonie else "figure"
        return f"{name!r} ({tonie_id[:6]}…)"

    def tune_fits(self, tune: Tune) -> list[str]:
        """Return the figures a Tune can be laid on now: those it fits and does not lie on.

        A Tune laid on as often as it may be fits none until it is taken off one.
        """
        if tune.remaining is not None and tune.remaining < 1:
            return []
        fits = set(tune.suitable) | set(tune.compatible)
        if tune.all_creative:
            fits |= {t.id for t in self.data.tonies.values() if t.kind is TonieKind.CREATIVE}
        return sorted(t for t in fits if t in self.data.tonies and t not in tune.assigned)

    def tune_on(self, tonie_id: str) -> Tune | None:
        """Return the Tune that lies on a figure, if any."""
        return next((t for t in self.tunes or () if tonie_id in t.assigned), None)

    def content(self, tonie_id: str | None) -> Tonie | None:
        """Return what a box plays of a figure: the figure, or the Tune that lies on it.

        A figure that carries a Tune plays the Tune's chapters, so it counts as
        the Tune: a bought figure of its own (TUNE_PREFIX and the Tune's ID),
        whose chapters, stars and order of favourites belong to the Tune
        wherever it lies. The ID of such a Tune names it directly.
        """
        if tonie_id is None:
            return None
        if tonie_id.startswith(ALBUM_PREFIX):
            album = self.albums.get(tonie_id.removeprefix(ALBUM_PREFIX))
            return self.album_as_tonie(album) if album is not None else None
        if tonie_id.startswith(TUNE_PREFIX):
            tune = self.tune(tonie_id.removeprefix(TUNE_PREFIX))
        else:
            tune = self.tune_on(tonie_id)
        if tune is None:
            # A creative album plays like a bought figure as well, while the figure holds it
            if (album := self.album_on(tonie_id)) is not None:
                return self.album_as_tonie(album, tonie_id)
            return self.tonie(tonie_id)
        return self.tune_as_tonie(tune)

    def tune(self, tune_id: str) -> Tune | None:
        """Return the bought Tune with the ID, if any."""
        return next((t for t in self.tunes or () if t.id == tune_id), None)

    @staticmethod
    def tune_as_tonie(tune: Tune) -> Tonie:
        """Return a Tune as what it plays like: a bought figure of its own (see content)."""
        return Tonie(
            id=TUNE_PREFIX + tune.id,
            household_id="",
            kind=TonieKind.CONTENT,
            name=tune.title,
            series=tune.series,
            image_url=tune.image_url,
            chapters=tune.chapters,
            seconds_total=tune.seconds,
            language=tune.language,
            genre_key=tune.genre_key,
            genre_title=tune.genre_title,
            min_age=tune.min_age,
        )

    # ------------------------------------------------------- creative albums

    def album_on(self, tonie_id: str) -> Album | None:
        """Return the creative album a figure holds: exactly the chapters it put there.

        A figure whose chapters were changed elsewhere holds it no more.
        """
        placement = self.albums.placement(tonie_id)
        tonie = self.data.tonies.get(tonie_id) if placement is not None and self.data else None
        if placement is None or tonie is None or tonie.kind is not TonieKind.CREATIVE:
            return None
        if tuple(c.id for c in tonie.chapters) != placement.chapter_ids:
            return None
        return self.albums.get(placement.album_id)

    def album_state(self, tonie_id: str) -> tuple[Album, str] | None:
        """Return the album put on a figure and how the figure holds it, if one was put there.

        "current": as the album is now; "outdated": the album changed since,
        the figure plays it as it was; "changed": the figure's chapters were
        changed elsewhere, it is a creative figure again.
        """
        placement = self.albums.placement(tonie_id)
        album = self.albums.get(placement.album_id) if placement is not None else None
        if placement is None or album is None:
            return None
        if self.album_on(tonie_id) is None:
            return album, "changed"
        have = [(c.item_id, c.title) for c in placement.chapters]
        return album, "current" if self._album_wanted(album, placement) == have else "outdated"

    def album_playing(self, tonie_id: str) -> tuple[Album, bool] | None:
        """Return the album a figure plays and whether it is outdated; None with a Tune or none.

        A Tune on the figure wins; a figure changed elsewhere plays its own chapters.
        """
        if self.tune_on(tonie_id) is not None:
            return None
        state = self.album_state(tonie_id)
        if state is None or state[1] == "changed":
            return None
        return state[0], state[1] == "outdated"

    def _album_wanted(
        self, album: Album, placement: Placement | None = None
    ) -> list[tuple[str, str]]:
        """The files of an album with the titles their chapters get, in order.

        A file the library lost keeps the title it had on the figure.
        """
        library = self.hass.data.get(collection.DATA_COLLECTION)
        before = {c.item_id: c.title for c in placement.chapters} if placement else {}
        wanted = []
        for item_id in album.items:
            item = library.item(item_id) if library is not None else None
            title = item.title[:CHAPTER_TITLE_MAX] if item is not None else before.get(item_id, "")
            wanted.append((item_id, title))
        return wanted

    def album_figures(self, album_id: str) -> list[str]:
        """The figures that hold the album now (as it is or as it was)."""
        return [t for t in self.albums.placed_on(album_id) if self.album_on(t) is not None]

    def album_as_tonie(self, album: Album, tonie_id: str | None = None) -> Tonie:
        """Return an album as what it plays like: a bought figure of its own (see content).

        On a figure, its chapters are those the figure holds, in the figure's
        order; on its own, the files of the album now. A chapter's ID is the
        library file it came from, so its star stays with it. Without a picture
        of its own, the album shows that of the figure it lies on.
        """
        lengths: dict[str, Chapter] = {}
        figures = [tonie_id] if tonie_id else self.album_figures(album.id)
        for figure_id in figures:
            placement = self.albums.placement(figure_id)
            tonie = self.data.tonies.get(figure_id) if self.data else None
            if placement is None or tonie is None:
                continue
            for placed, chapter in zip(placement.chapters, tonie.chapters, strict=False):
                lengths.setdefault(placed.item_id, chapter)
        placement = self.albums.placement(tonie_id) if tonie_id else None
        if placement is not None:
            items = [(c.item_id, c.title) for c in placement.chapters]
        else:
            library = self.hass.data.get(collection.DATA_COLLECTION)
            items = [
                (i, item.title[:CHAPTER_TITLE_MAX])
                for i in album.items
                if library is not None and (item := library.item(i)) is not None
            ]
        image = album.image_url
        if image is None:
            figure = next((self.data.tonies.get(f) for f in figures if self.data), None)
            image = figure.image_url if figure is not None else None
        return Tonie(
            id=album.key,
            household_id="",
            kind=TonieKind.CONTENT,
            name=album.name,
            image_url=image,
            language=album.language,
            chapters=tuple(
                Chapter(
                    id=item_id,
                    title=title,
                    seconds=lengths[item_id].seconds if item_id in lengths else None,
                    transcoding=lengths[item_id].transcoding if item_id in lengths else False,
                )
                for item_id, title in items
            ),
            genre_key=album.genre_key,
            genre_title=album.genre_title,
            min_age=album.min_age,
        )

    def album_contents(self) -> list[Tonie]:
        """Return every creative album as what it plays like: a bought figure (see content)."""
        return [self.album_as_tonie(a) for a in self.albums.all()]

    async def async_set_album(
        self,
        tonie_id: str,
        album_id: str | None,
        progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> Tonie:
        """Lay a creative album on a creative figure, bring it up to date, or take it off (None).

        Laid on, the figure holds the album's files and nothing else: its other
        chapters go. Laid on again (the same album), the figure gets what
        changed: files that left the album go, new ones are uploaded, the order
        and titles follow; chapters already there are not uploaded again. Taken
        off, the figure is empty. A Tune on the figure refuses all of it.
        """
        tonie = self._creative(tonie_id)
        album: Album | None = None
        if album_id is not None and (album := self.albums.get(album_id)) is None:
            raise ChapterError("unknown_album")
        if album is None and self.albums.placement(tonie_id) is None:
            raise ChapterError("no_album")
        if tonie_id in self._album_busy:
            raise ChapterError("album_busy")
        # Busy before the first await: a second request meanwhile is refused
        self._album_busy.add(tonie_id)
        try:
            await self.async_refuse_tune(tonie_id)
            return await self._async_lay_album(tonie, album, progress or (lambda _p: None))
        finally:
            self._album_busy.discard(tonie_id)
            self.async_update_listeners()

    async def async_forget_album(self, tonie_id: str) -> None:
        """Forget the album a figure was given; its chapters stay as they are."""
        if self.albums.placement(tonie_id) is not None:
            _LOGGER.info("%s no longer counts as a creative album", self._figure_name(tonie_id))
        await self.albums.async_place(tonie_id, None)
        self.async_update_listeners()

    async def _async_lay_album(
        self, tonie: Tonie, album: Album | None, progress: Callable[[dict[str, Any]], None]
    ) -> Tonie:
        library = self.hass.data.get(collection.DATA_COLLECTION)
        if album is not None:
            if not album.items:
                raise ChapterError("empty_album")
            if library is None or any(library.item(i) is None for i in album.items):
                raise ChapterError("missing_items")
        name = self._figure_name(tonie.id)
        if album is None:
            _LOGGER.info("Taking the creative album off %s", name)
        else:
            _LOGGER.info("Laying creative album %r on %s", album.name, name)
        placement = self.albums.placement(tonie.id)
        came_from = {c.chapter_id: c.item_id for c in placement.chapters} if placement else {}
        # The chapters an earlier laying put there and the album still has: they stay
        kept: dict[str, Chapter] = {}
        for chapter in tonie.chapters:
            item_id = came_from.get(chapter.id)
            if album is not None and item_id in album.items and item_id not in kept:
                kept[item_id] = chapter
        figure = tonie
        if len(kept) != len(tonie.chapters):
            progress({"stage": "clear"})
            answer = await self._async_write_chapters(tonie, list(kept.values()))
            figure = await self._async_take_creative(tonie, answer)
        placed = {i: Placed(c.id, i, c.title) for i, c in kept.items()}
        if album is None:
            await self.albums.async_place(tonie.id, None)
            return figure
        await self.albums.async_place(tonie.id, Placement(album.id, tuple(placed.values())))
        assert library is not None
        missing = [i for i in album.items if i not in placed]
        for done, item_id in enumerate(missing):
            data, item = await library.async_read(item_id)
            title = item.title[:CHAPTER_TITLE_MAX]
            progress({"stage": "upload", "name": item.title, "done": done, "total": len(missing)})
            before = {c.id for c in figure.chapters}
            figure = await self.async_add_chapter(
                tonie.id,
                title,
                data,
                item.original,
                collection.content_type(item.file),
                for_album=True,
            )
            new = [c for c in figure.chapters if c.id not in before]
            if len(new) != 1:
                _LOGGER.warning(
                    "Laying creative album %r on %s: the cloud showed %s new chapters for %r",
                    album.name,
                    name,
                    len(new),
                    title,
                )
                raise ChapterError("chapter_missing")
            placed[item_id] = Placed(new[0].id, item_id, title)
            # What was uploaded so far is kept, in the figure's order (new chapters come
            # last): a failure later leaves the figure holding the album, outdated
            if self.albums.get(album.id) is None:
                raise ChapterError("unknown_album")
            await self.albums.async_place(tonie.id, self._placement_of(album, figure, placed))
        if self.albums.get(album.id) is None:
            raise ChapterError("unknown_album")
        # Order and titles follow the album, in one request where they differ; a file the
        # library lost meanwhile keeps the title it was uploaded with
        wanted = self._album_wanted(album, self._placement_of(album, figure, placed))
        by_id = {c.id: c for c in figure.chapters}
        if any(placed[i].chapter_id not in by_id for i, _title in wanted):
            _LOGGER.warning(
                "Laying creative album %r on %s: chapters went missing", album.name, name
            )
            raise ChapterError("chapter_missing")
        chapters = [replace(by_id[placed[i].chapter_id], title=title) for i, title in wanted]
        if [(c.id, c.title) for c in chapters] != [(c.id, c.title) for c in figure.chapters]:
            progress({"stage": "arrange"})
            answer = await self._async_write_chapters(tonie, chapters)
            figure = await self._async_take_creative(tonie, answer)
        await self.albums.async_place(
            tonie.id,
            Placement(
                album.id, tuple(Placed(placed[i].chapter_id, i, title) for i, title in wanted)
            ),
        )
        _LOGGER.info(
            "Creative album %r lies on %s: %s chapters, %s uploaded",
            album.name,
            name,
            len(wanted),
            len(missing),
        )
        return figure

    @staticmethod
    def _placement_of(album: Album, figure: Tonie, placed: dict[str, Placed]) -> Placement:
        """What the album put on the figure so far, in the figure's order."""
        by_chapter = {p.chapter_id: p for p in placed.values()}
        return Placement(
            album.id, tuple(by_chapter[c.id] for c in figure.chapters if c.id in by_chapter)
        )

    async def async_redeem_token(self, tonie_id: str, token: str) -> Tonie:
        """Put the content of a token on a creative figure and read the figure anew."""
        tonie = self._creative(tonie_id)
        self._refuse_album(tonie_id)
        await self.client.async_redeem_token(tonie, token)
        return await self._async_take_creative(tonie, None)

    async def async_set_tune(self, tonie_id: str, tune_id: str | None) -> None:
        """Lay a bought Tune on a figure, or take the one there off (None).

        A creative figure keeps its chapters while a Tune lies on it; taken
        off, they play again. Afterwards the Tunes and the figures are read
        anew, because the cloud changes what the figure plays.
        """
        tonie = self.data.tonies.get(tonie_id)
        if tonie is None:
            raise ChapterError("unknown_figure")
        if tune_id is None:
            if self.tune_on(tonie_id) is None:
                raise ChapterError("no_tune")
            _LOGGER.info("Taking the Tune off %s", self._figure_name(tonie_id))
            await self.client.async_remove_tune(tonie)
        else:
            tune = self.tune(tune_id)
            if tune is None:
                raise ChapterError("unknown_tune")
            if tonie_id not in self.tune_fits(tune) and tonie_id not in tune.assigned:
                raise ChapterError("unsuitable_tune")
            _LOGGER.info("Laying Tune %r on %s", tune.title, self._figure_name(tonie_id))
            await self.client.async_assign_tune(tonie, tune_id)
        await self._async_confirm_tune(tonie_id, tune_id)
        if tonie.kind is TonieKind.CREATIVE:
            await self._async_take_creative(tonie, None)
        self.async_update_listeners()

    async def _async_confirm_tune(self, tonie_id: str, tune_id: str | None) -> None:
        """Read the Tunes until the cloud shows the change, or refuse after a while.

        The cloud answers a change at once but may carry it out later; a Tune
        it does not take off in time is reported instead of being shown as
        gone.
        """
        for attempt in range(TUNE_CONFIRM_TRIES):
            if attempt:
                await asyncio.sleep(TUNE_CONFIRM_PAUSE)
            if not await self.async_read_tunes():
                continue
            on = self.tune_on(tonie_id)
            if (on.id if on else None) == tune_id:
                _LOGGER.debug("The cloud shows the Tune change after %s reads", attempt + 1)
                return
        _LOGGER.warning(
            "The cloud answered the Tune change of %s but does not show it",
            self._figure_name(tonie_id),
        )
        raise ChapterError("tune_not_changed")

    async def _async_read_cloud_info(self, state: CloudState) -> None:
        """Read the box pictures, the backend's version and the members, at most once an hour."""
        now = dt_util.utcnow()
        if self._cloud_info_at is not None and now - self._cloud_info_at < CLOUD_INFO_INTERVAL:
            return
        self._cloud_info_at = now
        try:
            self.backend_version = await self.client.async_backend_version()
        except CloudError as err:
            _LOGGER.debug("Version of the cloud not read: %s", err)
        if self.backend_version is not None and not self.backend_tested:
            _LOGGER.debug(
                "The cloud runs %s; tested with %s", self.backend_version, TESTED_BACKEND_RELEASE
            )
            last = self.preferences.cloud_check
            if last is None or last.get("release") != self.backend_release:
                # A release this version was not tested with: look once whether the
                # interface still answers as expected
                self.config_entry.async_create_background_task(
                    self.hass, self._async_check_cloud_quietly(), f"{DOMAIN} cloud check"
                )
        try:
            self.box_pictures = await self.client.async_box_pictures()
        except CloudError as err:
            _LOGGER.debug("Pictures of the boxes not read: %s", err)
        await self._async_read_members(state)

    async def _async_read_members(self, state: CloudState) -> None:
        """Read who belongs to each household; one that cannot be read keeps its last members."""
        members: dict[str, list[Member]] = {}
        for household_id in state.households:
            try:
                members[household_id] = await self.client.async_members(household_id)
            except CloudError as err:
                _LOGGER.debug("Members of a household not read: %s", err)
                if household_id in self.members:
                    members[household_id] = self.members[household_id]
        self.members = members

    async def async_check_cloud(self) -> dict[str, Any]:
        """Compare what the cloud answers with what the integration relies on.

        Reads only. The report names requests by their shape, field names,
        kinds and HTTP statuses, never a value of the account, so it can go
        into a public issue as it is. It is kept for the page.
        """
        async with self._cloud_check_lock:
            figures = [
                (b.box.id, b.tonie_id, (b.playback.content_version if b.playback else None) or 0)
                for b in (self.data.boxes.values() if self.data is not None else ())
                if b.box.live and b.tonie_id is not None
            ]
            seen: dict[str, frozenset[str]] = getattr(self.push, "seen_keys", {})
            results = await contract.async_check(self.client, figures, seen)
            try:
                self.backend_version = await self.client.async_backend_version()
            except CloudError as err:
                _LOGGER.debug("Version of the cloud not read: %s", err)
            report: dict[str, Any] = {
                "release": self.backend_release,
                "tested": TESTED_BACKEND_RELEASE,
                "at": dt_util.utcnow().isoformat(),
                "ok": contract.passed(results),
                "results": [result.as_dict() for result in results],
            }
            self.preferences.set_cloud_check(report)
            differing = [r.name for r in results if r.status in ("changed", "failed")]
            if differing:
                _LOGGER.warning(
                    "The cloud (%s) answers differently than expected: %s",
                    self.backend_release,
                    ", ".join(differing),
                )
            else:
                _LOGGER.info("The cloud (%s) answers as expected", self.backend_release)
            self.async_update_listeners()
            return report

    async def _async_check_cloud_quietly(self) -> None:
        """Run the check of the interface by itself; whatever goes wrong is only logged."""
        try:
            await self.async_check_cloud()
        except CloudError as err:
            _LOGGER.debug("The cloud's interface was not checked: %s", err)

    @property
    def backend_release(self) -> str | None:
        """Return the release part of the cloud's version, without its commit."""
        return self.backend_version.split("/", 1)[0] if self.backend_version else None

    @property
    def backend_tested(self) -> bool:
        """Return whether the cloud runs the release this version was tested with."""
        return self.backend_release == TESTED_BACKEND_RELEASE

    def box_picture(self, box: Box) -> str | None:
        """Return the picture of a box: by its colour, else the one the cloud names for it."""
        by_color = self.box_pictures.get(box.color_id) if box.color_id else None
        return by_color or box.image_url

    def _follow_box_names(self, state: CloudState) -> None:
        """Give a box's device the name the box has in the cloud.

        A name given in Home Assistant (name_by_user) stays; it wins anyway.
        """
        registry = dr.async_get(self.hass)
        entry = self.config_entry
        for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
            box_id = box_of(entry, device.identifiers)
            box_state = state.boxes.get(box_id) if box_id else None
            if box_state is not None and device.name != box_state.box.name:
                registry.async_update_device(device.id, name=box_state.box.name)

    async def _async_auto_lock(self, state: CloudState) -> None:
        """Lock the bought figures and discs that are new in the account, if so preferred."""
        for tonie in self.preferences.to_lock(list(state.tonies.values())):
            try:
                await self.client.async_lock(tonie, True)
            except CloudError as err:
                _LOGGER.debug("A new figure was not locked, trying again later: %s", err)
                continue
            self.preferences.locked(tonie.id)
            state.tonies[tonie.id] = replace(tonie, locked=True)
            _LOGGER.debug("A new figure was locked to the household")

    async def async_rename_household(self, household_id: str, name: str) -> None:
        """Rename a household; the entry and the account's device follow when named after it.

        The entry is titled after its household at setup; as long as the
        title is still that name, it takes the new one, and the device of
        the account's notifications with it. A title given by hand stays.
        """
        household = self.data.households.get(household_id)
        if household is None:
            raise BoxError("unknown_household")
        await self.client.async_rename_household(household_id, name)
        self.data.households[household_id] = replace(household, name=name)
        entry = self.config_entry
        if entry.title == household.name:
            self.hass.config_entries.async_update_entry(entry, title=name)
            registry = dr.async_get(self.hass)
            for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
                if account_identifier(entry) in device.identifiers:
                    registry.async_update_device(device.id, name=name)
        self.async_update_listeners()

    async def async_set_lock(self, tonie_id: str, locked: bool) -> Tonie:
        """Lock a bought figure or disc to the household, or unlock it."""
        tonie = self.data.tonies.get(tonie_id)
        if tonie is None:
            raise ChapterError("unknown_figure")
        if tonie.kind not in LOCKABLE:
            raise ChapterError("not_lockable")
        await self.client.async_lock(tonie, locked)
        # Whatever happens to it from now on, it is no new figure any more
        self.preferences.locked(tonie_id)
        tonie = self.data.tonies[tonie_id] = replace(tonie, locked=locked)
        self.async_update_listeners()
        return tonie

    async def _async_read_notices(self) -> None:
        """Pass on the cloud's notifications not passed on yet; a failed read waits for the next poll."""
        try:
            notices = await self.client.async_notices()
        except CloudError as err:
            _LOGGER.debug("Notifications of the cloud not read: %s", err)
            return
        for notice in self.notices.new(notices):
            if self._notice_listener is not None:
                self._notice_listener(notice)
            else:
                self._notices_waiting.append(notice)
            if self.preferences.mark_read:
                try:
                    await self.client.async_mark_notice_read(notice)
                except CloudError as err:
                    _LOGGER.debug("A notification was not marked as read: %s", err)

    @callback
    def async_set_notice_listener(self, listener: NoticeListener) -> Callable[[], None]:
        """Hand the cloud's new notifications to the listener, those waiting first.

        The waiting ones follow a moment later: an entity's state written
        while it is being added would be lost.
        """
        self._notice_listener = listener

        @callback
        def _flush() -> None:
            waiting, self._notices_waiting = self._notices_waiting, []
            for notice in waiting:
                if self._notice_listener is not None:
                    self._notice_listener(notice)
                else:
                    self._notices_waiting.append(notice)

        self.hass.loop.call_soon(_flush)

        @callback
        def remove() -> None:
            self._notice_listener = None

        return remove

    async def _async_read_schedules(self, box_state: BoxState) -> None:
        """Read the bedtime schedules of a box; a failed read keeps the last ones."""
        try:
            box_state.schedules = tuple(await self.client.async_bedtime_schedules(box_state.box))
        except CloudError as err:
            _LOGGER.debug("Bedtime schedules of a box not read: %s", err)

    def _remove_stale_devices(self, state: CloudState) -> None:
        """Remove the devices of boxes that left the account, and of each Toniebox 1.

        A box counts as gone only after an hour of polls without it, so an
        answer of the cloud that lacks it once does not cost its entities
        and what the user made of them. A Toniebox 1 has no entities, so a
        device of it stands for nothing and goes the same way.
        """
        registry = dr.async_get(self.hass)
        seen: set[str] = set()
        for device in dr.async_entries_for_config_entry(registry, self.config_entry.entry_id):
            # The account's own device stands for no box
            key = box_of(self.config_entry, device.identifiers)
            if key is None or (key in state.boxes and state.boxes[key].box.live):
                continue
            seen.add(key)
            self._missing_polls[key] = self._missing_polls.get(key, 0) + 1
            if self._missing_polls[key] >= STALE_AFTER_POLLS:
                _LOGGER.debug("A box left the account; its device is removed")
                registry.async_remove_device(device.id)
        self._missing_polls = {k: v for k, v in self._missing_polls.items() if k in seen}

    # ------------------------------------------------------------ presence of a Toniebox 1

    def presence_entity(self, box: Box) -> str | None:
        """Return the entity that tells whether a Toniebox 1 is in the network, if one is set."""
        return None if box.live else self.preferences.presence.get(box.id)

    def _presence_online(self, entity_id: str) -> bool | None:
        """Read the entity: at home or on is online, away or off is offline, the rest unknown."""
        state = self.hass.states.get(entity_id)
        if state is None:
            return None
        if state.state in (STATE_HOME, STATE_ON):
            return True
        if state.state in (STATE_NOT_HOME, STATE_OFF):
            return False
        return None

    def _watch_presence(self, state: CloudState) -> None:
        """Follow the presence entities of the boxes in the account; count their active time."""
        wanted = {
            box_state.box.id: entity_id
            for box_state in state.boxes.values()
            if (entity_id := self.presence_entity(box_state.box)) is not None
        }
        if wanted == self._presence_watched:
            return
        before = self._presence_watched
        self._unwatch_presence()
        self._presence_watched = wanted
        if wanted:
            self._presence_unsub = async_track_state_change_event(
                self.hass, sorted(set(wanted.values())), self._presence_changed
            )
        for box_id in before.keys() | wanted.keys():
            self._count_awake(box_id, state.boxes[box_id].online if box_id in wanted else None)

    def _settle_presence(self, state: CloudState) -> None:
        """Read the presence entities once more, at the very end of a poll.

        The boxes of a poll are put together before the cloud has answered
        everything; an entity that changes in between tells the listener, which
        knows only the boxes of the poll before, or none during the first poll.
        Nothing waits between this and the poll's boxes becoming the current
        ones, so no change is lost.
        """
        for box_id, entity_id in self._presence_watched.items():
            box_state = state.boxes.get(box_id)
            online = self._presence_online(entity_id)
            if box_state is None or box_state.online is online:
                continue
            box_state.online = online
            self._count_awake(box_id, online)
        self._polled = True

    def _unwatch_presence(self) -> None:
        if self._presence_unsub is not None:
            self._presence_unsub()
            self._presence_unsub = None
        self._presence_watched = {}

    def _count_awake(self, box_id: str, online: bool | None) -> None:
        if self.analytics is not None and self.counts_box(box_id):
            self.analytics.awake(box_id, online is True, self.preferences.presence_lag(box_id) * 60)
            self.analytics.save_soon()

    @callback
    def _presence_changed(self, event: Event[EventStateChangedData]) -> None:
        """Take a change of a presence entity as the box coming or going."""
        # During the first poll there are no boxes yet; the end of the poll reads the entity
        if not self._polled:
            return
        entity_id = event.data["entity_id"]
        online = self._presence_online(entity_id)
        changed = False
        for box_id, watched in self._presence_watched.items():
            box_state = self.data.boxes.get(box_id)
            if watched != entity_id or box_state is None or box_state.online is online:
                continue
            box_state.online = online
            self._count_awake(box_id, online)
            changed = True
        if changed:
            self.async_update_listeners()

    async def async_set_presence(self, box_id: str, entity_id: str | None) -> BoxState:
        """Set or clear the presence entity of a Toniebox 1."""
        box_state = self.data.boxes.get(box_id)
        if box_state is None:
            raise BoxError("unknown_box")
        if box_state.box.live:
            raise BoxError("not_supported")
        await self.preferences.async_set_presence(box_id, entity_id)
        box_state.online = (
            self._presence_online(entity_id)
            if entity_id is not None
            else _online_from_rest(box_state.box)
        )
        self._watch_presence(self.data)
        self.async_update_listeners()
        return box_state

    async def async_set_presence_lag(self, box_id: str, minutes: int) -> BoxState:
        """Set the minutes taken off each stretch of active time of a Toniebox 1."""
        box_state = self.data.boxes.get(box_id)
        if box_state is None:
            raise BoxError("unknown_box")
        if box_state.box.live:
            raise BoxError("not_supported")
        await self.preferences.async_set_presence_lag(box_id, minutes)
        if box_id in self._presence_watched:
            self._count_awake(box_id, box_state.online)
        return box_state

    # ------------------------------------------------------------ push

    def capture_push(self, mac: str, topic: str, payload: bytes, own: bool | None = None) -> None:
        """Write one message of the live channel raw to the log, under the box's name.

        A command says who sent it: this integration, or the app (or another client).
        """
        box_state = self.data.box_by_mac(mac) if self.data is not None else None
        name = box_state.box.name if box_state is not None else mac
        text = payload.decode("utf-8", errors="replace").strip()
        _LIVE.debug("%s %s %s%s", name, topic, text or "(empty)", _SENDER[own])

    @callback
    def handle_push(self, event: PushEvent) -> None:
        """Take one message of the push channel.

        The listeners are told directly: async_set_updated_data would push the
        next poll back by the whole interval, and with a box that reports
        every minute the cloud would never be polled again.
        """
        box_state = self.data.box_by_mac(event.mac)
        if box_state is None:
            _LOGGER.debug("Push message for an unknown box on %s", event.topic)
            return
        tonie_before = box_state.tonie_id
        box_state.last_push = dt_util.utcnow()
        if event.topic == TOPIC_BATTERY and isinstance(event.data, Battery):
            box_state.battery = event.data
        elif event.topic == TOPIC_ONLINE:
            was_online = box_state.online
            box_state.online = event.data if isinstance(event.data, bool) else None
            if box_state.online is False:
                self._stop_playing(box_state)
                self._release_held(box_state)
                box_state.ringing = None
                self._ring.pop(box_state.box.id, None)
                self._note_asleep_later(box_state.box.id)
            if box_state.online is True and was_online is not True:
                box_state.online_since = box_state.last_push
                self._alarm_tries.pop(box_state.box.id, None)
                self._check_alarm_later(box_state.box.id, bedtime.SETTLE)
        elif event.topic == TOPIC_PLAYBACK and isinstance(event.data, Playback):
            box_state.playback = event.data
            if event.data.tonie_id is not None:
                box_state.online = True
            # Of the accounts that see a box, the one that speaks for it steers it
            action = (
                self.favourites.observe(
                    box_state.box.id,
                    event.data,
                    lambda figure: self.favourite_plan(box_state, figure),
                    self.played_id,
                )
                if self.counts_box(box_state.box.id)
                else None
            )
            again = self._observe_repeat(box_state, event.data, action)
            if again is not None:
                self.config_entry.async_create_background_task(
                    self.hass, self._async_play_from(box_state, again), f"{DOMAIN} repeat"
                )
            elif action is not None:
                self.config_entry.async_create_background_task(
                    self.hass, self._async_steer(box_state, action), f"{DOMAIN} favourites"
                )
        elif event.topic == TOPIC_VOLUME and isinstance(event.data, Volume):
            box_state.volume = event.data
            self._level_after_ring(box_state)
        elif event.topic == TOPIC_HEADPHONES and isinstance(event.data, Headphones):
            box_state.headphones = event.data
        elif event.topic == TOPIC_SLEEP_TIMER and isinstance(event.data, SleepTimer):
            box_state.sleep_timer = event.data
            self._check_alarm(box_state, self.data)
        elif event.topic == TOPIC_FRESH_TONIES and isinstance(event.data, FreshTonie):
            if event.data.tonie_id is not None:
                self._fresh[event.data.tonie_id] = box_state.last_push
        elif event.topic == TOPIC_ALARM and isinstance(event.data, AlarmRing):
            self._note_ring(box_state, event.data.tone)
            box_state.ringing = event.data.tone
            if event.data.tone is None and box_state.box.id in self._held:
                self._look_for_held_later(box_state.box.id)
        elif (
            event.topic == TOPIC_SETTINGS_APPLIED
            and box_state.box.settings.settings_applied is False
        ):
            # The page's note that the box has not taken the settings yet goes at once,
            # not with the next poll
            box_state.box = replace(
                box_state.box, settings=replace(box_state.box.settings, settings_applied=True)
            )
        if self.analytics is not None:
            playback = box_state.playback
            # What plays is counted: a figure that carries a Tune plays the Tune (see content)
            self.analytics.observe(
                box_state.box.id,
                self.played_id(box_state.tonie_id) if box_state.tonie_id else None,
                box_state.playing and self.counts_box(box_state.box.id),
                playback.chapter if playback else None,
            )
            self.analytics.save_soon()
        if box_state.box.live and event.topic in (TOPIC_BATTERY, TOPIC_ONLINE):
            battery = box_state.battery
            self.battery_stats.observe(
                box_state.box.id,
                battery.percent if battery else None,
                battery.charging if battery else None,
                box_state.online is not False,
            )
            self.battery_stats.save_soon()
        if box_state.tonie_id != tonie_before:
            for listener in self._placement_listeners.get(box_state.box.id, []):
                listener(tonie_before, box_state.tonie_id)
            if box_state.box.live:
                self._figure_volume_changed(box_state)
                self._shuffle_replaced(box_state)
            placed = box_state.tonie_id
            if placed is not None:
                # Placed anew: the box may know now what it did not before
                self._lengths_asked.pop(placed, None)
                self._reread.pop(placed, None)
                if self.analytics is not None and self.counts_box(box_state.box.id):
                    self.analytics.placed(box_state.box.id, self.played_id(placed))
                    self.analytics.save_soon()
            if placed is not None and self._needs_lengths(self.data.tonies.get(placed)):
                self.config_entry.async_create_background_task(
                    self.hass,
                    self._async_details_for_placement(box_state.box.id, placed),
                    f"{DOMAIN} chapters",
                )
        if event.topic == TOPIC_PLAYBACK:
            self._check_kept_chapters(box_state)
            self._hear_creative(box_state)
        # Only these change whether and what the box plays
        if event.topic in (TOPIC_PLAYBACK, TOPIC_ONLINE):
            self._enforce_limits(box_state)
        if event.topic in (TOPIC_BATTERY, TOPIC_ONLINE, TOPIC_PLAYBACK):
            self._check_keep_awake(box_state)
        self.async_update_listeners()

    def _note_ring(self, box_state: BoxState, tone: str | None) -> None:
        """Remember the level before an alarm rings; once it stopped, judge the first level after it."""
        box_id = box_state.box.id
        level = box_state.volume.level if box_state.volume else None
        if tone is not None and box_state.ringing is None:
            self._ring.pop(box_id, None)
            if level is not None:
                self._ring[box_id] = _Ring(level)
        elif tone is None and box_state.ringing is not None and (ring := self._ring.get(box_id)):
            if ring.heard:
                # The box reported its level as the alarm stopped, a few ms before saying
                # so (seen 28.11.2026): that report is the first after the alarm
                del self._ring[box_id]
                self._set_back_if_louder(box_state, ring.before)
            else:
                ring.until = dt_util.utcnow() + AFTER_RING

    def _level_after_ring(self, box_state: BoxState) -> None:
        """Judge the first level the box reports after the alarm, or note one while it rings.

        Only the first level counts: what is turned at the box after that is the
        child's or the parents' choice.
        """
        box_id = box_state.box.id
        ring = self._ring.get(box_id)
        if ring is None or box_state.volume is None or box_state.volume.level is None:
            return
        if ring.until is None:
            ring.heard = True
            return
        del self._ring[box_id]
        if dt_util.utcnow() <= ring.until:
            self._set_back_if_louder(box_state, ring.before)

    def _set_back_if_louder(self, box_state: BoxState, before: int) -> None:
        """Set the level from before the alarm back if the box reports a louder one."""
        level = box_state.volume.level if box_state.volume else None
        # Of the accounts that see a box, the one that speaks for it steers it
        if level is None or level <= before or not self.counts_box(box_state.box.id):
            return
        _LOGGER.info(
            "%s stayed at level %s after the alarm; setting level %s from before back",
            box_state.box.name,
            level,
            before,
        )
        self._set_level_soon(box_state, before, "volume after alarm")

    def _figure_volume_changed(self, box_state: BoxState) -> None:
        """Follow a change of figure, except the figure the box drops as its alarm rings."""
        box_id = box_state.box.id
        if (
            box_state.tonie_id is None
            and self.volumes.raised(box_id) is not None
            and self._alarm_rings(box_state)
        ):
            # The figure most likely still stands: its level and the one to restore stay.
            # Before the alarm rings, look again in any case: it may never ring
            self._held.setdefault(box_id, None)
            if box_state.ringing is None:
                self._look_for_held_later(box_id, RING_WINDOW + BACK_AFTER_RING)
            return
        self._unhold(box_id)
        self._follow_figure_volume(box_state)

    def _alarm_rings(self, box_state: BoxState) -> bool:
        """Return whether the alarm of a box rings, or is about to by its time."""
        if box_state.ringing is not None:
            return True
        timer = box_state.sleep_timer
        if timer is None or timer.alarm is None or timer.until is None:
            return False
        return timer.state in ("on", "completed") and (
            abs(dt_util.utcnow() - timer.until) <= timedelta(seconds=RING_WINDOW)
        )

    def _look_for_held_later(self, box_id: str, delay: float = BACK_AFTER_RING) -> None:
        """After the alarm stopped: a figure not back by then was taken off while it rang."""

        @callback
        def _look(_now: datetime) -> None:
            # Only while held: letting go cancels the look
            self._held[box_id] = None
            box_state = self.data.boxes.get(box_id) if self.data is not None else None
            # Ringing again: the next stop of the alarm looks again
            if box_state is not None and box_state.ringing is None:
                self._release_held(box_state)

        self._unhold(box_id)
        self._held[box_id] = async_call_later(self.hass, delay, _look)

    def _release_held(self, box_state: BoxState) -> None:
        """A figure held through the alarm that is not back counts as taken off now."""
        if self._unhold(box_state.box.id) and box_state.tonie_id is None:
            self._follow_figure_volume(box_state)

    def _unhold(self, box_id: str) -> bool:
        """Forget a figure held through the alarm; return whether one was held."""
        if box_id not in self._held:
            return False
        if (cancel := self._held.pop(box_id)) is not None:
            cancel()
        return True

    @callback
    def _cancel_held_timers(self) -> None:
        for cancel in self._held.values():
            if cancel is not None:
                cancel()
        self._held.clear()

    def _follow_figure_volume(self, box_state: BoxState) -> None:
        """Set the level of the figure just placed, or restore the box's after one left."""
        current = box_state.volume.level if box_state.volume else None
        # The level of what plays: the Tune while one lies on the figure
        played = self.played_id(box_state.tonie_id) if box_state.tonie_id else None
        level = self.volumes.placed(box_state.box.id, played, current)
        self.volumes.save_soon()
        if level is not None and level != current:
            self._set_level_soon(box_state, level, "volume")

    def _set_level_soon(self, box_state: BoxState, level: int, what: str) -> None:
        """Send a box a volume level in the background; a failure is only noted."""
        mac = box_state.box.mac
        if mac is None:
            return

        async def _send() -> None:
            try:
                await self.push.async_set_volume(mac, level)
            except CloudError as err:
                _LOGGER.debug("Level %s (%s) not set: %s", level, what, err)

        self.config_entry.async_create_background_task(self.hass, _send(), f"{DOMAIN} {what}")

    def _shuffle_replaced(self, box_state: BoxState) -> None:
        """Shuffle the creative figure another figure just replaced, if it asks for it."""
        target = self.shuffles.placed(box_state.box.id, box_state.tonie_id)
        tonie = self.data.tonies.get(target) if target else None
        if (
            tonie is None
            or tonie.kind is not TonieKind.CREATIVE
            or len(tonie.chapters) < MIN_CHAPTERS
            or tonie.id in self._shuffling
            or self.tune_on(tonie.id) is not None
            or self.album_on(tonie.id) is not None
            or any(b.tonie_id == tonie.id for b in self.data.boxes.values())
        ):
            return
        self._shuffling.add(tonie.id)

        async def _shuffle() -> None:
            try:
                order = new_order([c.id for c in tonie.chapters])
                await self.async_arrange_chapters(tonie.id, order)
                _LOGGER.debug("A replaced creative figure was shuffled")
            except (CloudError, ChapterError) as err:
                _LOGGER.debug("A replaced creative figure was not shuffled: %s", err)
            finally:
                self._shuffling.discard(tonie.id)

        self.config_entry.async_create_background_task(self.hass, _shuffle(), f"{DOMAIN} shuffle")

    async def async_set_figure_volume(self, tonie_id: str, level: int | None) -> None:
        """Keep the level of a figure or a Tune; a box it plays on gets it at once."""
        if self.content(tonie_id) is None:
            raise ChapterError("unknown_figure")
        await self.volumes.async_set(tonie_id, level)
        for box_state in self.data.boxes.values():
            if (
                box_state.box.live
                and box_state.tonie_id
                and self.played_id(box_state.tonie_id) == tonie_id
            ):
                # As if placed anew: the level before the figure stays the one to restore
                self._follow_figure_volume(box_state)

    # ------------------------------------------------------------ limits

    def _figure_limits(self, tonie_id: str) -> Limits:
        """Return the store with a figure's block and limit: its owner's, as the page sets them.

        A figure of one account may play on a box another account counts; the
        block and the limit set on the figure's page apply there too.
        """
        owner = tonie_owner(self.hass, tonie_id)
        runtime = getattr(owner, "runtime_data", None) if owner is not None else None
        return runtime.limits if isinstance(runtime, RuntimeData) else self.limits

    def tonie_listened(self, tonie_id: str) -> int | None:
        """Return the seconds a figure with a limit played in its span; None without either."""
        limit = self._figure_limits(tonie_id).tonie(tonie_id)
        if limit is None or self.analytics is None:
            return None
        return self.analytics.listened(limit.days, tonie_id=tonie_id)

    def box_listened(self, box_id: str) -> int | None:
        """Return the seconds a box with a limit played in its span; None without either."""
        limit = self.limits.box(box_id)
        if limit is None or self.analytics is None:
            return None
        return self.analytics.listened(limit.days, box_id=box_id)

    def _limit_usage(self, box_id: str | None, tonie_id: str) -> list[_Usage]:
        """Return each limit that counts for the figure (and the box): reason, limit, seconds used.

        The figure's first, then the box's; each span is counted once. While a
        Tune lies on the figure, the Tune's block and limit count (see played_id).
        """
        if self.analytics is None:
            return []
        tonie_id = self.played_id(tonie_id)
        usage: list[_Usage] = []
        limit = self._figure_limits(tonie_id).tonie(tonie_id)
        if limit is not None:
            used = self.analytics.listened(limit.days, tonie_id=tonie_id)
            usage.append(_Usage("figure", limit, used, {"tonie_id": tonie_id}))
        limit = self.limits.box(box_id) if box_id is not None else None
        if limit is not None and box_id is not None:
            used = self.analytics.listened(limit.days, box_id=box_id)
            usage.append(_Usage("box", limit, used, {"box_id": box_id}))
        return usage

    def limit_status(self, box_id: str | None, tonie_id: str) -> tuple[str | None, datetime | None]:
        """Return why a figure may not play (blocked, figure, box) and from when it may again.

        (None, None) while it may play; a blocked figure has no time to be free.
        A box_id of None leaves the box's limit out. While a Tune lies on the
        figure, the Tune's block and limit count (see played_id).
        """
        tonie_id = self.played_id(tonie_id)
        if self._figure_limits(tonie_id).blocked(tonie_id):
            return "blocked", None
        used_up = [u for u in self._limit_usage(box_id, tonie_id) if u.used >= u.limit.seconds]
        if not used_up or self.analytics is None:
            return None, None
        free = max(self.analytics.free_at(u.limit.days, u.limit.seconds, **u.key) for u in used_up)
        return used_up[0].reason, free

    def limit_reason(self, box_id: str | None, tonie_id: str) -> str | None:
        """Return why a figure may not play on a box now (blocked, figure, box); None: it may.

        While a Tune lies on the figure, the Tune's block and limit count.
        """
        tonie_id = self.played_id(tonie_id)
        if self._figure_limits(tonie_id).blocked(tonie_id):
            return "blocked"
        return next(
            (u.reason for u in self._limit_usage(box_id, tonie_id) if u.used >= u.limit.seconds),
            None,
        )

    @staticmethod
    def refuse_if_asleep(box_state: BoxState) -> None:
        """Refuse a command to a box that is asleep: it hears nothing and wakes only
        when it is used at the box (seen: asleep 5 minutes after its last use, all night)."""
        if box_state.online is False:
            raise BoxError("box_asleep")

    def refuse_if_limited(self, box_state: BoxState) -> None:
        """Refuse to start the figure on a box that may not play it: blocked or its time used up.

        The first guard: whatever the integration would send to start playing
        is not sent. The box's own ears and the app start it all the same;
        then the pause follows (see _enforce_limits).
        """
        box_id = box_state.box.id
        tonie_id = box_state.tonie_id
        if tonie_id is None or not self.counts_box(box_id):
            return
        reason = self.limit_reason(box_id, tonie_id)
        if reason is not None:
            raise BoxError(f"limited_{reason}")

    def figure_free(self, tonie_id: str, on_boxes: set[str]) -> bool:
        """Return whether a figure may play now and is on no box (on_boxes: the figures on one)."""
        return tonie_id not in on_boxes and self.limit_reason(None, tonie_id) is None

    def _check_limits_in(self, box_id: str, delay: float) -> None:
        """Look at a box's limits again after a while; a later request replaces it."""

        @callback
        def _check(_now: datetime) -> None:
            self._limit_timers.pop(box_id, None)
            if self.data is not None and (box_state := self.data.boxes.get(box_id)):
                self._enforce_limits(box_state)
                self.async_update_listeners()

        self._limit_timers[box_id] = async_call_later(self.hass, delay, _check)

    def _enforce_limits(self, box_state: BoxState) -> None:
        """Pause a Toniebox 2 that plays what it may not; else look again when a limit runs out."""
        box = box_state.box
        if (cancel := self._limit_timers.pop(box.id, None)) is not None:
            cancel()
        tonie_id = box_state.tonie_id
        mac = box.mac
        if (
            not box.live
            or mac is None
            or tonie_id is None
            or not box_state.playing
            or not self.counts_box(box.id)
        ):
            return
        reason = "blocked"
        if not self._figure_limits(tonie_id).blocked(tonie_id):
            usage = self._limit_usage(box.id, tonie_id)
            used_up = next((u.reason for u in usage if u.used >= u.limit.seconds), None)
            if used_up is None:
                if usage:
                    # A second late, so the time counted has surely reached the limit
                    left = min(u.limit.seconds - u.used for u in usage)
                    self._check_limits_in(box.id, max(1, left + 1))
                return
            reason = used_up
        now = dt_util.utcnow()
        last = self._limit_paused.get(box.id)
        if last is not None and now - last < LIMIT_RETRY:
            # Started again right after a pause: paused once the pause may be sent again,
            # so a box played on at once is never left playing
            self._check_limits_in(box.id, (last + LIMIT_RETRY - now).total_seconds() + 0.1)
            return
        self._limit_paused[box.id] = now
        _LOGGER.info(
            "%s paused on %s: %s",
            self._figure_name(tonie_id),
            box.name,
            LIMIT_REASONS[reason],
        )

        async def _pause() -> None:
            try:
                await self.push.async_pause(mac)
            except CloudError as err:
                _LOGGER.warning("The box was not paused: %s", err)

        self.config_entry.async_create_background_task(self.hass, _pause(), f"{DOMAIN} limit")

    def _watch_midnight(self) -> None:
        """Look at the limits every midnight while there are any."""
        if self._midnight_unsub is None and self.limits.active:
            self._midnight_unsub = async_track_time_change(
                self.hass, self._limits_at_midnight, hour=0, minute=0, second=1
            )

    @callback
    def _unwatch_midnight(self) -> None:
        if self._midnight_unsub is not None:
            self._midnight_unsub()
            self._midnight_unsub = None

    @callback
    def _limits_at_midnight(self, _now: datetime) -> None:
        """A day drops out of every span at midnight: what was used up may play again."""
        if self.data is not None:
            self._enforce_all_limits()

    def _enforce_all_limits(self) -> None:
        """Apply changed limits at once to every box."""
        for box_state in self.data.boxes.values():
            self._enforce_limits(box_state)
        self.async_update_listeners()

    async def async_set_figure_limits(self, tonie_id: str, changes: dict[str, Any]) -> None:
        """Block a figure or a Tune or let it play, and set its limit (key limit; None: none)."""
        if self.content(tonie_id) is None:
            raise ChapterError("unknown_figure")
        if "blocked" in changes:
            await self.limits.async_set_blocked(tonie_id, changes["blocked"])
        if "limit" in changes:
            await self.limits.async_set_tonie(tonie_id, changes["limit"])
        self._watch_midnight()
        self._enforce_all_limits()

    async def async_set_box_limit(self, box_id: str, limit: Limit | None) -> BoxState:
        """Set or take away the limit of a Toniebox 2."""
        box_state = self.data.boxes.get(box_id)
        if box_state is None:
            raise BoxError("unknown_box")
        if not box_state.box.live:
            raise BoxError("not_supported")
        await self.limits.async_set_box(box_id, limit)
        self._watch_midnight()
        self._enforce_all_limits()
        return box_state

    @callback
    def _cancel_limit_timers(self) -> None:
        for cancel in self._limit_timers.values():
            cancel()
        self._limit_timers.clear()

    # ------------------------------------------------------------ favourites

    def _keeper(self, owner: StoryboxConfigEntry | None) -> FavouriteChapters:
        """Return the favourites of the account that speaks for a box or a figure."""
        if owner is None or owner is self.config_entry:
            return self.favourites
        runtime: RuntimeData | None = getattr(owner, "runtime_data", None)
        return runtime.favourites if runtime is not None else self.favourites

    def figure_lists(self, tonie_id: str) -> list[str] | None:
        """Return the names of the lists a figure (or a Tune) is in, kept by its account.

        None for a figure of no account loaded (one borrowed from another household). Of a
        figure that carries a Tune, the Tune's lists: the Tune is what plays (see played_id).
        """
        own: RuntimeData | None = getattr(self.config_entry, "runtime_data", None)
        if tonie_id.startswith(OWN_KEYS):
            return own.lists.of(tonie_id) if own is not None and self.content(tonie_id) else None
        owner = tonie_owner(self.hass, tonie_id)
        runtime: RuntimeData | None = getattr(owner, "runtime_data", None)
        if runtime is None:
            return None
        if own is not None and (played := self.played_id(tonie_id)) != tonie_id:
            # A Tune or a creative album lies on the figure: its lists count
            return own.lists.of(played)
        return runtime.lists.of(tonie_id)

    def played_id(self, tonie_id: str) -> str:
        """Return what listening is counted under: the figure, or the Tune that lies on it.

        A Tune counts as a bought figure of its own; its listening goes with it
        wherever it lies. A creative figure counts only its own chapters.
        """
        tune = self.tune_on(tonie_id)
        if tune is not None:
            return TUNE_PREFIX + tune.id
        album = self.album_on(tonie_id)
        return album.key if album is not None else tonie_id

    def tune_contents(self) -> list[Tonie]:
        """Return every bought Tune as what it plays like: a bought figure (see content)."""
        return [self.tune_as_tonie(t) for t in self.tunes or ()]

    def own_contents(self) -> list[Tonie]:
        """Return every Tune and creative album as what it plays like (see content)."""
        return [*self.tune_contents(), *self.album_contents()]

    def favourite_figure(self, tonie_id: str) -> bool | None:
        """Return whether a figure (or a Tune or album) is a favourite as a whole; None: unknown."""
        if tonie_id.startswith(OWN_KEYS):
            # Their mark is kept by the account (stars resolves it so, as for their chapters)
            known = self.content(tonie_id) is not None
            return self.stars(tonie_id).figure(tonie_id) if known else None
        if tonie_owner(self.hass, tonie_id) is None:
            return None
        return self.stars(tonie_id).figure(tonie_id)

    def stars(self, tonie_id: str) -> FavouriteChapters:
        """Return who keeps the stars of a figure: one account, also where several have it."""
        return self._keeper(tonie_owner(self.hass, tonie_id))

    def runs(self, box_id: str) -> FavouriteChapters:
        """Return who steers a box: the account that speaks for it."""
        return self._keeper(box_owner(self.hass, box_id))

    def playing_stars(self, tonie: Tonie | None) -> tuple[int, ...] | None:
        """Return the favourites among the chapters a box plays of a figure; None: no figure.

        While a Tune lies on the figure, those of the Tune (see content).
        """
        played = self.content(tonie.id) if tonie is not None else None
        if played is None:
            return None
        return self.stars(played.id).indexes(played)

    def favourite_mode(self, box_state: BoxState | None, tonie_id: str) -> Steering | None:
        """Return the mode the favourites of a figure play by on a box now; None: off.

        The figure's own mode, else the account's. "bedtime" is "only" within
        a bedtime of the box and "first" otherwise, also without a box.
        """
        kept = self.stars(tonie_id).get(tonie_id)
        # The account that keeps the stars of the figure names the mode as well
        owner = tonie_owner(self.hass, tonie_id)
        runtime: RuntimeData | None = (
            None
            if owner is None or owner is self.config_entry
            else getattr(owner, "runtime_data", None)
        )
        preferences = runtime.preferences if runtime is not None else self.preferences
        mode = (kept.mode if kept else None) or preferences.favourites_mode
        if mode == "off":
            return None
        if mode == "bedtime":
            asleep = box_state is not None and bedtime.asleep(
                box_state.schedules, self.now_at(box_state.box)
            )
            return "only" if asleep else "first"
        return mode

    def favourite_plan(self, box_state: BoxState, tonie_id: str) -> Plan | None:
        """Return how a figure is steered on a box now; None while it is not.

        Not without favourites. While a Tune lies on the figure, by the Tune's
        favourites and mode (see content).
        """
        tonie = self.content(tonie_id)
        if tonie is None:
            return None
        chapters = self.stars(tonie.id).indexes(tonie)
        mode = self.favourite_mode(box_state, tonie.id)
        if not chapters or mode is None:
            return None
        if mode != "only" and not tonie.chapters:
            # The other chapters are not known: there is no order to follow
            return None
        return Plan(mode, chapters, len(tonie.chapters))

    async def async_star(self, tonie_id: str, chapter: int, favourite: bool | None = None) -> bool:
        """Mark a chapter of a figure as a favourite or not (None: the other way round).

        While a Tune lies on the figure, a chapter of the Tune (see content).
        """
        tonie = self.content(tonie_id)
        if tonie is None:
            raise ChapterError("unknown_figure")
        if chapter < 0 or (tonie.chapters and chapter >= len(tonie.chapters)):
            raise ChapterError("unknown_chapter")
        if tonie.kind is TonieKind.CREATIVE and not tonie.chapters:
            raise ChapterError("unknown_chapter")
        result = await self.stars(tonie.id).async_star(tonie, chapter, favourite)
        self.async_update_listeners()
        return result

    def suspend_favourites(self, box_id: str, suspended: bool) -> BoxState:
        """Let the figure on a Toniebox 2 play everything until it is taken off, or end that."""
        box_state = self.data.boxes.get(box_id)
        if box_state is None:
            raise BoxError("unknown_box")
        if not box_state.box.live:
            raise BoxError("not_supported")
        if box_state.tonie_id is None:
            raise BoxError("nothing_plays")
        self.runs(box_id).suspend(box_id, box_state.tonie_id, suspended)
        self.async_update_listeners()
        return box_state

    def chapter_step(self, box_state: BoxState, step: int) -> int:
        """Return the chapter a step forwards (1) or back (-1) leads to on a box.

        By the order of the favourites while the figure is steered, else the
        chapter beside the one that plays. The favourites are told, so the
        chapter plays whatever the order says.
        """
        playback = box_state.playback
        if playback is None or playback.tonie_id is None:
            raise BoxError("nothing_plays")
        runs = self.runs(box_state.box.id)
        # After a restart the order is not known until the box reports
        runs.sync(
            box_state.box.id,
            playback.tonie_id,
            self.favourite_plan(box_state, playback.tonie_id),
        )
        chapter = runs.neighbour(box_state.box.id, playback.tonie_id, step)
        if chapter is None:
            chapter = max(0, (playback.chapter or 0) + step)
            tonie = self.content(playback.tonie_id)
            if tonie is not None and tonie.chapters:
                chapter = min(chapter, len(tonie.chapters) - 1)
        self.runs(box_state.box.id).chosen(box_state.box.id, playback.tonie_id, chapter)
        return chapter

    def chapter_chosen(self, box_state: BoxState, chapter: int) -> None:
        """Tell the favourites that Home Assistant sends the box to a chapter."""
        self.runs(box_state.box.id).chosen(box_state.box.id, box_state.tonie_id, chapter)

    def chapter_unchosen(self, box_state: BoxState, chapter: int) -> None:
        """Take the chapter back: the command for it did not reach the box."""
        self.runs(box_state.box.id).unchosen(box_state.box.id, chapter)

    async def async_play_favourite(self, box_id: str) -> int:
        """Send a Toniebox 2 to the next favourite of the figure on it; after the last, the first."""
        box_state = self.data.boxes.get(box_id)
        if box_state is None:
            raise BoxError("unknown_box")
        mac = box_state.box.mac
        if not box_state.box.live or mac is None:
            raise BoxError("not_supported")
        tonie = self.content(box_state.tonie_id)
        if tonie is None:
            raise BoxError("nothing_plays")
        self.refuse_if_limited(box_state)
        chapters = self.stars(tonie.id).indexes(tonie)
        if not chapters:
            raise BoxError("no_favourites")
        playback = box_state.playback
        now = playback.chapter if playback and playback.chapter is not None else -1
        chapter = next((c for c in chapters if c > now), chapters[0])
        self.chapter_chosen(box_state, chapter)
        try:
            await self.push.async_set_position(mac, chapter, 0)
            await self.push.async_play(mac)
        except CloudError:
            self.chapter_unchosen(box_state, chapter)
            raise
        return chapter

    async def _async_steer(self, box_state: BoxState, action: Action) -> None:
        """Send the box to the chapter the order wants, or pause it after the last one."""
        mac = box_state.box.mac
        if mac is None:
            return
        if action[0] == "play":
            try:
                # The favourites start nothing that may not play any more
                self.refuse_if_limited(box_state)
            except BoxError:
                return
        try:
            if action[0] == "pause":
                await self.push.async_pause(mac)
            else:
                await self.push.async_set_position(mac, action[1], 0)
                if action[0] == "play":
                    await self.push.async_play(mac)
        except CloudError as err:
            _LOGGER.debug("The box was not steered by the favourites: %s", err)
            self.favourites.failed(box_state.box.id)

    # ------------------------------------------------------------ repeat

    def repeat_mode(self, box_id: str) -> repeat.Mode | None:
        """Return the repeat set for the figure on a box."""
        kept = self.preferences.repeat.get(box_id)
        if kept is None:
            return None
        return "all" if kept[0] == "all" else "one"

    def set_repeat(self, box_id: str, mode: repeat.Mode | None) -> BoxState:
        """Set or end the repeat of the figure on a Toniebox 2."""
        box_state = self.data.boxes.get(box_id)
        if box_state is None:
            raise BoxError("unknown_box")
        if not box_state.box.live:
            raise BoxError("not_supported")
        if mode is None:
            self.preferences.set_repeat(box_id, None)
        elif box_state.tonie_id is None:
            raise BoxError("nothing_plays")
        else:
            self.preferences.set_repeat(box_id, mode, box_state.tonie_id)
        self.async_update_listeners()
        return box_state

    def _drop_stale_repeats(self, state: CloudState) -> None:
        """End the repeats kept for a box that left, or for a figure another one replaced."""
        for box_id, (_mode, tonie_id) in list(self.preferences.repeat.items()):
            box_state = state.boxes.get(box_id)
            placed = box_state.tonie_id if box_state is not None else None
            if box_state is None or (placed is not None and placed != tonie_id):
                self.preferences.set_repeat(box_id, None)

    def _observe_repeat(
        self, box_state: BoxState, playback: Playback, action: Action | None
    ) -> int | None:
        """Take a playback report; return the chapter to play again from its start, if any.

        With favourites at work, "all" starts again at the first chapter of
        their order once that order has ended, instead of pausing there or
        at the end of the figure.
        """
        box_id = box_state.box.id
        last = self._repeat_last.get(box_id)
        if playback.tonie_id is None:
            # The repeat belongs to the figure: it ends when the figure is taken off
            self.preferences.set_repeat(box_id, None)
            self._repeat_last.pop(box_id, None)
            return None
        self._repeat_last[box_id] = playback
        kept = self.preferences.repeat.get(box_id)
        if kept is not None and kept[1] != playback.tonie_id:
            # Another figure meanwhile, while Home Assistant did not look
            self.preferences.set_repeat(box_id, None)
        mode = self.repeat_mode(box_id)
        if mode is None:
            return None
        again = repeat.decide(mode, playback, last)
        first = self.runs(box_id).first(box_id, playback.tonie_id)
        if mode == "all" and first is not None:
            if action is not None and action[0] != "pause":
                # The order goes on: nothing ended yet
                again = None
            elif again is not None or action is not None:
                again = first
        if again is not None:
            self.runs(box_id).chosen(box_id, playback.tonie_id, again)
            _LOGGER.debug("Repeat %s: chapter %s plays from its start", mode, again + 1)
        return again

    async def _async_play_from(self, box_state: BoxState, chapter: int) -> None:
        """Send the box to the start of a chapter and let it play."""
        mac = box_state.box.mac
        if mac is None:
            return
        try:
            # A repeat does not start again what may not play any more
            self.refuse_if_limited(box_state)
        except BoxError:
            return
        try:
            await self.push.async_set_position(mac, chapter, 0)
            await self.push.async_play(mac)
        except CloudError as err:
            _LOGGER.debug("The box was not sent back for the repeat: %s", err)
            # The favourites judge the next report anew: a pause the repeat took the
            # place of is sent after all, and the repeat gets its next try with it
            self.chapter_unchosen(box_state, chapter)
            self.runs(box_state.box.id).failed(box_state.box.id)

    # ------------------------------------------------------------ commands of the page

    async def async_box_command(
        self, box_id: str, command: str, value: int | None, tonie_id: str | None = None
    ) -> None:
        """Send a player command from the page to a Toniebox 2.

        play, pause, next, previous (chapters), chapter (its index from 0),
        volume (level 0 to 12), sleep (minutes), sleep_clear. The sleep timer is refused while the alarm of
        a bedtime is due, as the media player's actions are.
        """
        box_state = self.data.boxes.get(box_id)
        if box_state is None:
            raise BoxError("unknown_box")
        mac = box_state.box.mac
        if not box_state.box.live or mac is None:
            raise BoxError("not_supported")
        self.refuse_if_asleep(box_state)
        if command in ("sleep", "sleep_clear") and self.due_alarm(box_id) is not None:
            raise BoxError("alarm_due")
        # What would start the figure is not sent while it may not play
        if command in ("play", "next", "previous", "chapter"):
            self.refuse_if_limited(box_state)
        playback = box_state.playback
        if command in ("next", "previous"):
            if playback is None or playback.tonie_id is None:
                raise BoxError("nothing_plays")
            chapter = self.chapter_step(box_state, 1 if command == "next" else -1)
            try:
                await self.push.async_set_position(mac, chapter, 0)
            except CloudError:
                self.chapter_unchosen(box_state, chapter)
                raise
        elif command == "chapter" and value is not None:
            # Before the box itself reports, the figure the cloud names counts
            if box_state.tonie_id is None:
                raise BoxError("nothing_plays")
            # A chapter meant for one figure does not play another one's; a figure that
            # carries a Tune plays the Tune's chapters
            if tonie_id is not None and box_state.tonie_id != tonie_id:
                raise BoxError("other_figure")
            tonie = self.content(box_state.tonie_id)
            if tonie is None or value >= len(tonie.chapters):
                raise BoxError("unknown_chapter")
            self.chapter_chosen(box_state, value)
            try:
                await self.push.async_set_position(mac, value, 0)
            except CloudError:
                self.chapter_unchosen(box_state, value)
                raise
        elif command == "play":
            await self.push.async_play(mac)
        elif command == "pause":
            await self.push.async_pause(mac)
        elif command == "volume" and value is not None:
            await self.push.async_set_volume(mac, value)
        elif command == "sleep" and value is not None:
            await self.push.async_set_sleep_timer(mac, value * 60)
        elif command == "sleep_clear":
            await self.push.async_clear_sleep_timer(mac)
        else:
            raise BoxError("invalid_command")

    # ------------------------------------------------------------ night mode

    async def async_set_night_mode(self, box_id: str, mode: NightMode) -> BoxState:
        """Keep the night mode of a Toniebox 2 and set the light ring as it asks now."""
        box_state = self.data.boxes.get(box_id)
        if box_state is None:
            raise BoxError("unknown_box")
        if not box_state.box.live:
            raise BoxError("not_supported")
        before = self.night_modes.get(box_id)
        mode = await self.night_modes.async_set(box_id, mode)
        if not mode.enabled and before is not None and before.applied == "night":
            # Switched off at night: the light ring comes back now, not at the end of the span
            await self.night_modes.async_applied(box_id, "night")
        self._check_night(box_state)
        self.async_update_listeners()
        return box_state

    def night_phase(self, box_state: BoxState) -> night.Phase | None:
        """Return the phase the night mode of a box is in now; None without one."""
        mode = self.night_modes.get(box_state.box.id)
        if mode is None or not mode.enabled:
            return None
        return night.phase(mode, self.now_at(box_state.box))

    @callback
    def _check_night(self, box_state: BoxState) -> None:
        """Set the light ring when the phase changed since the last time, and wait for the next."""
        box = box_state.box
        mode = self.night_modes.get(box.id)
        if (cancel := self._night_timers.pop(box.id, None)) is not None:
            cancel()
        if mode is None or not box.live:
            return
        if mode.enabled:
            now = self.now_at(box)
            wanted: night.Phase = night.phase(mode, now)

            @callback
            def _next(_now: datetime) -> None:
                self._night_timers.pop(box.id, None)
                if self.data is not None and (current := self.data.boxes.get(box.id)) is not None:
                    self._check_night(current)

            self._night_timers[box.id] = async_track_point_in_utc_time(
                self.hass, _next, dt_util.as_utc(night.next_change(mode, now))
            )
        elif mode.applied == "night":
            wanted = "day"
        else:
            return
        if wanted == mode.applied or box.id in self._night_busy:
            return
        self._night_busy.add(box.id)
        self.config_entry.async_create_background_task(
            self.hass, self._async_apply_night(box_state, wanted), f"{DOMAIN} night mode"
        )

    async def _async_apply_night(self, box_state: BoxState, wanted: night.Phase) -> None:
        box_id = box_state.box.id
        try:
            mode = self.night_modes.get(box_id)
            if mode is None:
                return
            value = night.brightness(mode, wanted)
            try:
                answer = await self.client.async_update_box(
                    box_state.box, {"lightringBrightness": value}
                )
            except CloudError as err:
                # The next poll tries again
                _LOGGER.debug("The light ring of a box was not set for the %s: %s", wanted, err)
                return
            if answer is not None:
                box_state.box = answer
            await self.night_modes.async_applied(box_id, wanted)
            _LOGGER.debug("Light ring set to %s %% for the %s", value, wanted)
            self.async_update_listeners()
        finally:
            self._night_busy.discard(box_id)

    @callback
    def _cancel_night_timers(self) -> None:
        for cancel in self._night_timers.values():
            cancel()
        self._night_timers.clear()

    # ------------------------------------------------------------ keep awake

    def keep_awake(self, box_id: str) -> dict[str, Any] | None:
        """Return what the player's button "keep awake" shows; None without the button.

        mode: "always" or "charging"; on: the button is on; active: the box is
        held awake now (on, awake, and charging if it has to).
        """
        mode = self.preferences.keep_awake.get(box_id)
        if mode is None:
            return None
        return {
            "mode": mode,
            "on": box_id in self.preferences.keep_awake_on,
            "active": box_id in self._keep_awake,
        }

    async def async_set_keep_awake_mode(self, box_id: str, mode: str | None) -> BoxState:
        """Set what the button "keep awake" of a Toniebox 2 does; None takes it away."""
        box_state = self.data.boxes.get(box_id)
        if box_state is None:
            raise BoxError("unknown_box")
        if not box_state.box.live:
            raise BoxError("not_supported")
        await self.preferences.async_set_keep_awake(box_id, mode)
        self._check_keep_awake(box_state)
        self.async_update_listeners()
        return box_state

    async def async_set_keep_awake(self, box_id: str, on: bool) -> BoxState:
        """Switch the button "keep awake" of a Toniebox 2 on or off."""
        box_state = self.data.boxes.get(box_id)
        if box_state is None:
            raise BoxError("unknown_box")
        if not box_state.box.live:
            raise BoxError("not_supported")
        if box_id not in self.preferences.keep_awake:
            raise BoxError("keep_awake_off")
        await self.preferences.async_set_keep_awake_on(box_id, on)
        self._check_keep_awake(box_state)
        self.async_update_listeners()
        return box_state

    def _keep_awake_wanted(self, box_state: BoxState) -> bool:
        box_id = box_state.box.id
        mode = self.preferences.keep_awake.get(box_id)
        if mode is None or box_id not in self.preferences.keep_awake_on:
            return False
        # Asleep it hears nothing; of the accounts that see a box, one holds it awake
        if not box_state.box.live or box_state.online is not True or not self.counts_box(box_id):
            return False
        return mode == "always" or (
            box_state.battery is not None and box_state.battery.charging is True
        )

    @callback
    def _check_keep_awake(self, box_state: BoxState) -> None:
        """Start or stop holding a box awake, as its button, its state and its battery ask."""
        box_id = box_state.box.id
        wanted = self._keep_awake_wanted(box_state)
        if wanted == (box_id in self._keep_awake):
            return
        if not wanted:
            self._keep_awake.pop(box_id)()
            _LOGGER.debug("No longer holding %s awake", box_state.box.name)
            return

        def _write(known: BoxState | None) -> None:
            self.config_entry.async_create_background_task(
                self.hass, self._async_keep_awake(box_id, known), f"{DOMAIN} keep awake"
            )

        @callback
        def _tick(_now: datetime) -> None:
            _write(None)

        self._keep_awake[box_id] = async_track_time_interval(self.hass, _tick, KEEP_AWAKE_EVERY)
        _LOGGER.debug("Holding %s awake", box_state.box.name)
        # The box may have been idle for minutes already; during the first poll it is
        # known only from that poll
        _write(box_state)

    async def _async_keep_awake(self, box_id: str, known: BoxState | None = None) -> None:
        """Write the light ring brightness back unchanged: the box counts that as use."""
        box_state = self.data.boxes.get(box_id) if self.data is not None else known
        if box_state is None or box_id not in self._keep_awake:
            return
        # Playing keeps it awake anyway; the night mode writes the light ring itself
        if box_state.playing or box_id in self._night_busy:
            return
        value = box_state.box.settings.lightring_brightness
        if value is None:
            _LOGGER.debug("%s names no light ring brightness to write back", box_state.box.name)
            return
        try:
            await self.client.async_update_box(
                box_state.box, {"lightringBrightness": value}, quiet=True
            )
        except CloudError as err:
            # The next turn tries again
            _LOGGER.debug("%s not held awake this time: %s", box_state.box.name, err)

    @callback
    def _cancel_keep_awake(self) -> None:
        for cancel in self._keep_awake.values():
            cancel()
        self._keep_awake.clear()

    # ------------------------------------------------------------ alarm

    def now_at(self, box: Box) -> datetime:
        """Return the time in the box's own zone; the schedules are local to the box."""
        zone = dt_util.get_time_zone(box.timezone) if box.timezone else None
        return dt_util.now(zone)

    def due_alarm(self, box_id: str) -> bedtime.NextAlarm | None:
        """Return the alarm the integration arms on the box now, or has armed."""
        box_state = self.data.boxes.get(box_id)
        return self._due(box_state) if box_state is not None else None

    def next_alarm(self, box_state: BoxState) -> bedtime.NextAlarm | None:
        """Return the next wake-up of a box: of its schedules or of its wake-up light."""
        if not box_state.box.alarm_capable:
            return None
        return bedtime.next_alarm(
            box_state.schedules, self.now_at(box_state.box), self.wake_up_light(box_state.box.id)
        )

    def wake_up_light(self, box_id: str) -> bedtime.OneTimeAlarm | None:
        """Return the wake-up light of a box, unless its time has passed."""
        light = self.preferences.wake_up_light.get(box_id)
        return light if light is not None and light.at > dt_util.utcnow() else None

    def _due(self, box_state: BoxState) -> bedtime.NextAlarm | None:
        if not box_state.box.alarm_capable:
            return None
        return bedtime.due(
            box_state.schedules, self.now_at(box_state.box), self.wake_up_light(box_state.box.id)
        )

    @callback
    def _check_alarm_later(self, box_id: str, delay: timedelta) -> None:
        """Look at the alarm of a box again after a while; a later request replaces it."""

        @callback
        def _check(_now: datetime) -> None:
            self._alarm_timers.pop(box_id, None)
            if self.data is not None and (box_state := self.data.boxes.get(box_id)) is not None:
                self._check_alarm(box_state, self.data)

        if (cancel := self._alarm_timers.pop(box_id, None)) is not None:
            cancel()
        self._alarm_timers[box_id] = async_call_later(self.hass, delay, _check)

    def _note_asleep_later(self, box_id: str) -> None:
        """Tell the favourites that a box sleeps, once it stayed offline for a moment.

        A box that wakes reports "offline" once more among its first
        messages; only one that is still offline after a while went to sleep.
        """
        went = dt_util.utcnow().timestamp()

        @callback
        def _look(_now: datetime) -> None:
            self._asleep_timers.pop(box_id, None)
            box_state = self.data.boxes.get(box_id) if self.data is not None else None
            if box_state is not None and box_state.online is False:
                self.runs(box_id).away(box_id, went)

        if (cancel := self._asleep_timers.pop(box_id, None)) is not None:
            cancel()
        self._asleep_timers[box_id] = async_call_later(self.hass, ASLEEP_AFTER, _look)

    @callback
    def _cancel_asleep_timers(self) -> None:
        for cancel in self._asleep_timers.values():
            cancel()
        self._asleep_timers.clear()

    @callback
    def _cancel_fresh_timers(self) -> None:
        for cancel in self._fresh_timers.values():
            cancel()
        self._fresh_timers.clear()

    @callback
    def _cancel_save_again_timers(self) -> None:
        for cancel in self._save_again_timers.values():
            cancel()
        self._save_again_timers.clear()

    @callback
    def _cancel_alarm_timers(self) -> None:
        for cancel in self._alarm_timers.values():
            cancel()
        self._alarm_timers.clear()

    @callback
    def _check_alarm(self, box_state: BoxState, state: CloudState) -> None:
        """Arm the due alarm of a box, or clear a stale one of ours, if the box listens now."""
        box = box_state.box
        if not box.alarm_capable or box.mac is None:
            return
        now = dt_util.utcnow()
        light = self.preferences.wake_up_light.get(box.id)
        if light is not None and light.at <= now:
            # It rang (or the box was off then): a wake-up light rings once
            self.preferences.set_wake_up_light(box.id, None)
        armed = self._armed.get(box.id)
        if armed is not None and armed <= now:
            # It rang (or the box was off): nothing of ours is armed any more
            self._armed.pop(box.id, None)
            armed = None
        step = bedtime.decide(self._due(box_state), box_state.sleep_timer, armed)
        if step is None or not state.push_connected or box_state.online is not True:
            return
        if step[0] == "arm" and step[1].at - now < bedtime.LEAD:
            # The box would drop it: an alarm that came online too late is missed
            return
        if box_state.online_since is not None and now - box_state.online_since < bedtime.SETTLE:
            self._check_alarm_later(box.id, bedtime.SETTLE - (now - box_state.online_since))
            return
        sent = self._alarm_sent.get(box.id)
        if sent is not None and now - sent < bedtime.RETRY:
            return
        # A box that does not confirm is not asked forever: a few times per time online
        target = step[1].at if step[0] == "arm" else None
        tried_for, tries = self._alarm_tries.get(box.id, (None, 0))
        tries = tries + 1 if tried_for == target else 1
        self._alarm_tries[box.id] = (target, tries)
        if tries > bedtime.TRIES:
            if tries == bedtime.TRIES + 1:
                _LOGGER.warning(
                    "The box %s did not confirm its alarm; it is tried again when it comes online",
                    box.name,
                )
            return
        self._alarm_sent[box.id] = now
        self.config_entry.async_create_background_task(
            self.hass, self._async_alarm_step(box_state, step), f"{DOMAIN} alarm"
        )

    async def _async_alarm_step(self, box_state: BoxState, step: bedtime.Step) -> None:
        mac = box_state.box.mac
        if mac is None:
            return
        try:
            if step[0] == "arm":
                alarm = step[1]
                seconds = round((alarm.at - dt_util.utcnow()).total_seconds())
                # Checked a moment ago; a few seconds late beats a dropped alarm
                seconds = max(seconds, round(bedtime.LEAD.total_seconds()))
                await self.push.async_set_alarm(mac, seconds, alarm.alarm)
                self._armed[box_state.box.id] = alarm.at
                _LOGGER.debug("Alarm armed for %s", alarm.at.isoformat())
            else:
                await self.push.async_clear_sleep_timer(mac)
                self._armed.pop(box_state.box.id, None)
                _LOGGER.debug("An alarm no schedule wants any more was cleared")
        except CloudError as err:
            _LOGGER.debug("The alarm of a box was not sent: %s", err)
        # Should the box not confirm, the next check asks again after the retry time
        self._check_alarm_later(box_state.box.id, bedtime.RETRY + timedelta(seconds=5))

    async def async_save_schedule(
        self, box_id: str, schedule_id: str | None, fields: dict[str, Any]
    ) -> BoxState:
        """Create or change a bedtime schedule of a box, then read them again."""
        box_state = self._alarm_box(box_id)
        if schedule_id is not None and not any(
            s.id == schedule_id for s in box_state.schedules or ()
        ):
            raise BoxError("unknown_schedule")
        await self.client.async_save_bedtime_schedule(box_state.box, schedule_id, fields)
        return await self._async_schedules_changed(box_state)

    async def async_delete_schedule(self, box_id: str, schedule_id: str) -> BoxState:
        """Delete a bedtime schedule of a box, then read them again."""
        box_state = self._alarm_box(box_id)
        if not any(s.id == schedule_id for s in box_state.schedules or ()):
            raise BoxError("unknown_schedule")
        await self.client.async_delete_bedtime_schedule(box_state.box, schedule_id)
        return await self._async_schedules_changed(box_state)

    async def async_change_settings(self, box_id: str, changes: dict[str, Any]) -> BoxState:
        """Change the name or settings of a box (our names) and keep what the cloud answers.

        A setting the box does not have (one of the other generation, or one
        behind a feature flag the box lacks) is refused before the cloud is asked.
        """
        box_state = self.data.boxes.get(box_id)
        if box_state is None:
            raise BoxError("unknown_box")
        box = box_state.box
        fields: dict[str, Any] = {}
        for name, value in changes.items():
            if name == "name":
                fields["name"] = value
                continue
            if not setting_supported(box, name):
                raise BoxError("not_supported")
            if name in STEPPED_SETTINGS and not box.live and value not in VOLUME_STEPS:
                raise BoxError("invalid_value")
            fields[SETTING_FIELDS[name][0]] = value
        answer = await self.client.async_update_box(box, fields)
        if answer is None:
            answer = await self.client.async_box(box)
        if answer is not None:
            box_state.box = answer
        self._follow_box_names(self.data)
        self.async_update_listeners()
        return box_state

    async def async_set_wake_up_light(self, box_id: str, at: datetime, alarm: Alarm) -> BoxState:
        """Set the wake-up light of a box: one alarm at that time; a former one is replaced.

        It is armed as soon as it is within the timer's reach and the box is
        online, unless a schedule's alarm rings before it.
        """
        box_state = self._alarm_box(box_id)
        if at - dt_util.utcnow() < bedtime.LEAD:
            raise BoxError("alarm_too_soon")
        self._forget_light(box_state)
        self.preferences.set_wake_up_light(box_id, bedtime.OneTimeAlarm(at, alarm))
        _LOGGER.info("Wake-up light of %s set for %s", box_state.box.name, at.isoformat())
        return self._alarms_changed(box_state)

    async def async_clear_wake_up_light(self, box_id: str) -> BoxState:
        """Drop the wake-up light of a box, and its alarm on the box if armed."""
        box_state = self._alarm_box(box_id)
        if self._forget_light(box_state):
            _LOGGER.info("Wake-up light of %s cleared", box_state.box.name)
        return self._alarms_changed(box_state)

    def _forget_light(self, box_state: BoxState) -> bool:
        """Drop the wake-up light of a box; an alarm the box carries for it counts as ours.

        After a restart the integration no longer knows what it armed; the
        box's timer for the light's time is taken as its own, so the next
        check clears it unless another alarm takes its place.
        """
        light = self.preferences.wake_up_light.get(box_state.box.id)
        if light is None:
            return False
        if bedtime.armed_for(box_state.sleep_timer, light.at):
            self._armed[box_state.box.id] = light.at
        self.preferences.set_wake_up_light(box_state.box.id, None)
        return True

    def _alarms_changed(self, box_state: BoxState) -> BoxState:
        """Act on a changed alarm at once, not after the retry time."""
        self._alarm_sent.pop(box_state.box.id, None)
        self._alarm_tries.pop(box_state.box.id, None)
        self._check_alarm(box_state, self.data)
        self.async_update_listeners()
        return box_state

    def _alarm_box(self, box_id: str) -> BoxState:
        box_state = self.data.boxes.get(box_id)
        if box_state is None:
            raise BoxError("unknown_box")
        if not box_state.box.alarm_capable:
            raise BoxError("no_alarm")
        return box_state

    async def _async_schedules_changed(self, box_state: BoxState) -> BoxState:
        await self._async_read_schedules(box_state)
        return self._alarms_changed(box_state)

    @callback
    def set_push_connected(self, connected: bool) -> None:
        """Note that the push channel came or went."""
        self.data.push_connected = connected
        if not connected:
            # Without the channel nothing is known about playing or being on; count no further
            for box_state in self.data.boxes.values():
                self._stop_playing(box_state)
            self.battery_stats.pause_all()
            self.battery_stats.save_soon()
        else:
            for box_state in self.data.boxes.values():
                self._check_alarm_later(box_state.box.id, bedtime.SETTLE)
        self.async_update_listeners()

    def counts_box(self, box_id: str) -> bool:
        """Return whether this account counts the listening time of a box (see box_owner).

        While this entry is being set up, it is not loaded yet; an older
        loaded entry with the box then counts it.
        """
        owner = box_owner(self.hass, box_id)
        return owner is None or owner is self.config_entry

    def _stop_playing(self, box_state: BoxState) -> None:
        if box_state.playback is not None and box_state.playback.playing:
            box_state.playback = replace(box_state.playback, paused=True)
        if self.analytics is not None:
            self.analytics.observe(
                box_state.box.id,
                self.played_id(box_state.tonie_id) if box_state.tonie_id else None,
                False,
            )

    @callback
    def async_add_placement_listener(
        self, box_id: str, listener: PlacementListener
    ) -> Callable[[], None]:
        """Call the listener when the figure on a box changes."""
        self._placement_listeners[box_id].append(listener)

        @callback
        def remove() -> None:
            self._placement_listeners[box_id].remove(listener)

        return remove

    # ------------------------------------------------------------ chapters

    def _needs_details(self, tonie: Tonie | None) -> bool:
        """Return whether the figure's chapter names are unknown and worth asking for."""
        return (
            tonie is not None
            and not tonie.chapters
            and tonie.id not in self._details
            and tonie.id not in self._details_missing
        )

    def _needs_lengths(self, tonie: Tonie | None) -> bool:
        """Return whether a box should be asked for the figure's chapters with lengths.

        The library names the chapters of bought figures but does not time
        them; the box the figure stands on tells both. Names already kept,
        from the library or from a box that knew no lengths either, do not
        answer the question and so do not stop the asking. A box that told
        nothing is asked again an hour later, or when the figure is placed
        anew. Creative figures are never asked for: the cloud times them.
        """
        if tonie is None or tonie.kind is TonieKind.CREATIVE:
            return False
        asked = self._lengths_asked.get(tonie.id)
        if asked is not None and dt_util.utcnow() - asked < LENGTHS_RETRY:
            return False
        if any(c.seconds for c in tonie.chapters):
            return False
        details = self._details.get(tonie.id)
        return details is None or not any(c.seconds for c in details.chapters)

    def _with_details(self, tonie: Tonie) -> Tonie:
        """Fill in what the box told about the figure, where the library is silent.

        Creative figures stay as the cloud describes them: their chapters
        carry the IDs that rearranging them needs.
        """
        details = self._details.get(tonie.id)
        if details is None or tonie.kind is TonieKind.CREATIVE:
            return tonie
        return replace(
            tonie,
            # Chapters learned from a box carry their lengths; the library's only names
            chapters=details.chapters or tonie.chapters,
            series=tonie.series or details.series,
            image_url=tonie.image_url or details.image_url,
        )

    def _kept_for(self, playback: Playback | None) -> TonieDetails | None:
        """Return the timed chapters a box told earlier about the bought figure that plays.

        None for a figure that plays something else: a creative figure its
        own chapters, one that carries a Tune the Tune's.
        """
        if playback is None or playback.tonie_id is None:
            return None
        tonie = self.data.tonies.get(playback.tonie_id)
        details = self._details.get(playback.tonie_id)
        if (
            tonie is None
            or tonie.kind is TonieKind.CREATIVE
            or details is None
            or not any(c.seconds for c in details.chapters)
            or self.tune_on(tonie.id) is not None
        ):
            return None
        return details

    def _chapter_difference(self, playback: Playback | None) -> str | None:
        """Say how the chapter that plays differs from the one kept under its number, if it does."""
        details = self._kept_for(playback)
        if details is None or playback is None or playback.chapter is None:
            return None
        number = playback.chapter + 1
        if playback.chapter >= len(details.chapters):
            return f"chapter {number} plays, {len(details.chapters)} are kept"
        kept = details.chapters[playback.chapter].seconds
        if (
            playback.duration is not None
            and kept
            and abs(playback.duration - kept) > LENGTH_TOLERANCE
        ):
            return f"chapter {number} lasts {playback.duration:.0f} s, {kept:.0f} s are kept"
        return None

    def chapter_fits(self, box_state: BoxState) -> bool:
        """Return whether the known title belongs to the chapter that plays; a wrong one is not shown."""
        return self._chapter_difference(box_state.playback) is None and not self.box_behind(
            box_state
        )

    def box_behind(self, box_state: BoxState) -> bool:
        """Return whether the box plays a creative figure as it was before its chapters changed.

        A box keeps the figure's content and goes on playing it until it
        fetched the new one; the cloud names only the new chapters. The box
        tells number and length of the chapter that plays: one the figure does
        not have, or one that lasts differently, is of the old content, and so
        is everything else the box plays until it names another version or the
        figure is taken off. A chapter the cloud has not converted yet has no
        length to compare.
        """
        playback = box_state.playback
        heard = self._heard.get(box_state.box.id)
        if (
            playback is None
            or playback.tonie_id is None
            or heard is None
            or heard.tonie_id != playback.tonie_id
            or self.tune_on(heard.tonie_id) is not None
        ):
            return False
        tonie = self.data.tonies.get(heard.tonie_id)
        # A figure without any chapter was emptied: the box may still play what it had
        if tonie is None or tonie.kind is not TonieKind.CREATIVE:
            return False
        return any(
            chapter >= len(tonie.chapters)
            or bool(
                (known := tonie.chapters[chapter].seconds)
                and abs(seconds - known) > LENGTH_TOLERANCE
            )
            for chapter, seconds in heard.seconds.items()
        )

    def _hear_creative(self, box_state: BoxState) -> None:
        """Keep the length of the chapter a box plays of a creative figure, to compare it.

        Where it does not fit, the figure is read once: it may have been
        changed in the app, and the box be ahead of what is known here.
        """
        playback = box_state.playback
        box_id = box_state.box.id
        tonie = self.data.tonies.get(playback.tonie_id or "") if playback else None
        if playback is None or tonie is None or tonie.kind is not TonieKind.CREATIVE:
            self._heard.pop(box_id, None)
            return
        heard = self._heard.get(box_id)
        chapter, seconds = playback.chapter, playback.duration
        before = heard.seconds.get(chapter) if heard and chapter is not None else None
        if (
            heard is None
            or heard.tonie_id != tonie.id
            or heard.version != playback.content_version
            # The same chapter lasts differently now: the box has new content
            or (before and seconds and abs(before - seconds) > LENGTH_TOLERANCE)
        ):
            heard = self._heard[box_id] = _Heard(tonie.id, playback.content_version)
        if chapter is not None and seconds:
            heard.seconds[chapter] = seconds
        if heard.read or not self.box_behind(box_state):
            return
        heard.read = True
        _LOGGER.info(
            "A box plays %s with other chapters than the cloud names (chapter %s, %s s; "
            "content version %s)",
            self._figure_name(tonie.id),
            chapter + 1 if chapter is not None else None,
            round(seconds) if seconds else None,
            _version_text(playback.content_version),
        )
        self.config_entry.async_create_background_task(
            self.hass, self._async_read_creative(tonie), f"{DOMAIN} read figure again"
        )

    def _check_kept_chapters(self, box_state: BoxState) -> None:
        """Read a figure's chapters again once the box plays other content than they describe.

        Some figures grow: an advent calendar gets a chapter a day. The box
        then names another content version, or plays a chapter that is not
        kept or lasts differently. Each is logged with both versions. The
        cloud is asked once per version and kind of difference, and again an hour later or when the
        figure is placed anew, while the difference lasts.
        """
        playback = box_state.playback
        details = self._kept_for(playback)
        if details is None or playback is None or playback.tonie_id is None:
            return
        tonie_id = playback.tonie_id
        version = playback.content_version
        difference = self._chapter_difference(playback)
        chapter_differs = difference is not None
        if difference is None:
            if version is None or version == details.content_version:
                return
            difference = "another content version"
        now = dt_util.utcnow()
        asked = self._reread.get(tonie_id)
        if (
            asked is not None
            and asked[:2] == (version, chapter_differs)
            and now - asked[2] < LENGTHS_RETRY
        ):
            return
        self._reread[tonie_id] = (version, chapter_differs, now)
        _LOGGER.info(
            "Chapters of figure %s do not fit the box: %s; content version %s, kept %s",
            short_ids(tonie_id),
            difference,
            _version_text(version),
            _version_text(details.content_version),
        )
        self.config_entry.async_create_background_task(
            self.hass,
            self._async_reread_chapters(box_state.box.id, tonie_id, details),
            f"{DOMAIN} chapters again",
        )

    async def _async_reread_chapters(
        self, box_id: str, tonie_id: str, before: TonieDetails
    ) -> None:
        """Read the chapters again and log what came of it; without an answer the old ones stay."""
        await self._async_details_for_placement(box_id, tonie_id, again=True)
        after = self._details.get(tonie_id)
        if after is None or after is before:
            return
        _LOGGER.info(
            "Chapters of figure %s read again: %s, before %s; %s; content version %s, before %s",
            short_ids(tonie_id),
            len(after.chapters),
            len(before.chapters),
            "unchanged" if after.chapters == before.chapters else "changed",
            _version_text(after.content_version),
            _version_text(before.content_version),
        )

    async def _async_fetch_details(
        self, box_id: str, tonie_id: str, named: bool, again: bool = False
    ) -> bool:
        """Ask the cloud for the chapters of the figure on a box; True when learned.

        ``named`` says whether the library already names the chapters: then
        only lengths are worth keeping. ``again``: kept chapters no longer
        fit, so an answer without chapters is worth a line in the log.
        """
        level = logging.INFO if again else logging.DEBUG
        box_state = self.data.boxes.get(box_id) if self.data else None
        playback = box_state.playback if box_state else None
        version = playback.content_version if playback and playback.content_version else 0
        try:
            details = await self.client.async_playback_info(box_id, tonie_id, version)
        except CloudError as err:
            _LOGGER.log(level, "Chapters of a figure not read: %s", err)
            return False
        if details is None or not details.chapters:
            _LOGGER.log(
                level,
                "No chapters for a figure (status %s, content version %s)",
                details.status if details else None,
                version,
            )
            # "outdated" means the box's version was not the latest: worth asking again
            if details is None or details.status != "outdated":
                self._lengths_asked[tonie_id] = dt_util.utcnow()
            return False
        if not any(c.seconds for c in details.chapters):
            # Names without lengths: kept only where nothing names them yet, asked again later
            _LOGGER.log(level, "The box named the chapters of a figure but did not time them")
            self._lengths_asked[tonie_id] = dt_util.utcnow()
            if named or tonie_id in self._details:
                return False
        self._details[tonie_id] = replace(details, content_version=version or None)
        self._details_store.async_delay_save(self._details_to_save, 10)
        return True

    async def _async_ask_library_details(self, tonies: dict[str, Tonie]) -> None:
        """Ask the app's detail query for a few bought figures still without chapters.

        Needed only when the library query came back without chapters; a
        handful per poll keeps the cloud traffic small.
        """
        waiting = [
            t for t in tonies.values() if t.kind is TonieKind.CONTENT and self._needs_details(t)
        ][:DETAILS_PER_POLL]
        for tonie in waiting:
            try:
                detail = await self.client.async_content_tonie(tonie.household_id, tonie.id)
            except CloudError as err:
                _LOGGER.debug("Detail of a figure not read: %s", err)
                return
            if detail is None or not detail.chapters:
                self._details_missing.add(tonie.id)
                continue
            self._details[tonie.id] = TonieDetails(
                title=detail.name,
                series=detail.series,
                image_url=detail.image_url,
                chapters=detail.chapters,
                status="available",
            )
            self._details_store.async_delay_save(self._details_to_save, 10)

    async def _async_details_for_placement(
        self, box_id: str, tonie_id: str, again: bool = False
    ) -> None:
        """A figure with unknown or outdated chapters stands on a box: learn them, tell the entities."""
        tonie = self.data.tonies.get(tonie_id)
        named = bool(tonie and tonie.chapters)
        if (
            await self._async_fetch_details(box_id, tonie_id, named, again)
            and tonie_id in self.data.tonies
        ):
            self.data.tonies[tonie_id] = self._with_details(self.data.tonies[tonie_id])
            self.async_update_listeners()

    def _details_to_save(self) -> dict[str, Any]:
        return {"tonies": {tonie_id: _details_to_dict(d) for tonie_id, d in self._details.items()}}

    # --------------------------------------------------- creative figures

    def _creative(self, tonie_id: str) -> Tonie:
        """Return the creative figure, or refuse: only those take chapters."""
        tonie = self.data.tonies.get(tonie_id)
        if tonie is None:
            raise ChapterError("unknown_figure")
        if tonie.kind is not TonieKind.CREATIVE:
            raise ChapterError("not_creative")
        return tonie

    async def async_arrange_chapters(
        self, tonie_id: str, chapter_ids: list[str], titles: dict[str, str] | None = None
    ) -> Tonie:
        """Keep only the named chapters of a creative figure, in the given order.

        titles renames chapters by their ID; a new title converts nothing.

        Order and deletions go to the cloud in one request, because every
        change makes the cloud convert the whole figure again.
        """
        tonie = self._creative(tonie_id)
        self._refuse_album(tonie_id)
        by_id = {c.id: c for c in tonie.chapters}
        if len(set(chapter_ids)) != len(chapter_ids) or any(c not in by_id for c in chapter_ids):
            raise ChapterError("unknown_chapter")
        titles = titles or {}
        if any(c not in by_id for c in titles):
            raise ChapterError("unknown_chapter")
        chapters = [
            replace(by_id[c], title=titles[c][:CHAPTER_TITLE_MAX]) if c in titles else by_id[c]
            for c in chapter_ids
        ]
        answer = await self._async_write_chapters(tonie, chapters)
        return await self._async_take_creative(tonie, answer)

    async def async_update_figure(self, tonie_id: str, fields: dict[str, Any]) -> Tonie:
        """Change name or live mode of a creative figure (the cloud's names).

        Bought figures and discs keep the name they came with.
        """
        tonie = self._creative(tonie_id)
        answer = await self.client.async_update_creative(tonie.household_id, tonie_id, fields)
        return await self._async_take_creative(tonie, answer)

    async def async_add_chapter(
        self,
        tonie_id: str,
        title: str,
        data: bytes,
        filename: str,
        content_type: str,
        *,
        for_album: bool = False,
        item_id: str | None = None,
    ) -> Tonie:
        """Upload an audio file and append it as a chapter of a creative figure.

        item_id names the library file it came from, so the chapter can be
        uploaded again should the cloud not convert it; any other upload is kept
        until its chapter is converted. for_album uploads from the library
        without a note: the album's placement names the file.

        A figure a Tune lies on takes no chapters: the cloud would answer, but
        the chapter would not play and could be lost. The Tunes are read anew
        first, since a Tune may have been laid on in the app. The figure must
        have the new chapter: in the cloud's answer, or read again a few times,
        since the cloud may answer with the figure as it was and show the
        chapter a moment later; else the upload counts as failed.
        """
        tonie = self._creative(tonie_id)
        await self.async_refuse_tune(tonie_id)
        if not for_album:
            self._refuse_album(tonie_id)
        _LOGGER.info("Adding chapter %r to %s", title, self._figure_name(tonie_id))
        asked = dt_util.utcnow()
        file_id = await self.client.async_upload_file(data, filename, content_type)
        async with self._chapters_lock:
            answer = await self.client.async_add_chapter(
                tonie.household_id, tonie_id, title, file_id
            )
        figure = await self._async_take_creative(tonie, answer)

        def has_it(figure: Tonie) -> bool:
            return any(c.file == file_id for c in figure.chapters) or len(figure.chapters) > len(
                tonie.chapters
            )

        tries = 0
        while not has_it(figure) and tries < CHAPTER_CONFIRM_TRIES:
            tries += 1
            await asyncio.sleep(CHAPTER_CONFIRM_PAUSE)
            figure = await self._async_take_creative(tonie, None)
        shown = has_it(figure)
        if tries and shown:
            _LOGGER.info("The cloud showed chapter %r after %s more reads", title, tries)
        if not shown and (fresh := self._fresh.get(tonie_id)) is not None and fresh > asked:
            # The cloud told a box the figure changed: the chapter is there, the
            # reads only lag behind (seen 28.11.2026)
            _LOGGER.info(
                "The cloud does not show chapter %r of %s yet, but told the box it changed; "
                "it is read again in %.0f s",
                title,
                self._figure_name(tonie_id),
                FRESH_READ_AGAIN,
            )
            self._read_creative_later(tonie)
            return figure
        if not shown:
            _LOGGER.warning(
                "The cloud answered chapter %r of %s without it: %s chapters before, %s after",
                title,
                self._figure_name(tonie_id),
                len(tonie.chapters),
                len(figure.chapters),
            )
            raise ChapterError("chapter_missing")
        _LOGGER.info(
            "Chapter %r is on %s, now %s chapters",
            title,
            self._figure_name(tonie_id),
            len(figure.chapters),
        )
        # Where the file can be had again should the cloud not convert it: the library,
        # else a copy kept until it is converted (an album's files are in the library)
        new = [c for c in figure.chapters if c.file == file_id] or [
            c for c in figure.chapters if c.id not in {c.id for c in tonie.chapters}
        ]
        if len(new) == 1 and item_id is not None:
            self.conversions.set_origin(new[0].id, item_id)
        elif len(new) == 1 and not for_album and new[0].transcoding:
            await self.conversions.async_keep(new[0].id, data, filename, content_type)
        return figure

    async def async_refuse_tune(self, tonie_id: str) -> None:
        """Refuse a change of chapters while a Tune lies on the figure, after reading the Tunes."""
        await self.async_read_tunes()
        if (on := self.tune_on(tonie_id)) is not None:
            _LOGGER.info(
                "%s carries Tune %r: no chapters added", self._figure_name(tonie_id), on.title
            )
            raise ChapterError(
                "tune_on", f"The Tune {on.title!r} lies on the figure; take it off first"
            )

    def _refuse_album(self, tonie_id: str) -> None:
        """Refuse a change of chapters while a creative album lies on the figure.

        Its chapters belong to the album: changed, the figure would no longer
        hold it. An album being laid on refuses as well.
        """
        if tonie_id in self._album_busy:
            raise ChapterError("album_busy")
        if (album := self.album_on(tonie_id)) is not None:
            raise ChapterError(
                "album_on",
                f"The creative album {album.name!r} lies on the figure; take it off first",
            )

    # ------------------------------------------- conversions that never end

    def _library_source(self, tonie_id: str, chapter_id: str) -> str | None:
        """The library file a chapter can be uploaded from again, if the library has it."""
        placement = self.albums.placement(tonie_id)
        placed = (
            [p.item_id for p in placement.chapters if p.chapter_id == chapter_id]
            if placement
            else []
        )
        item_id = placed[0] if placed else self.conversions.origin(chapter_id)
        library = self.hass.data.get(collection.DATA_COLLECTION)
        if item_id is None or library is None or library.item(item_id) is None:
            return None
        return item_id

    def _can_upload_again(self, tonie_id: str, chapter_id: str) -> bool:
        """Whether the file of a chapter is at hand: in the library, or kept since the upload."""
        return self._library_source(tonie_id, chapter_id) is not None or self.conversions.kept(
            chapter_id
        )

    async def _async_source(self, tonie_id: str, chapter_id: str) -> tuple[bytes, str, str] | None:
        """The file of a chapter to upload again: its bytes, name and type; None if gone."""
        library = self.hass.data.get(collection.DATA_COLLECTION)
        if library is not None and (item_id := self._library_source(tonie_id, chapter_id)):
            try:
                data, item = await library.async_read(item_id)
            except collection.CollectionError:
                return None
            return data, item.original, collection.content_type(item.file)
        if (found := await self.conversions.async_read_kept(chapter_id)) is not None:
            data, kept = found
            return data, kept.original, kept.content_type
        return None

    def stuck_chapters(self, tonie: Tonie) -> dict[str, bool]:
        """The chapters of a creative figure the cloud does not finish converting.

        Each with whether its file is at hand to upload it again.
        """
        if tonie.kind is not TonieKind.CREATIVE:
            return {}
        now = dt_util.utcnow()
        return {
            c.id: self._can_upload_again(tonie.id, c.id)
            for c in tonie.chapters
            if c.transcoding and self.conversions.stuck(c.id, now)
        }

    def album_stuck(self, album: Album) -> tuple[set[str], list[str]]:
        """The files of an album whose chapters do not finish converting, and on which figures."""
        items: set[str] = set()
        figures: list[str] = []
        for figure_id in self.album_figures(album.id):
            placement = self.albums.placement(figure_id)
            tonie = self.data.tonies.get(figure_id) if self.data else None
            if placement is None or tonie is None:
                continue
            stuck = self.stuck_chapters(tonie)
            hits = {p.item_id for p in placement.chapters if stuck.get(p.chapter_id)}
            if hits:
                items |= hits
                figures.append(figure_id)
        return items, figures

    async def async_upload_again(self, tonie_id: str) -> Tonie:
        """Upload the stuck chapters of a creative figure again, each in its place.

        Only chapters whose file is at hand; each new chapter takes the place
        and title of the one it replaces, all in one request at the end. A
        creative album on the figure keeps lying there.
        """
        tonie = self._creative(tonie_id)
        if tonie_id in self._album_busy:
            raise ChapterError("album_busy")
        redo = [chapter_id for chapter_id, can in self.stuck_chapters(tonie).items() if can]
        if not redo:
            raise ChapterError("nothing_stuck")
        name = self._figure_name(tonie_id)
        _LOGGER.info("Uploading %s stuck chapters of %s again", len(redo), name)
        self._album_busy.add(tonie_id)
        try:
            titles = {c.id: c.title for c in tonie.chapters}
            figure = tonie
            swap: dict[str, str] = {}
            for old_id in redo:
                if (source := await self._async_source(tonie_id, old_id)) is None:
                    raise ChapterError("missing_items")
                data, filename, content_type = source
                before = {c.id for c in figure.chapters}
                figure = await self.async_add_chapter(
                    tonie_id, titles[old_id], data, filename, content_type, for_album=True
                )
                new = [c for c in figure.chapters if c.id not in before]
                if len(new) != 1:
                    _LOGGER.warning(
                        "Uploading %r of %s again: the cloud showed %s new chapters",
                        titles[old_id],
                        name,
                        len(new),
                    )
                    raise ChapterError("chapter_missing")
                swap[old_id] = new[0].id
                # Its files go with it before the old chapter leaves the figure
                self.conversions.replaced(old_id, new[0].id)
            # The new chapters take the places of the old ones, which go
            by_id = {c.id: c for c in figure.chapters}
            if any(new_id not in by_id for new_id in swap.values()):
                raise ChapterError("chapter_missing")
            added = set(swap.values())
            chapters = [
                replace(by_id[swap[c.id]], title=c.title) if c.id in swap else c
                for c in figure.chapters
                if c.id not in added
            ]
            answer = await self._async_write_chapters(tonie, chapters)
            figure = await self._async_take_creative(tonie, answer)
            placement = self.albums.placement(tonie_id)
            if placement is not None and set(swap) & set(placement.chapter_ids):
                await self.albums.async_place(
                    tonie_id,
                    Placement(
                        placement.album_id,
                        tuple(
                            replace(p, chapter_id=swap.get(p.chapter_id, p.chapter_id))
                            for p in placement.chapters
                        ),
                    ),
                )
            _LOGGER.info("Uploaded %s chapters of %s again", len(swap), name)
            return figure
        finally:
            self._album_busy.discard(tonie_id)
            self.async_update_listeners()

    async def async_add_chapter_from_link(
        self,
        tonie_id: str,
        url: str,
        progress: Callable[[dict[str, Any]], None],
        cancelled: asyncio.Event,
    ) -> Tonie:
        """Fetch the audio of a video through the Media Fetcher app and append it as a chapter.

        The progress callback hears what happens: the video being read
        ("probe"), the download with its bytes, the conversion, the upload.
        A video that does not fit into the figure's free time is refused
        before anything is fetched. Setting the event gives up a running
        job; an upload that has begun completes.
        """
        tonie = self._creative(tonie_id)
        try:
            link = URL(url)
        except ValueError:
            link = None
        if link is None or link.scheme not in ("http", "https") or not link.host:
            raise ChapterError("invalid_url")
        app = await fetcher.async_find(self.hass)
        if app is None:
            raise ChapterError("fetcher_missing")
        await self.async_refuse_tune(tonie_id)
        self._refuse_album(tonie_id)
        client = fetcher.FetcherClient(self.hass, app, self.preferences.fetch_max_bytes)
        progress({"stage": "probe"})
        _LOGGER.info("Fetching a link for %s through %s", self._figure_name(tonie_id), app.host)
        video = await client.async_info(url)
        _LOGGER.info("The link is %r (%s s)", video.title, video.seconds)
        free = tonie.seconds_remaining
        if free is not None and video.seconds is not None and video.seconds > free:
            raise ChapterError(
                "too_long",
                f"The video lasts {_clock(video.seconds)}, the figure has {_clock(free)} left",
            )
        about = {"title": video.title, "seconds": video.seconds}

        def report(job: fetcher.Job) -> None:
            stage = "convert" if job.state == "converting" else "download"
            progress({"stage": stage, **about, "done": job.done, "total": job.total})

        progress({"stage": "download", **about, "done": 0, "total": None})
        job_id = await client.async_start(url, round(free) if free is not None else None)
        try:
            job = await client.async_wait(job_id, report, cancelled)
            data = await client.async_file(job_id)
        finally:
            await client.async_forget(job_id)
        _LOGGER.info(
            "Media Fetcher job %s gave %.1f MB of %s", job_id, len(data) / 1e6, job.content_type
        )
        progress({"stage": "upload", **about, "done": 0, "total": len(data)})
        return await self.async_add_chapter(
            tonie_id,
            video.title,
            data,
            f"{video.id}.{fetcher.FORMAT}",
            job.content_type or fetcher.CONTENT_TYPE,
        )

    async def async_add_chapter_from_text(self, tonie_id: str, text: str, title: str) -> Tonie:
        """Let the account's voice speak a text and append it as a chapter of a creative figure.

        Refused when no voice can speak, before anything is spoken.
        """
        tonie = self._creative(tonie_id)
        self._refuse_album(tonie_id)
        engine = speech.find_engine(self.hass, self.preferences.speech_engine)
        if engine is None:
            raise ChapterError("speech_missing")
        try:
            extension, data = await speech.async_speak(
                self.hass,
                engine,
                text,
                self.preferences.voice,
                self.preferences.voice_language,
            )
        except speech.SpeechError as err:
            raise ChapterError(
                "speech_failed", f"The voice could not speak the text: {err}"
            ) from err
        content_type = {"mp3": "audio/mpeg", "wav": "audio/wav", "ogg": "audio/ogg"}.get(
            extension, "audio/mpeg"
        )
        return await self.async_add_chapter(
            tonie.id, title, data, f"text.{extension}", content_type
        )

    async def async_refresh_creative(self, tonie_id: str) -> Tonie:
        """Read one creative figure again, while the cloud converts its chapters."""
        tonie = self._creative(tonie_id)
        return await self._async_take_creative(tonie, None)

    async def _async_write_chapters(self, tonie: Tonie, chapters: list[Chapter]) -> Tonie | None:
        """Replace the chapters of a creative figure in the cloud.

        Written while the cloud still converts some of them, the box may never
        be given the new content (seen 26.12.2026: it played the old one, however
        often the figure was placed anew, until the chapters were saved once more
        without a change on my.tonies.com). So the figure is written once more
        when all are converted (see _async_save_again).
        """
        async with self._chapters_lock:
            answer = await self.client.async_set_chapters(tonie.household_id, tonie.id, chapters)
        self._save_again_done(tonie.id)
        if any(c.transcoding for c in chapters):
            self.conversions.set_save_again(tonie.id, True)
            self._save_again_later(tonie.id)
        return answer

    @callback
    def _save_again_done(self, tonie_id: str) -> None:
        """Forget that a figure is to be written once more."""
        if (cancel := self._save_again_timers.pop(tonie_id, None)) is not None:
            cancel()
        self._save_again_looks.pop(tonie_id, None)
        self.conversions.set_save_again(tonie_id, False)

    @callback
    def _save_again_later(self, tonie_id: str) -> None:
        """Look in a while whether the figure is converted, to write it once more."""

        @callback
        def _later(_now: datetime) -> None:
            self._save_again_timers.pop(tonie_id, None)
            self.config_entry.async_create_background_task(
                self.hass, self._async_save_again(tonie_id), f"{DOMAIN} save figure again"
            )

        looks, _failures = self._save_again_looks.setdefault(tonie_id, (0, 0))
        self._save_again_timers[tonie_id] = async_call_later(
            self.hass, SAVE_AGAIN_PAUSE if looks < SAVE_AGAIN_QUICK else SAVE_AGAIN_SLOW, _later
        )

    async def _async_save_again(self, tonie_id: str) -> None:
        """Write the chapters of a figure once more, as they are, when the cloud converted all."""
        tonie = self.data.tonies.get(tonie_id)
        if tonie is None or tonie.kind is not TonieKind.CREATIVE:
            self._save_again_done(tonie_id)
            return
        looks, failures = self._save_again_looks.get(tonie_id, (0, 0))
        written = False
        try:
            if tonie_id not in self._album_busy and self.tune_on(tonie_id) is None:
                async with self._chapters_lock:
                    # Read right before: a change made in the app meanwhile stays
                    figure = await self.client.async_creative_tonie(tonie.household_id, tonie_id)
                    if figure is not None and not any(c.transcoding for c in figure.chapters):
                        if figure.chapters:
                            figure = (
                                await self.client.async_set_chapters(
                                    tonie.household_id, tonie_id, list(figure.chapters)
                                )
                                or figure
                            )
                        written = True
                if figure is not None:
                    await self._async_take_creative(tonie, figure)
        except CloudError as err:
            failures += 1
            _LOGGER.debug("%s not saved again: %s", self._figure_name(tonie_id), err)
            if failures >= SAVE_AGAIN_FAILURES:
                _LOGGER.warning(
                    "The chapters of %s could not be saved once more after their conversion; "
                    "a box may keep playing the old ones: %s",
                    self._figure_name(tonie_id),
                    err,
                )
                self._save_again_done(tonie_id)
                return
        if tonie_id in self._save_again_timers:
            # Written anew meanwhile: that write asked for its own look
            return
        if written:
            _LOGGER.info(
                "The chapters of %s are converted and saved once more", self._figure_name(tonie_id)
            )
            self._save_again_done(tonie_id)
            return
        self._save_again_looks[tonie_id] = (looks + 1, failures)
        self._save_again_later(tonie_id)

    async def _async_read_creative(self, tonie: Tonie) -> None:
        """Read a creative figure again; a failure is only logged."""
        try:
            await self._async_take_creative(tonie, None)
        except (CloudError, ChapterError) as err:
            _LOGGER.debug("%s not read again: %s", self._figure_name(tonie.id), err)

    def _read_creative_later(self, tonie: Tonie) -> None:
        """Read a creative figure again in a while, for a change the cloud shows late."""

        @callback
        def _later(_now: datetime) -> None:
            self._fresh_timers.pop(tonie.id, None)
            self.config_entry.async_create_background_task(
                self.hass, self._async_read_creative(tonie), f"{DOMAIN} read figure again"
            )

        # One read per figure: a later upload moves it on
        if (cancel := self._fresh_timers.pop(tonie.id, None)) is not None:
            cancel()
        self._fresh_timers[tonie.id] = async_call_later(self.hass, FRESH_READ_AGAIN, _later)

    async def _async_take_creative(self, before: Tonie, answer: Tonie | None) -> Tonie:
        """Keep what the cloud answered about a creative figure and tell the entities."""
        if answer is None:
            answer = await self.client.async_creative_tonie(before.household_id, before.id)
        if answer is None:
            raise ChapterError("unknown_figure")
        self.data.tonies[answer.id] = answer
        self.async_update_listeners()
        return answer

    # ------------------------------------------------------------ helpers

    def tonie(self, tonie_id: str | None) -> Tonie | None:
        """Return the figure with the ID, if known."""
        if tonie_id is None:
            return None
        return self.data.tonies.get(tonie_id)


def _first_entry(
    hass: HomeAssistant, has: Callable[[CloudState], bool]
) -> StoryboxConfigEntry | None:
    entries: list[StoryboxConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
    for entry in entries:
        data = entry.runtime_data.coordinator.data
        if data is not None and has(data):
            return entry
    return None


def box_owner(hass: HomeAssistant, box_id: str) -> StoryboxConfigEntry | None:
    """Return the account that speaks for a box on the page and counts its listening time.

    Members of one household who each add their own account all see its
    boxes and figures. The oldest loaded entry that has one speaks for it,
    so the page shows it once and its listening time is counted once.
    """
    return _first_entry(hass, lambda data: box_id in data.boxes)


def tonie_owner(hass: HomeAssistant, tonie_id: str) -> StoryboxConfigEntry | None:
    """Return the account that speaks for a figure on the page (see box_owner)."""
    return _first_entry(hass, lambda data: tonie_id in data.tonies)


def setting_supported(box: Box, name: str) -> bool:
    """Return whether a box has a setting: by its generation and its feature flags."""
    if name not in SETTING_FIELDS:
        return False
    if name in LIVE_SETTINGS and not box.live:
        return False
    if name in CLASSIC_SETTINGS and box.live:
        return False
    feature = FEATURE_SETTINGS.get(name)
    return feature is None or feature in box.features


def _clock(seconds: float) -> str:
    """Seconds as h:mm:ss, for a message."""
    whole = round(seconds)
    return f"{whole // 3600}:{whole % 3600 // 60:02d}:{whole % 60:02d}"


def _online_from_rest(box: Box) -> bool | None:
    """Derive whether a box is online from what the REST API says.

    The classic box only leaves a "last seen" timestamp; it counts as online
    while that is recent, and as offline once it is old. Without any
    information the state stays unknown, it is never guessed as off.
    """
    if box.online is not None:
        return box.online
    if box.last_seen is None:
        return None
    return dt_util.utcnow() - box.last_seen <= CLASSIC_ONLINE_WINDOW


def _version_text(version: int | None) -> str:
    return "unknown" if version is None else str(version)


def _details_to_dict(details: TonieDetails) -> dict[str, Any]:
    return {
        "title": details.title,
        "series": details.series,
        "image_url": details.image_url,
        "content_version": details.content_version,
        "chapters": [
            {"id": c.id, "title": c.title, "seconds": c.seconds, "transcoding": c.transcoding}
            for c in details.chapters
        ],
    }


def _details_from_dict(raw: dict[str, Any]) -> TonieDetails:
    raw_chapters = raw.get("chapters")
    chapters = tuple(
        Chapter(
            id=str(c.get("id", "")),
            title=str(c.get("title", "")),
            seconds=c.get("seconds") if isinstance(c.get("seconds"), int | float) else None,
            transcoding=bool(c.get("transcoding")),
        )
        for c in (raw_chapters if isinstance(raw_chapters, list) else [])
        if isinstance(c, dict) and c.get("id")
    )
    return TonieDetails(
        title=raw.get("title") if isinstance(raw.get("title"), str) else None,
        series=raw.get("series") if isinstance(raw.get("series"), str) else None,
        image_url=raw.get("image_url") if isinstance(raw.get("image_url"), str) else None,
        chapters=chapters,
        content_version=version if isinstance(version := raw.get("content_version"), int) else None,
    )

"""Storybox Plus: the Toniebox in Home Assistant, through its cloud.

A config entry is one cloud account. Its boxes become devices with a few
entities; the figures and the listening statistics live on the page.
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util
from homeassistant.util.ssl import client_context

from .albums import (
    CreativeAlbums,
    async_register_image_view,
    async_remove_account_images,
    async_remove_all_images,
)
from .analytics import Analytics, AnalyticsData
from .battery import BatteryStats
from .cloud import Auth, CloudAuthError, CloudClient, CloudError, PushClient, PushEvent, TokenSet
from .const import CONF_REFRESH_TOKEN, CONF_USER_ID, DOMAIN, STORAGE_VERSION
from .conversions import Conversions
from .coordinator import RuntimeData, StoryboxConfigEntry, StoryboxCoordinator
from .export import async_setup_export
from .favourites import FavouriteChapters
from .fetcher import async_setup_fetcher
from .frontend import (
    async_register_card,
    async_register_frontend,
    async_remove_card_resource,
    async_unregister_panel,
)
from .ids import account_identifier, box_of
from .leftovers import async_offer as async_offer_leftovers, withdraw as withdraw_leftovers
from .limits import Limits
from .lists import FigureLists
from .log import DATA_LOG, async_get_log, async_remove_log
from .night import NightModes
from .notices import CloudNotices
from .preferences import Preferences
from .services import async_setup_services
from .shuffle import ShuffleOnSwap
from .upload import async_setup_upload
from .volumes import FigureVolumes
from .websocket import async_register_websocket

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.EVENT,
    Platform.IMAGE,
    Platform.MEDIA_PLAYER,
    Platform.SENSOR,
]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions for automations, whether an account is loaded or not."""
    async_setup_services(hass)
    await async_setup_upload(hass)
    await async_setup_export(hass)
    await async_setup_fetcher(hass)
    return True


def analytics_store(hass: HomeAssistant, entry_id: str) -> Store[AnalyticsData]:
    """Return the store of the listening sums of an entry."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.analytics")


def details_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the store of the chapters learned from the boxes."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.chapters")


def battery_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the store of the battery cycles."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.battery")


def favourites_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the store of the favourite chapters."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.favourites")


def volumes_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the store of the volumes per figure."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.volumes")


def notices_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the store of the cloud's notifications passed on already."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.notices")


def preferences_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the store of the page's settings and the figures looked at for locking."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.settings")


def shuffle_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the store of the figures shuffled on swap and the last figure per box."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.shuffle")


def limits_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the store of the blocked figures and the listening limits."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.limits")


def conversions_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the store of when chapters began converting and the files they came from."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.conversions")


def albums_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the store of the account's creative albums and what they put on its figures."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.albums")


def lists_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the store of the user's lists of figures."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.lists")


def night_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the store of the night modes of the light rings."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.night")


async def async_setup_entry(hass: HomeAssistant, entry: StoryboxConfigEntry) -> bool:
    """Set up one cloud account."""
    # An account set up again keeps the library: the notice of what was left goes
    withdraw_leftovers(hass)
    # The log level comes first, so the setup is logged at it
    log = await async_get_log(hass)
    session = async_get_clientsession(hass)

    @callback
    def _tokens_changed(tokens: TokenSet) -> None:
        """Keep the newest refresh token; the cloud rotates it with every refresh."""
        if entry.data.get(CONF_REFRESH_TOKEN) != tokens.refresh_token:
            hass.config_entries.async_update_entry(
                entry, data={**entry.data, CONF_REFRESH_TOKEN: tokens.refresh_token}
            )

    auth = Auth(session, entry.data[CONF_REFRESH_TOKEN], on_tokens=_tokens_changed)
    try:
        await auth.async_refresh()
    except CloudAuthError as err:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="invalid_auth"
        ) from err
    except CloudError as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            translation_placeholders={"error": str(err)},
        ) from err
    client = CloudClient(session, auth)

    preferences = Preferences(preferences_store(hass, entry.entry_id))
    await preferences.async_load()
    # Counting is a preference of the settings tab; switching it off deletes the sums
    analytics: Analytics | None = None
    if preferences.analytics:
        analytics = Analytics(
            analytics_store(hass, entry.entry_id), dt_util.now, preferences.analytics_days
        )
        await analytics.async_load()
    else:
        await analytics_store(hass, entry.entry_id).async_remove()

    coordinator: StoryboxCoordinator

    @callback
    def _push_event(event: PushEvent) -> None:
        coordinator.handle_push(event)

    @callback
    def _push_connected(connected: bool) -> None:
        coordinator.set_push_connected(connected)

    push = PushClient(
        auth,
        entry.data[CONF_USER_ID],
        ssl_context=client_context(),
        on_event=_push_event,
        on_connected=_push_connected,
    )
    battery_stats = BatteryStats(battery_store(hass, entry.entry_id), dt_util.now)
    await battery_stats.async_load()
    favourites = FavouriteChapters(favourites_store(hass, entry.entry_id))
    await favourites.async_load()
    night_modes = NightModes(night_store(hass, entry.entry_id))
    await night_modes.async_load()
    volumes = FigureVolumes(volumes_store(hass, entry.entry_id))
    await volumes.async_load()
    notices = CloudNotices(notices_store(hass, entry.entry_id))
    await notices.async_load()
    shuffles = ShuffleOnSwap(shuffle_store(hass, entry.entry_id))
    await shuffles.async_load()
    limits = Limits(limits_store(hass, entry.entry_id))
    await limits.async_load()
    lists = FigureLists(lists_store(hass, entry.entry_id))
    await lists.async_load()
    albums = CreativeAlbums(albums_store(hass, entry.entry_id))
    await albums.async_load()
    conversions = Conversions(conversions_store(hass, entry.entry_id), hass)
    await conversions.async_load()
    coordinator = StoryboxCoordinator(
        hass,
        entry,
        client,
        push,
        analytics,
        details_store(hass, entry.entry_id),
        battery_stats,
        favourites,
        night_modes,
        volumes,
        notices,
        preferences,
        shuffles,
        limits,
        albums=albums,
        conversions=conversions,
    )
    await coordinator.async_load_details()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = RuntimeData(
        auth=auth,
        client=client,
        push=push,
        coordinator=coordinator,
        analytics=analytics,
        battery_stats=battery_stats,
        favourites=favourites,
        night_modes=night_modes,
        volumes=volumes,
        notices=notices,
        preferences=preferences,
        shuffles=shuffles,
        limits=limits,
        lists=lists,
        albums=albums,
    )

    @callback
    def _capture(on: bool) -> None:
        """Record the live channel into the log while that is switched on."""
        push.set_capture(coordinator.capture_push if on else None)

    _capture(log.capturing)
    entry.async_on_unload(log.async_listen_capture(_capture))

    await async_register_frontend(hass)
    await async_register_card(hass)
    async_register_image_view(hass)
    async_register_websocket(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async def _run_push() -> None:
        """Keep the push channel open; a refused login asks for a new one."""
        try:
            await push.async_run()
        except CloudAuthError:
            _LOGGER.debug("Push channel: the account needs a new login")
            entry.async_start_reauth(hass)

    entry.async_create_background_task(hass, _run_push(), f"{DOMAIN} push channel")
    return True


async def async_unload_entry(hass: HomeAssistant, entry: StoryboxConfigEntry) -> bool:
    """Unload one cloud account."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    if entry.runtime_data.analytics is not None:
        await entry.runtime_data.analytics.async_save()
    await entry.runtime_data.battery_stats.async_save()
    await entry.runtime_data.volumes.async_save()
    await entry.runtime_data.notices.async_save()
    await entry.runtime_data.preferences.async_save()
    await entry.runtime_data.shuffles.async_save()
    await entry.runtime_data.favourites.async_save()
    await entry.runtime_data.coordinator.conversions.async_save()
    if not any(e for e in hass.config_entries.async_loaded_entries(DOMAIN) if e is not entry):
        async_unregister_panel(hass)
        if (log := hass.data.pop(DATA_LOG, None)) is not None:
            await log.async_close()
    return True


async def async_remove_entry(hass: HomeAssistant, entry: StoryboxConfigEntry) -> None:
    """Forget the sums, the learned chapters, the favourites and lists of a removed account.

    The pictures of its albums go too, unless an album of another account names
    them; with the last account every album picture goes. The log's settings and
    files go with the last account. The library and the
    settings for uploads and the Media Fetcher app stay; a repair issue offers
    to delete them (see leftovers).
    """
    others = [e for e in hass.config_entries.async_entries(DOMAIN) if e.entry_id != entry.entry_id]
    last = not others
    if last:
        await async_remove_log(hass)
        await async_remove_card_resource(hass)
        # No album is left to name a picture, also none of an account removed before
        await async_remove_all_images(hass)
    else:
        # Read before the account's store goes
        await async_remove_account_images(
            hass,
            albums_store(hass, entry.entry_id),
            [albums_store(hass, e.entry_id) for e in others],
        )
    await analytics_store(hass, entry.entry_id).async_remove()
    await details_store(hass, entry.entry_id).async_remove()
    await battery_store(hass, entry.entry_id).async_remove()
    await favourites_store(hass, entry.entry_id).async_remove()
    await night_store(hass, entry.entry_id).async_remove()
    await volumes_store(hass, entry.entry_id).async_remove()
    await notices_store(hass, entry.entry_id).async_remove()
    await preferences_store(hass, entry.entry_id).async_remove()
    await shuffle_store(hass, entry.entry_id).async_remove()
    await limits_store(hass, entry.entry_id).async_remove()
    await lists_store(hass, entry.entry_id).async_remove()
    await albums_store(hass, entry.entry_id).async_remove()
    await conversions_store(hass, entry.entry_id).async_remove()
    if last:
        await async_offer_leftovers(hass)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: StoryboxConfigEntry, device: dr.DeviceEntry
) -> bool:
    """Let the user remove the device of a box the account no longer has, or of a Toniebox 1.

    The integration removes such a device itself after an hour; this is for
    whoever does not want to wait.
    """
    if account_identifier(entry) in device.identifiers:
        return False
    box_state = entry.runtime_data.coordinator.data.boxes.get(
        box_of(entry, device.identifiers) or ""
    )
    return box_state is None or not box_state.box.live

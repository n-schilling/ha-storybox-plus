"""Uploading into the library from other devices: a page and an endpoint outside the panel.

Who may upload is one setting for the whole integration, kept in its own store:

- ``off`` (the default): nobody; the panel keeps its own way in.
- ``users``: every user of Home Assistant, signed in as anywhere else (the
  dashboard card through the frontend, scripts and devices with a long-lived
  access token).
- ``local``: also without signing in, from a private or link-local address of
  the home network that did not come through Home Assistant Cloud. Loopback and
  the Supervisor's network of the apps do not count: a proxy or tunnel there
  (an app, a server on the same machine) would pass on requests from anywhere.
  A request without signing in must carry the header ``X-Storybox-Upload``,
  which a form of a foreign web page cannot send, and name Home Assistant by
  an IP address, ``homeassistant.local`` or the host of its internal URL, so a
  foreign name pointed at it (DNS rebinding) does not count.

An upload only ever lands in the library; nothing reaches a figure until
somebody adds it on the page.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable
from http import HTTPStatus
from ipaddress import ip_address, ip_network
import logging
from pathlib import Path
from typing import Any

from aiohttp import BodyPartReader, web
import yarl

from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.components.http.const import KEY_HASS_USER
from homeassistant.core import HomeAssistant
from homeassistant.helpers.network import is_cloud_connection
from homeassistant.helpers.storage import Store
from homeassistant.util.hass_dict import HassKey
from homeassistant.util.network import is_link_local, is_private
from homeassistant.util.ulid import ulid_hex

from . import collection
from .const import AUDIO_TYPES, DOMAIN, MEDIA_MAX_BYTES

_LOGGER = logging.getLogger(__name__)

URL = f"/api/{DOMAIN}/upload"
ACCESS_OFF = "off"
ACCESS_USERS = "users"
ACCESS_LOCAL = "local"
ACCESSES = (ACCESS_OFF, ACCESS_USERS, ACCESS_LOCAL)
# A request without signing in must carry it; a form of another web page cannot
HEADER = "X-Storybox-Upload"
# Fired for every file that came in this way: name, title, by (a user's name or an address)
EVENT_ADDED = f"{DOMAIN}_collection_added"
# The Supervisor's network of the apps: a proxy or tunnel app sends from there
SUPERVISOR_NETWORK = ip_network("172.30.32.0/23")
# The names of Home Assistant itself, besides an IP address and its internal URL's host
OWN_HOSTS = ("homeassistant.local", "homeassistant")
# The longest title field read, in bytes; the title is cut further anyway
TITLE_READ_MAX = 4096
# How long a request may send nothing before it counts as stalled (seconds)
STALL_SECONDS = 60
# How long one upload may take in all: 200 MB at under 0.25 MB/s (seconds)
UPLOAD_SECONDS = 15 * 60
# Uploads at the same time; one more is refused as busy instead of waiting
UPLOADS_AT_ONCE = 3
# Room for the parts around the file in a request's declared length
FORM_OVERHEAD = 64 * 1024
PAGE = Path(__file__).parent / "pages" / "upload.html"

DATA_UPLOAD: HassKey[UploadSettings] = HassKey(f"{DOMAIN}_upload")


class UploadSettings:
    """Who may upload; kept across restarts."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Start with uploading off."""
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.upload")
        self.access = ACCESS_OFF

    async def async_load(self) -> None:
        """Read the setting; an unknown value counts as off."""
        data = await self._store.async_load() or {}
        access = data.get("access")
        self.access = access if access in ACCESSES else ACCESS_OFF

    async def async_set(self, access: str) -> None:
        """Change who may upload."""
        if access not in ACCESSES:
            raise ValueError(access)
        if access != self.access:
            _LOGGER.info("Uploading into the library from other devices: %s", access)
        self.access = access
        await self._store.async_save({"access": access})


async def async_setup_upload(hass: HomeAssistant) -> None:
    """Load the setting and register the page and endpoint, once per run of Home Assistant."""
    if DATA_UPLOAD in hass.data:
        return
    settings = hass.data[DATA_UPLOAD] = UploadSettings(hass)
    await settings.async_load()
    if left := await hass.async_add_executor_job(
        collection.remove_partial, collection.folder(hass)
    ):
        _LOGGER.info("Removed %s unfinished uploads from the library", left)
    hass.http.register_view(UploadView())


def who(hass: HomeAssistant, request: web.Request, access: str) -> str | None:
    """Name who uploads (a user, or an address of the home network), or None if not allowed."""
    if access == ACCESS_OFF:
        return None
    user = request.get(KEY_HASS_USER)
    if user is not None and user.is_active:
        return str(user.name or user.id)
    if access != ACCESS_LOCAL or HEADER not in request.headers or is_cloud_connection(hass):
        return None
    if not _own_host(hass, request.host):
        return None
    try:
        address = ip_address(_remote(request) or "")
    except ValueError:
        return None
    home = (is_private(address) or is_link_local(address)) and not address.is_loopback
    return str(address) if home and address not in SUPERVISOR_NETWORK else None


def _remote(request: web.Request) -> str | None:
    """The sender's address, as Home Assistant took it from a trusted proxy or the connection."""
    return request.remote


def _own_host(hass: HomeAssistant, host: str) -> bool:
    """Whether a request names Home Assistant itself: an IP address or one of its own names."""
    try:
        name = (yarl.URL(f"//{host}").host or "").rstrip(".").lower()
    except ValueError:
        return False
    try:
        ip_address(name)
    except ValueError:
        pass
    else:
        return True
    internal = hass.config.internal_url
    own = {*OWN_HOSTS, (yarl.URL(internal).host or "").lower() if internal else ""}
    return name in own - {""}


def _refuse(code: str, status: HTTPStatus) -> web.Response:
    return web.json_response({"code": code}, status=status)


class UploadView(HomeAssistantView):
    """The upload page and the endpoint it posts to.

    Signing in is checked here, not by Home Assistant: without it the request
    would never reach the check for the home network.
    """

    url = URL
    name = f"api:{DOMAIN}:upload"
    requires_auth = False

    def __init__(self) -> None:
        """No upload yet; the page is read on its first request."""
        self._running = 0
        self._page: str | None = None

    async def get(self, request: web.Request) -> web.StreamResponse:
        """Serve the page while devices of the home network may upload without signing in.

        Otherwise nobody could use it: signed-in users upload through the card,
        scripts and devices post with a token, so the address has no page.
        """
        hass = request.app[KEY_HASS]
        if hass.data[DATA_UPLOAD].access != ACCESS_LOCAL:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        if self._page is None:
            self._page = await hass.async_add_executor_job(PAGE.read_text, "utf-8")
        return web.Response(
            text=self._page,
            content_type="text/html",
            headers={
                "Cache-Control": "no-store",
                "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; "
                "style-src 'unsafe-inline'; connect-src 'self'; form-action 'none'; "
                "frame-ancestors 'self'",
            },
        )

    async def post(self, request: web.Request) -> web.Response:
        """Take one audio file (field ``file``, optionally ``title`` before it) into the library."""
        hass = request.app[KEY_HASS]
        access = hass.data[DATA_UPLOAD].access
        if access == ACCESS_OFF:
            return _refuse("off", HTTPStatus.NOT_FOUND)
        if (by := who(hass, request, access)) is None:
            _LOGGER.warning("An upload into the library from %s was refused", request.remote)
            return _refuse("not_allowed", HTTPStatus.FORBIDDEN)
        # A file that is too large is refused before it is sent, so the sender reads why
        if (request.content_length or 0) > MEDIA_MAX_BYTES + FORM_OVERHEAD:
            return _refuse("too_large", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        # A slow sender holds nothing the others wait for: a few run side by side, each
        # with a deadline, and the library's own lock covers only the final move
        if self._running >= UPLOADS_AT_ONCE:
            return _refuse("busy", HTTPStatus.SERVICE_UNAVAILABLE)
        self._running += 1
        try:
            return await self._guarded(hass, request, by)
        finally:
            self._running -= 1

    async def _guarded(self, hass: HomeAssistant, request: web.Request, by: str) -> web.Response:
        """Check the disk, then take the upload within its deadline."""
        try:
            await hass.async_add_executor_job(
                collection.check_space,
                collection.folder(hass),
                request.content_length or MEDIA_MAX_BYTES,
            )
        except collection.CollectionError as err:
            return _refuse(err.code, HTTPStatus.INSUFFICIENT_STORAGE)
        except OSError as err:
            _LOGGER.warning("The library folder cannot be written: %s", err)
            return _refuse("write_failed", HTTPStatus.INTERNAL_SERVER_ERROR)
        try:
            async with asyncio.timeout(UPLOAD_SECONDS):
                return await self._take(hass, request, by)
        except TimeoutError:
            _LOGGER.warning("An upload into the library from %s stalled", by)
            return _refuse("stalled", HTTPStatus.REQUEST_TIMEOUT)

    async def _take(self, hass: HomeAssistant, request: web.Request, by: str) -> web.Response:
        try:
            reader = await request.multipart()
        except AssertionError, ValueError, KeyError:
            return _refuse("no_file", HTTPStatus.BAD_REQUEST)
        title: str | None = None
        while (part := await _stalls(reader.next())) is not None:
            if not isinstance(part, BodyPartReader):
                continue
            if part.name == "title":
                raw = await _stalls(part.read_chunk(TITLE_READ_MAX))
                if not part.at_eof():
                    return _refuse("no_file", HTTPStatus.BAD_REQUEST)
                title = raw.decode(errors="replace").strip() or None
            elif part.name == "file" and part.filename:
                return await self._receive(hass, part, part.filename, title, by)
        return _refuse("no_file", HTTPStatus.BAD_REQUEST)

    async def _receive(
        self,
        hass: HomeAssistant,
        part: BodyPartReader,
        filename: str,
        title: str | None,
        by: str,
    ) -> web.Response:
        suffix = Path(filename).suffix.lower()
        if suffix not in AUDIO_TYPES:
            return _refuse("not_audio", HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
        base = collection.folder(hass)
        # Hidden while it arrives, so the library does not show half a file
        partial = base / f".upload-{ulid_hex()}{suffix}"
        try:
            handle = await hass.async_add_executor_job(_open, partial)
        except OSError as err:
            _LOGGER.warning("The library folder cannot be written: %s", err)
            return _refuse("write_failed", HTTPStatus.INTERNAL_SERVER_ERROR)
        size = 0
        try:
            while chunk := await _stalls(part.read_chunk(1024 * 1024)):
                size += len(chunk)
                if size > MEDIA_MAX_BYTES:
                    return _refuse("too_large", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
                await hass.async_add_executor_job(handle.write, chunk)
            await hass.async_add_executor_job(handle.close)
            item = await hass.async_add_executor_job(
                collection.add_file, base, partial, title or Path(filename).stem
            )
        except collection.CollectionError as err:
            return _refuse(err.code, HTTPStatus.BAD_REQUEST)
        except OSError as err:
            _LOGGER.warning("An upload into the library could not be written: %s", err)
            return _refuse("write_failed", HTTPStatus.INTERNAL_SERVER_ERROR)
        finally:
            await hass.async_add_executor_job(_drop, handle, partial)
        _LOGGER.info("%s uploaded %r into the library", by, item.name)
        hass.bus.async_fire(EVENT_ADDED, {"name": item.name, "title": item.title, "by": by})
        return web.json_response(collection.item_dict(item), status=HTTPStatus.CREATED)


async def _stalls[T](step: Awaitable[T]) -> T:
    """Wait for one step of a request; one that sends nothing for a minute raises TimeoutError."""
    async with asyncio.timeout(STALL_SECONDS):
        return await step


def _open(path: Path) -> Any:
    path.parent.mkdir(parents=True, exist_ok=True)
    return path.open("wb")


def _drop(handle: Any, path: Path) -> None:
    """Close the file and remove what is left of it: nothing, once it went into the library."""
    handle.close()
    path.unlink(missing_ok=True)

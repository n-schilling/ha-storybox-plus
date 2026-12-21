"""Saving a file of the library in another audio format, converted by Home Assistant's ffmpeg.

The page asks for a file in a format; the file is converted into a folder of
the system's temporary files and the page is given a signed address to fetch it
from, valid for a few minutes. The converted file is deleted after that time, so
nothing of it reaches the media folder or a backup. One conversion runs at a
time; asking again for the same file in the same format while it is still there
hands out the same file.

ffmpeg reads only the library file itself (``-protocol_whitelist file``) and
takes its first audio stream; pictures and other streams are left out. The
title of the library entry becomes the title of the new file.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from http import HTTPStatus
import logging
from pathlib import Path
import shutil
import tempfile
import time
from urllib.parse import quote

from aiohttp import web

from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.components.http.auth import async_sign_path
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.util.hass_dict import HassKey
from homeassistant.util.ulid import ulid_hex

from . import collection
from .const import AUDIO_TYPES, DOMAIN

_LOGGER = logging.getLogger(__name__)

URL = f"/api/{DOMAIN}/export"
# How long a converted file and its address stay (seconds)
KEEP_SECONDS = 10 * 60
# Longest a conversion may take before it is given up (seconds)
CONVERT_SECONDS = 15 * 60
# The formats offered, by their ending: what ffmpeg is told to make
FORMATS: dict[str, tuple[str, ...]] = {
    "mp3": ("-c:a", "libmp3lame", "-q:a", "2"),
    "m4a": ("-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"),
    "opus": ("-c:a", "libopus", "-b:a", "128k"),
    "flac": ("-c:a", "flac"),
    "wav": ("-c:a", "pcm_s16le"),
}
# Formats without loss may grow a compressed file about tenfold
_GROWTH = {"flac": 8, "wav": 12}

DATA_EXPORT: HassKey[Exports] = HassKey(f"{DOMAIN}_export")


@dataclass(frozen=True)
class Export:
    """A converted file waiting to be fetched."""

    token: str
    path: Path
    name: str  # The name the browser saves it under
    content_type: str


def _base() -> Path:
    return Path(tempfile.gettempdir()) / f"{DOMAIN}-export"


def _clear(base: Path) -> None:
    """Delete what an earlier run left behind (blocking)."""
    shutil.rmtree(base, ignore_errors=True)


def file_name(title: str, fmt: str) -> str:
    """Name the saved file after its title, without characters a file system refuses."""
    clean = "".join("_" if c in '\\/:*?"<>|' or ord(c) < 32 else c for c in title).strip()
    return f"{clean or 'audio'}.{fmt}"


def ffmpeg_command(binary: str, source: Path, target: Path, fmt: str, title: str) -> list[str]:
    """Return how ffmpeg converts a library file into the format."""
    return [
        binary,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-protocol_whitelist",
        "file",
        "-i",
        str(source),
        "-map",
        "0:a:0",
        "-map_metadata",
        "0",
        "-metadata",
        f"title={title}",
        *FORMATS[fmt],
        "-y",
        str(target),
    ]


class Exports:
    """The converted files of this run and the one conversion that may run."""

    def __init__(self, hass: HomeAssistant) -> None:
        """No files yet."""
        self._hass = hass
        self._lock = asyncio.Lock()
        self._files: dict[str, Export] = {}
        # The same file in the same format, by entry, format and the file's size
        self._done: dict[tuple[str, str, int], str] = {}
        self.base = _base()

    def binary(self) -> str | None:
        """Home Assistant's ffmpeg: as its ffmpeg integration names it, else from the path."""
        manager = self._hass.data.get("ffmpeg")
        name = getattr(manager, "binary", None) or "ffmpeg"
        return shutil.which(name)

    def get(self, token: str) -> Export | None:
        """Return a converted file that is still there."""
        return self._files.get(token)

    async def async_convert(self, item_id: str, fmt: str) -> Export:
        """Convert a file of the library into the format; raises CollectionError."""
        library = self._hass.data[collection.DATA_COLLECTION]
        await library.async_items()
        item = library.item(item_id)
        if item is None:
            raise collection.CollectionError("unknown_item")
        if fmt not in FORMATS:
            raise collection.CollectionError("unknown_format")
        async with self._lock:
            key = (item.id, fmt, item.size)
            if (token := self._done.get(key)) and (known := self._files.get(token)):
                return known
            if (binary := await self._hass.async_add_executor_job(self.binary)) is None:
                raise collection.CollectionError("no_ffmpeg")
            await self._hass.async_add_executor_job(
                collection.check_space, self.base, item.size * _GROWTH.get(fmt, 2)
            )
            token = ulid_hex()
            target = self.base / f"{token}.{fmt}"
            export = Export(
                token, target, file_name(item.title, fmt), AUDIO_TYPES.get(f".{fmt}", "audio/mpeg")
            )
            started = time.monotonic()
            await self._async_run(
                ffmpeg_command(binary, library.base / item.file, target, fmt, item.title), target
            )
            _LOGGER.info(
                "Converted %r into %s in %.1f s", item.title, fmt, time.monotonic() - started
            )
            self._files[token] = export
            self._done[key] = token
            async_call_later(self._hass, KEEP_SECONDS, self._forget(token, key))
            return export

    async def _async_run(self, command: list[str], target: Path) -> None:
        """Run ffmpeg; a failure or a stall deletes what it made."""
        process = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            async with asyncio.timeout(CONVERT_SECONDS):
                _, err = await process.communicate()
        except TimeoutError:
            process.kill()
            await process.wait()
            await self._hass.async_add_executor_job(target.unlink, True)
            raise collection.CollectionError("convert_failed") from None
        except asyncio.CancelledError:
            process.kill()
            await process.wait()
            await self._hass.async_add_executor_job(target.unlink, True)
            raise
        if process.returncode != 0:
            _LOGGER.warning(
                "ffmpeg could not convert %s: %s",
                command[command.index("-i") + 1],
                err.decode(errors="replace").strip()[-500:],
            )
            await self._hass.async_add_executor_job(target.unlink, True)
            raise collection.CollectionError("convert_failed")

    def _forget(self, token: str, key: tuple[str, str, int]) -> Callable[[datetime], None]:
        @callback
        def forget(_now: datetime) -> None:
            if (export := self._files.pop(token, None)) is None:
                return
            if self._done.get(key) == token:
                del self._done[key]
            self._hass.async_add_executor_job(export.path.unlink, True)

        return forget

    def signed_url(self, export: Export) -> str:
        """The address the page fetches the file from, signed for as long as it is kept."""
        return async_sign_path(self._hass, f"{URL}/{export.token}", timedelta(seconds=KEEP_SECONDS))


async def async_setup_export(hass: HomeAssistant) -> None:
    """Clear files left from an earlier run and register the address, once per run."""
    if DATA_EXPORT in hass.data:
        return
    exports = hass.data[DATA_EXPORT] = Exports(hass)
    await hass.async_add_executor_job(_clear, exports.base)
    hass.http.register_view(ExportView())


class ExportView(HomeAssistantView):
    """Hands out a converted file to the signed address the page was given."""

    url = URL + "/{token}"
    name = f"api:{DOMAIN}:export"
    requires_auth = True

    async def get(self, request: web.Request, token: str) -> web.StreamResponse:
        """Send the file to save, under the title of its library entry."""
        exports = request.app[KEY_HASS].data[DATA_EXPORT]
        if (export := exports.get(token)) is None:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        return web.FileResponse(
            export.path,
            headers={
                "Content-Type": export.content_type,
                "Content-Disposition": _disposition(export.name),
                "Cache-Control": "no-store",
            },
        )


def _disposition(name: str) -> str:
    """An attachment header with the name in plain ASCII and in full (RFC 6266)."""
    plain = name.encode("ascii", "replace").decode().replace('"', "_").replace("?", "_")
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name)}"

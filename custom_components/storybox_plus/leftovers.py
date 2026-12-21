"""What stays when the last account is removed, and how to let it go.

Removing a config entry deletes that account's stores. The library is not an
account's: its files lie in the local media (``Storybox Plus``), its store
beside them, and who may upload from other devices and the address of the
Media Fetcher app are kept for the integration as a whole. All of that stays
when the last account goes, so setting it up again finds the library as it
was; nothing is deleted without being asked.

When something is left, a repair issue says so and offers to keep it (the
default) or to delete it. Home Assistant offers the fix of a repair issue only
while the integration is loaded, which an integration without a config entry
is only until the next restart; after it, the fix would be a bare confirmation
that deletes nothing. So the issue is not persistent: a restart takes it away
and leaves the data as it is. Setting an account up again takes it away too.

Deleting touches only the integration's own files: the files of the library's
entries, the album pictures and the uploads waiting for their conversion in
the hidden folders the integration made, and unfinished uploads. Anything else
in the folder stays, and the folder goes only when it is empty then.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
import logging
from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from . import collection
from .albums import IMAGE_FOLDER, IMAGE_NAME
from .const import DOMAIN
from .conversions import KEPT_FOLDER
from .fetcher import DATA_FETCHER
from .upload import ACCESS_OFF, DATA_UPLOAD

_LOGGER = logging.getLogger(__name__)

ISSUE_ID = "leftover_data"
_MB = 1024 * 1024


@dataclass(frozen=True, slots=True)
class Leftovers:
    """The integration's own files and settings that outlive its accounts."""

    folder: Path
    # The files of the library's entries
    files: tuple[Path, ...]
    # Album pictures, uploads waiting for their conversion, unfinished uploads
    other: tuple[Path, ...]
    size: int
    # Whether uploading from other devices is open, whether the app's address is set
    upload: bool
    fetcher: bool

    @property
    def empty(self) -> bool:
        """Whether nothing is left that anybody could want to delete."""
        return not (self.files or self.other or self.upload or self.fetcher)

    @property
    def placeholders(self) -> dict[str, str]:
        """What the texts of the issue name: the folder, how many files, how large."""
        size = -(-self.size // _MB)  # Whole MB, rounded up
        return {
            "folder": str(self.folder),
            "files": str(len(self.files)),
            "other": str(len(self.other)),
            "size": str(size),
        }


def _own_files(base: Path, names: set[str]) -> tuple[list[Path], list[Path], int]:
    """The files of the entries and the integration's other files in the folder (blocking)."""
    files = [base / name for name in sorted(names) if (base / name).is_file()]
    other: list[Path] = []
    if base.is_dir():
        other += [p for p in base.glob(f"{collection.PARTIAL}*") if p.is_file()]
        if (pictures := base / IMAGE_FOLDER).is_dir():
            other += [p for p in pictures.iterdir() if p.is_file() and IMAGE_NAME.match(p.name)]
        if (kept := base / KEPT_FOLDER).is_dir():
            # The integration's own folder: every file in it is an upload it keeps
            other += [p for p in kept.iterdir() if p.is_file()]
    size = sum(p.stat().st_size for p in [*files, *other])
    return files, sorted(other), size


def _delete(found: Leftovers) -> None:
    """Delete the files found and the folders they leave empty (blocking)."""
    for path in (*found.files, *found.other):
        path.unlink(missing_ok=True)
    for folder in (found.folder / IMAGE_FOLDER, found.folder / KEPT_FOLDER, found.folder):
        # Not there, or something else lies in it
        with contextlib.suppress(OSError):
            folder.rmdir()


async def async_find(hass: HomeAssistant) -> Leftovers:
    """Look at what the library and the integration's settings still hold."""
    library = await collection.async_setup_collection(hass)
    files, other, size = await hass.async_add_executor_job(
        _own_files, library.base, library.files()
    )
    upload = hass.data.get(DATA_UPLOAD)
    fetcher = hass.data.get(DATA_FETCHER)
    return Leftovers(
        folder=library.base,
        files=tuple(files),
        other=tuple(other),
        size=size,
        upload=upload is not None and upload.access != ACCESS_OFF,
        fetcher=fetcher is not None and fetcher.url is not None,
    )


async def async_offer(hass: HomeAssistant) -> None:
    """After the last account went: tell what is left and offer to delete it."""
    found = await async_find(hass)
    if found.empty:
        withdraw(hass)
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        ISSUE_ID,
        is_fixable=True,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=ISSUE_ID,
        translation_placeholders=found.placeholders,
    )


def withdraw(hass: HomeAssistant) -> None:
    """Take the issue away: an account is set up again, or nothing is left."""
    ir.async_delete_issue(hass, DOMAIN, ISSUE_ID)


async def async_delete(hass: HomeAssistant) -> Leftovers:
    """Delete the integration's own files of the library and forget its settings."""
    found = await async_find(hass)
    await hass.async_add_executor_job(_delete, found)
    await (await collection.async_setup_collection(hass)).async_forget()
    if (upload := hass.data.get(DATA_UPLOAD)) is not None:
        await upload.async_forget()
    if (fetcher := hass.data.get(DATA_FETCHER)) is not None:
        await fetcher.async_forget()
    _LOGGER.info(
        "Deleted the library (%s files, %s other files) and the settings for uploads "
        "and the Media Fetcher app",
        len(found.files),
        len(found.other),
    )
    return found

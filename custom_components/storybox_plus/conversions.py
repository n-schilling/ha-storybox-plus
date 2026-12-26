"""Conversions of chapters the cloud does not finish, and where their files can be had again.

The cloud converts every chapter uploaded to a creative figure; that takes
seconds to a minute or two. Now and then it takes an upload, answers as
usual and never converts it: the chapter stays at 0:00, marked as converting,
without an error (seen 07.12.2026, still so three days later). Nothing in the
cloud ends that; only uploading the file again does.

The cloud tells no time with a chapter, so the integration notes when it first
saw each chapter converting, in the store, so a restart does not start the
count again. A chapter converting for longer than STUCK_AFTER counts as stuck;
the event entity says so once per chapter, also across a restart.

Uploading again needs the file. The library keeps it for chapters of a
creative album (the placement names it) and for chapters added from the
library, whose file is noted here when they are added. Every other upload (a
file from the page or an action, a link, a spoken text) is kept in a hidden
folder of the library until the cloud has converted its chapter, and deleted
then; a backup of the media folder may hold such a file for that while.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_hex

from . import collection
from .cloud import Tonie, TonieKind

_LOGGER = logging.getLogger(__name__)

# How long a chapter may convert before it counts as stuck; the cloud needs a minute or two
STUCK_AFTER = timedelta(minutes=30)
# Where uploads wait inside the library's folder until their chapter is converted
KEPT_FOLDER = ".converting"


@dataclass(frozen=True, slots=True)
class Kept:
    """An upload kept until its chapter is converted: the file here, its name, its type."""

    file: str
    original: str
    content_type: str


class Conversions:
    """Since when the chapters of an account's creative figures convert, and their files."""

    def __init__(
        self, store: Store[dict[str, Any]] | None, hass: HomeAssistant | None = None
    ) -> None:
        """Start empty; async_load reads the store (none: kept in memory only).

        Without Home Assistant no upload is kept.
        """
        self._store = store
        self._hass = hass
        # chapter_id -> when it was first seen converting
        self._since: dict[str, datetime] = {}
        # Stuck chapters the event entity told about already
        self._told: set[str] = set()
        # chapter_id -> the library file it was uploaded from
        self._origins: dict[str, str] = {}
        # chapter_id -> the upload kept until it is converted
        self._kept: dict[str, Kept] = {}
        # Figures whose chapters are to be written once more when they are converted
        self._save_again: set[str] = set()

    def _folder(self) -> Path | None:
        return collection.folder(self._hass) / KEPT_FOLDER if self._hass is not None else None

    async def async_load(self) -> None:
        """Read the store, what does not fit left out; delete kept files nothing names."""
        raw = await self._store.async_load() if self._store is not None else None
        if isinstance(raw, dict):
            since = raw.get("since")
            for chapter_id, at in since.items() if isinstance(since, dict) else ():
                if isinstance(at, str) and (parsed := dt_util.parse_datetime(at)) is not None:
                    self._since[str(chapter_id)] = parsed
            told = raw.get("told")
            self._told = (
                {str(c) for c in told if str(c) in self._since} if isinstance(told, list) else set()
            )
            origins = raw.get("origins")
            for chapter_id, item_id in origins.items() if isinstance(origins, dict) else ():
                if isinstance(item_id, str):
                    self._origins[str(chapter_id)] = item_id
            kept = raw.get("kept")
            for chapter_id, item in kept.items() if isinstance(kept, dict) else ():
                if isinstance(item, dict) and all(
                    isinstance(item.get(k), str) for k in ("file", "original", "content_type")
                ):
                    self._kept[str(chapter_id)] = Kept(
                        item["file"], item["original"], item["content_type"]
                    )
            again = raw.get("save_again")
            if isinstance(again, list):
                self._save_again = {t for t in again if isinstance(t, str)}
        if (folder := self._folder()) is not None and self._hass is not None:
            names = {k.file for k in self._kept.values()}
            await self._hass.async_add_executor_job(_tidy, folder, names)

    # ------------------------------------------------------------ following

    def note(self, tonies: Iterable[Tonie], now: datetime | None = None) -> None:
        """Take the creative figures as the cloud shows them now.

        A chapter converting is noted the first time it is seen so; one that
        converts no more is forgotten, its kept upload deleted, and so is the
        library file of a chapter no figure has any longer.
        """
        now = now or dt_util.utcnow()
        converting: set[str] = set()
        present: set[str] = set()
        for tonie in tonies:
            if tonie.kind is not TonieKind.CREATIVE:
                continue
            for chapter in tonie.chapters:
                present.add(chapter.id)
                if chapter.transcoding:
                    converting.add(chapter.id)
        since = {c: self._since.get(c, now) for c in converting}
        told = self._told & converting
        origins = {c: i for c, i in self._origins.items() if c in present}
        done = [k for c, k in self._kept.items() if c not in converting]
        if since == self._since and told == self._told and origins == self._origins and not done:
            return
        self._since, self._told, self._origins = since, told, origins
        self._kept = {c: k for c, k in self._kept.items() if c in converting}
        if done:
            self._delete(done)
        self._save()

    def stuck(self, chapter_id: str, now: datetime | None = None) -> bool:
        """Whether the chapter converts for longer than it should."""
        since = self._since.get(chapter_id)
        return since is not None and (now or dt_util.utcnow()) - since >= STUCK_AFTER

    def since(self, chapter_id: str) -> datetime | None:
        """Since when the chapter converts, as far as the integration saw."""
        return self._since.get(chapter_id)

    def untold(self, chapter_ids: Iterable[str]) -> list[str]:
        """The stuck chapters among these the event entity has not told about; now told."""
        new = [c for c in chapter_ids if c in self._since and c not in self._told]
        if new:
            self._told.update(new)
            self._save()
        return new

    @property
    def save_again(self) -> set[str]:
        """The figures whose chapters are to be written once more when they are converted."""
        return set(self._save_again)

    def set_save_again(self, tonie_id: str, wanted: bool) -> None:
        """Note that a figure is to be written once more, or that it was."""
        if (tonie_id in self._save_again) is wanted:
            return
        self._save_again ^= {tonie_id}
        self._save()

    # ------------------------------------------------------------ files

    def origin(self, chapter_id: str) -> str | None:
        """The library file a chapter was added from, if it was."""
        return self._origins.get(chapter_id)

    def set_origin(self, chapter_id: str, item_id: str | None) -> None:
        """Note the library file a chapter came from, or forget it (None)."""
        if item_id is None:
            if self._origins.pop(chapter_id, None) is None:
                return
        elif self._origins.get(chapter_id) == item_id:
            return
        else:
            self._origins[chapter_id] = item_id
        self._save()

    def kept(self, chapter_id: str) -> bool:
        """Whether the upload of a chapter is kept until it is converted."""
        return chapter_id in self._kept

    async def async_keep(
        self, chapter_id: str, data: bytes, original: str, content_type: str
    ) -> None:
        """Keep the upload of a chapter that is converting; a failure only loses the copy."""
        folder = self._folder()
        if folder is None or self._hass is None:
            return
        kept = Kept(f"{ulid_hex()}{Path(original).suffix.lower()}", original, content_type)
        try:
            await self._hass.async_add_executor_job(_write, folder / kept.file, data)
        except OSError as err:
            _LOGGER.warning("The upload %r is not kept until converted: %s", original, err)
            return
        self._kept[chapter_id] = kept
        self._save()

    async def async_read_kept(self, chapter_id: str) -> tuple[bytes, Kept] | None:
        """The kept upload of a chapter, if it is there."""
        kept = self._kept.get(chapter_id)
        folder = self._folder()
        if kept is None or folder is None or self._hass is None:
            return None
        try:
            data = await self._hass.async_add_executor_job((folder / kept.file).read_bytes)
        except OSError as err:
            _LOGGER.warning("The kept upload %r cannot be read: %s", kept.original, err)
            return None
        return data, kept

    def replaced(self, old_id: str, new_id: str) -> None:
        """A chapter was uploaded again as another: its files now belong to the new one."""
        self._since.pop(old_id, None)
        self._told.discard(old_id)
        if (item_id := self._origins.pop(old_id, None)) is not None:
            self._origins[new_id] = item_id
        if (kept := self._kept.pop(old_id, None)) is not None:
            self._kept[new_id] = kept
        self._save()

    def _delete(self, kept: list[Kept]) -> None:
        if (folder := self._folder()) is None or self._hass is None:
            return
        paths = [folder / k.file for k in kept]
        self._hass.async_add_executor_job(_remove, paths)

    # ------------------------------------------------------------ store

    def _save(self) -> None:
        if self._store is not None:
            self._store.async_delay_save(self._data, 2)

    async def async_save(self) -> None:
        """Write everything now."""
        if self._store is not None:
            await self._store.async_save(self._data())

    def _data(self) -> dict[str, Any]:
        return {
            "since": {c: at.isoformat() for c, at in sorted(self._since.items())},
            "told": sorted(self._told),
            "origins": dict(sorted(self._origins.items())),
            "kept": {
                c: {"file": k.file, "original": k.original, "content_type": k.content_type}
                for c, k in sorted(self._kept.items())
            },
            "save_again": sorted(self._save_again),
        }


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _remove(paths: list[Path]) -> None:
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError as err:
            _LOGGER.warning("A kept upload could not be deleted: %s", err)


def _tidy(folder: Path, names: set[str]) -> None:
    """Delete the kept files nothing names any more (a crash between writing and saving)."""
    if not folder.is_dir():
        return
    for path in folder.iterdir():
        if path.is_file() and path.name not in names:
            path.unlink(missing_ok=True)

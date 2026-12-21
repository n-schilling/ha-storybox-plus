"""The library: own audio files kept in Home Assistant, ready to go onto creative figures.

The files lie in a folder of Home Assistant's local media (``Storybox Plus``),
each under an ID of its own and its ending (``01jd….mp3``), so the media browser
shows them, the action ``add_chapter`` can pick them, and a backup with the media
folder keeps them. What a file is, its title, the name it came with, when and
from whom, is kept in a store beside it; a title is free text, two entries may
share one, and renaming changes only the store.

The folder is read again whenever the library is listed: an entry whose file is
gone is dropped, and an audio file put there by other means (the media browser,
a network share) is taken in under an ID of its own, titled after its name.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from datetime import UTC, datetime
import logging
import mimetypes
from pathlib import Path
import shutil
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey
from homeassistant.util.ulid import ulid_hex

from .const import AUDIO_TYPES, DOMAIN

_LOGGER = logging.getLogger(__name__)

# The folder inside the local media
FOLDER = "Storybox Plus"
# Longest title kept
TITLE_MAX = 120
# What the disk keeps free: a file that would leave less is refused
FREE_MIN_BYTES = 1024 * 1024 * 1024
# A file on its way in: hidden, so a listing does not take half a file
PARTIAL = ".upload-"
# What the page is told when a library change is refused
_MESSAGES = {
    "unknown_item": "The library has no such file",
    "unknown_file": "The uploaded file is not there any more",
    "not_audio": "The cloud takes only the audio formats my.tonies.com lists",
    "empty_file": "The uploaded file is empty",
    "no_space": "Home Assistant's disk is almost full",
    "unknown_format": "The file cannot be saved in this format",
    "no_ffmpeg": "Home Assistant has no ffmpeg to convert the file with",
    "convert_failed": "ffmpeg could not convert the file",
}

DATA_COLLECTION: HassKey[Collection] = HassKey(f"{DOMAIN}_collection")


class CollectionError(Exception):
    """A library change that cannot be done; the code names why, the message says it."""

    def __init__(self, code: str) -> None:
        """Keep the code and its message."""
        super().__init__(code)
        self.code = code
        self.message = _MESSAGES[code]


@dataclass(frozen=True)
class Item:
    """One audio file of the library."""

    id: str
    suffix: str  # The file's ending, lower case with its dot
    title: str
    original: str  # The name the file came with
    size: int
    added: datetime
    by: str | None  # Who uploaded it from another device: a user's name or an address

    @property
    def file(self) -> str:
        """The file's name in the folder."""
        return f"{self.id}{self.suffix}"


def folder(hass: HomeAssistant) -> Path:
    """Return the library's folder in the local media (it may not exist yet)."""
    media = hass.config.media_dirs.get("local") or hass.config.path("media")
    return Path(media) / FOLDER


def media_id(file: str) -> str:
    """Return the media source address of a library file, as the action add_chapter takes it."""
    return f"media-source://media_source/local/{FOLDER}/{file}"


def clean_title(title: str) -> str:
    """Make a title one line of at most 120 characters; an empty one becomes "Audio"."""
    return " ".join(title.split())[:TITLE_MAX].rstrip() or "Audio"


def check_space(base: Path, size: int) -> None:
    """Refuse a file of this size when it would leave the disk with less than 1 GB free."""
    base.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(base).free - size < FREE_MIN_BYTES:
        raise CollectionError("no_space")


def partial_path(base: Path, suffix: str) -> Path:
    """Return where a file waits in the folder until it is taken: hidden, under a new ID."""
    return base / f"{PARTIAL}{ulid_hex()}{suffix}"


def stage(base: Path, source: Path) -> Path:
    """Move a file from elsewhere into the folder, hidden until it is taken (blocking)."""
    suffix = source.suffix.lower()
    if suffix not in AUDIO_TYPES:
        raise CollectionError("not_audio")
    if (size := source.stat().st_size) == 0:
        raise CollectionError("empty_file")
    check_space(base, size)
    target = partial_path(base, suffix)
    shutil.move(source, target)
    return target


def remove_partial(base: Path) -> int:
    """Delete what uploads cut off by a restart left behind; returns how many."""
    if not base.is_dir():
        return 0
    left = [p for p in base.glob(f"{PARTIAL}*") if p.is_file()]
    for path in left:
        path.unlink(missing_ok=True)
    return len(left)


def _scan(base: Path) -> dict[str, tuple[int, float]]:
    """The audio files of the folder by name, with size and time; hidden ones left out."""
    if not base.is_dir():
        return {}
    files = {}
    for path in base.iterdir():
        if path.name.startswith(".") or path.suffix.lower() not in AUDIO_TYPES:
            continue
        if path.is_file():
            stat = path.stat()
            files[path.name] = (stat.st_size, stat.st_mtime)
    return files


def _finish(partial: Path, target: Path) -> int:
    """Put a waiting file in its place under its ID; returns its size (blocking)."""
    if partial.suffix.lower() not in AUDIO_TYPES:
        partial.unlink(missing_ok=True)
        raise CollectionError("not_audio")
    if (size := partial.stat().st_size) == 0:
        partial.unlink(missing_ok=True)
        raise CollectionError("empty_file")
    partial.rename(target)
    return size


class Collection:
    """The entries of the library and their files; changes one at a time."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Start empty; the store is read by async_load."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.collection")
        self._items: dict[str, Item] = {}
        self._lock = asyncio.Lock()

    @property
    def base(self) -> Path:
        """The folder of the files."""
        return folder(self._hass)

    async def async_load(self) -> None:
        """Read the store; an entry it cannot read is left out."""
        data = await self._store.async_load() or {}
        for raw in data.get("items", []):
            try:
                item = Item(
                    id=str(raw["id"]),
                    suffix=str(raw["suffix"]),
                    title=str(raw["title"]),
                    original=str(raw["original"]),
                    size=int(raw["size"]),
                    added=datetime.fromisoformat(raw["added"]),
                    by=raw.get("by"),
                )
            except KeyError, TypeError, ValueError:
                _LOGGER.warning("A library entry of the store could not be read: %s", raw)
                continue
            self._items[item.id] = item

    async def _async_save(self) -> None:
        await self._store.async_save(
            {
                "items": [
                    {
                        "id": i.id,
                        "suffix": i.suffix,
                        "title": i.title,
                        "original": i.original,
                        "size": i.size,
                        "added": i.added.isoformat(),
                        "by": i.by,
                    }
                    for i in self._items.values()
                ]
            }
        )

    async def async_items(self) -> list[Item]:
        """Return the library after reading the folder again, sorted by title and age."""
        async with self._lock:
            await self._async_sync()
            return sorted(self._items.values(), key=lambda i: (i.title.casefold(), i.added))

    async def _async_sync(self) -> None:
        """Drop entries whose file is gone and take in files put there by other means."""
        files = await self._hass.async_add_executor_job(_scan, self.base)
        known = {i.file for i in self._items.values()}
        gone = [i for i in self._items.values() if i.file not in files]
        for item in gone:
            _LOGGER.info("%r is no longer in the library's folder", item.title)
            del self._items[item.id]
        new = [name for name in files if name not in known]
        for name in new:
            size, mtime = files[name]
            suffix = Path(name).suffix.lower()
            item_id = ulid_hex()
            await self._hass.async_add_executor_job(
                (self.base / name).rename, self.base / f"{item_id}{suffix}"
            )
            self._items[item_id] = Item(
                id=item_id,
                suffix=suffix,
                title=clean_title(Path(name).stem),
                original=name,
                size=size,
                added=datetime.fromtimestamp(mtime, UTC),
                by=None,
            )
            _LOGGER.info("Took %r into the library", name)
        if gone or new:
            await self._async_save()

    async def async_take(
        self, partial: Path, title: str | None, original: str, by: str | None = None
    ) -> Item:
        """Take a file waiting hidden in the folder as a new entry under its ID."""
        suffix = partial.suffix.lower()
        item_id = partial.stem.removeprefix(PARTIAL)
        async with self._lock:
            size = await self._hass.async_add_executor_job(
                _finish, partial, self.base / f"{item_id}{suffix}"
            )
            item = Item(
                id=item_id,
                suffix=suffix,
                title=clean_title(title or Path(original).stem),
                original=Path(original).name,
                size=size,
                added=dt_util.utcnow(),
                by=by,
            )
            self._items[item_id] = item
            await self._async_save()
        return item

    async def async_rename(self, item_id: str, title: str) -> Item:
        """Give an entry a new title; the file keeps its name."""
        async with self._lock:
            item = replace(self._get(item_id), title=clean_title(title))
            self._items[item_id] = item
            await self._async_save()
        return item

    async def async_remove(self, item_id: str) -> None:
        """Delete an entry and its file for good."""
        async with self._lock:
            path = self.base / self._get(item_id).file
            await self._hass.async_add_executor_job(path.unlink, True)
            del self._items[item_id]
            await self._async_save()

    async def async_read(self, item_id: str) -> tuple[bytes, Item]:
        """Return the bytes of an entry's file and the entry."""
        item = self._get(item_id)
        try:
            data = await self._hass.async_add_executor_job((self.base / item.file).read_bytes)
        except FileNotFoundError as err:
            raise CollectionError("unknown_item") from err
        return data, item

    def item(self, item_id: str) -> Item | None:
        """Return the entry with the ID as last read, if any; the folder is not read again."""
        return self._items.get(item_id)

    def files(self) -> set[str]:
        """Return the names of the files the store knows; the folder is not read again."""
        return {item.file for item in self._items.values()}

    async def async_forget(self) -> None:
        """Forget every entry and remove the store; the files are the caller's to delete."""
        async with self._lock:
            self._items.clear()
            await self._store.async_remove()

    def _get(self, item_id: str) -> Item:
        if (item := self._items.get(item_id)) is None:
            raise CollectionError("unknown_item")
        return item


async def async_setup_collection(hass: HomeAssistant) -> Collection:
    """Read the library once per run of Home Assistant and clear unfinished uploads."""
    if (collection := hass.data.get(DATA_COLLECTION)) is not None:
        return collection
    collection = hass.data[DATA_COLLECTION] = Collection(hass)
    await collection.async_load()
    if left := await hass.async_add_executor_job(remove_partial, collection.base):
        _LOGGER.info("Removed %s unfinished uploads from the library", left)
    return collection


def item_dict(item: Item) -> dict[str, object]:
    """Return a library entry as the page and the upload's answer show it."""
    return {
        "id": item.id,
        "title": item.title,
        "original": item.original,
        "size": item.size,
        "added": item.added.isoformat(),
        "by": item.by,
        "media_id": media_id(item.file),
    }


def content_type(filename: str) -> str:
    """Name the audio type of a file by its ending; unknown endings count as MP3."""
    suffix = Path(filename).suffix.lower()
    if suffix in AUDIO_TYPES:
        return AUDIO_TYPES[suffix]
    guessed = mimetypes.guess_type(filename)[0]
    return guessed if guessed and guessed.startswith("audio/") else "audio/mpeg"

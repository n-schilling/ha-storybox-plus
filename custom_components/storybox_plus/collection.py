"""The library: own audio files kept in Home Assistant, ready to go onto creative figures.

The files themselves are the library: they lie in a folder of Home Assistant's
local media (``Storybox Plus``), so the media browser shows them, the action
``add_chapter`` can pick them, and a backup with the media folder keeps them. A
file's name without its ending is its title; renaming an entry renames the file.
Nothing else is stored, so a file put there by other means is an entry as well.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
import re
import shutil
import threading

from homeassistant.core import HomeAssistant

from .const import AUDIO_TYPES

# The folder inside the local media
FOLDER = "Storybox Plus"
# Longest title kept as a file name, in characters and in UTF-8 bytes: file systems
# take 255 bytes, which leaves room for " (99)" and the ending
TITLE_MAX = 120
TITLE_MAX_BYTES = 200
# What the disk keeps free: a file that would leave less is refused
FREE_MIN_BYTES = 1024 * 1024 * 1024
# Changes one at a time, so two of them never pick the same free name
_LOCK = threading.Lock()
# Characters no file name of any system takes
_UNSAFE = re.compile(r'[\x00-\x1f\x7f/\\:*?"<>|]')
# What the page is told when a library change is refused
_MESSAGES = {
    "unknown_item": "The library has no such file",
    "unknown_file": "The uploaded file is not there any more",
    "not_audio": "Only audio files go into the library",
    "empty_file": "The uploaded file is empty",
    "no_space": "Home Assistant's disk is almost full",
}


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

    name: str  # The file name, which is also its key
    title: str
    size: int
    added: datetime


def folder(hass: HomeAssistant) -> Path:
    """Return the library's folder in the local media (it may not exist yet)."""
    media = hass.config.media_dirs.get("local") or hass.config.path("media")
    return Path(media) / FOLDER


def media_id(name: str) -> str:
    """Return the media source address of a library file, as the action add_chapter takes it."""
    return f"media-source://media_source/local/{FOLDER}/{name}"


def clean_title(title: str) -> str:
    """Make a title fit for a file name: no separators or reserved characters, no leading dot."""
    text = " ".join(_UNSAFE.sub(" ", title).split()).lstrip(".").strip()[:TITLE_MAX]
    # Cut by bytes on a character's border: Chinese takes 3 bytes a character, emoji 4
    text = text.encode()[:TITLE_MAX_BYTES].decode(errors="ignore")
    return text.rstrip() or "Audio"


def _is_audio(path: Path) -> bool:
    return path.is_file() and not path.name.startswith(".") and path.suffix.lower() in AUDIO_TYPES


def list_items(base: Path) -> list[Item]:
    """Read the library, sorted by title; a missing folder is an empty library."""
    if not base.is_dir():
        return []
    items = [_item(path) for path in base.iterdir() if _is_audio(path)]
    return sorted(items, key=lambda i: (i.title.casefold(), i.name))


def _free_name(base: Path, title: str, suffix: str, keep: str | None = None) -> str:
    """Return a file name for a title that no other file of the library has.

    ``keep`` is the file being renamed: its own name counts as free.
    """
    stem = clean_title(title)
    name = f"{stem}{suffix}"
    count = 1
    while (base / name).exists() and name != keep:
        count += 1
        name = f"{stem} ({count}){suffix}"
    return name


def entry_path(base: Path, name: str) -> Path:
    """Return the path of a library file by its name; an unknown or foreign name is refused."""
    path = base / name
    if Path(name).name != name or not _is_audio(path):
        raise CollectionError("unknown_item")
    return path


def check_space(base: Path, size: int) -> None:
    """Refuse a file of this size when it would leave the disk with less than 1 GB free."""
    base.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(base).free - size < FREE_MIN_BYTES:
        raise CollectionError("no_space")


def add_file(base: Path, source: Path, title: str | None) -> Item:
    """Move a file into the library under its title, or under its own name without one."""
    suffix = source.suffix.lower()
    if suffix not in AUDIO_TYPES:
        raise CollectionError("not_audio")
    if (size := source.stat().st_size) == 0:
        raise CollectionError("empty_file")
    with _LOCK:
        # A file uploaded into the library's folder is there already
        if source.parent != base:
            check_space(base, size)
        name = _free_name(base, title or source.stem, suffix)
        shutil.move(source, base / name)
        return _item(base / name)


def rename(base: Path, name: str, title: str) -> Item:
    """Give a library file a new title, which renames it."""
    with _LOCK:
        path = entry_path(base, name)
        new = _free_name(base, title, path.suffix.lower(), keep=name)
        if new != name:
            path.rename(base / new)
        return _item(base / new)


def remove(base: Path, name: str) -> None:
    """Delete a library file for good."""
    with _LOCK:
        entry_path(base, name).unlink()


def remove_partial(base: Path) -> int:
    """Delete what uploads cut off by a restart left behind; returns how many."""
    if not base.is_dir():
        return 0
    left = [p for p in base.glob(".upload-*") if p.is_file()]
    for path in left:
        path.unlink(missing_ok=True)
    return len(left)


def read(base: Path, name: str) -> tuple[bytes, Item]:
    """Return the bytes of a library file and its entry."""
    path = entry_path(base, name)
    return path.read_bytes(), _item(path)


def _item(path: Path) -> Item:
    stat = path.stat()
    return Item(
        name=path.name,
        title=path.stem,
        size=stat.st_size,
        added=datetime.fromtimestamp(stat.st_mtime, UTC),
    )


def item_dict(item: Item) -> dict[str, object]:
    """Return a library entry as the page reads it."""
    return {
        "name": item.name,
        "title": item.title,
        "size": item.size,
        "added": item.added.isoformat(),
        "media_id": media_id(item.name),
    }

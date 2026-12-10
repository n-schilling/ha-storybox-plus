"""Conversions of chapters the cloud does not finish, and the library files chapters came from.

The cloud converts every chapter uploaded to a creative figure; that takes
seconds to a minute or two. Now and then it takes an upload, answers as
usual and never converts it: the chapter stays at 0:00, marked as converting,
without an error (seen 07.12.2026, still so three days later). Nothing in the
cloud ends that; only uploading the file again does.

The cloud tells no time with a chapter, so the integration notes when it first
saw each chapter converting, in the store, so a restart does not start the
count again. A chapter converting for longer than STUCK_AFTER counts as stuck.

Uploading again needs the file. The library keeps it for chapters of a
creative album (the placement names it) and for chapters added from the
library, whose file is noted here when they are added. A file uploaded
straight onto a figure is not kept: the page can only say what to do.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .cloud import Tonie, TonieKind

# How long a chapter may convert before it counts as stuck; the cloud needs a minute or two
STUCK_AFTER = timedelta(minutes=30)


class Conversions:
    """Since when the chapters of an account's creative figures convert, and where they came from."""

    def __init__(self, store: Store[dict[str, Any]] | None) -> None:
        """Start empty; async_load reads the store (none: kept in memory only)."""
        self._store = store
        # chapter_id -> when it was first seen converting
        self._since: dict[str, datetime] = {}
        # chapter_id -> the library file it was uploaded from
        self._origins: dict[str, str] = {}

    async def async_load(self) -> None:
        """Read the store; what does not fit is left out."""
        raw = await self._store.async_load() if self._store is not None else None
        if not isinstance(raw, dict):
            return
        since = raw.get("since")
        for chapter_id, at in since.items() if isinstance(since, dict) else ():
            if isinstance(at, str) and (parsed := dt_util.parse_datetime(at)) is not None:
                self._since[str(chapter_id)] = parsed
        origins = raw.get("origins")
        for chapter_id, item_id in origins.items() if isinstance(origins, dict) else ():
            if isinstance(item_id, str):
                self._origins[str(chapter_id)] = item_id

    def note(self, tonies: Iterable[Tonie], now: datetime | None = None) -> None:
        """Take the creative figures as the cloud shows them now.

        A chapter converting is noted the first time it is seen so; one that
        converts no more is forgotten, and so is the file of a chapter no
        figure has any longer.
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
        origins = {c: i for c, i in self._origins.items() if c in present}
        if since != self._since or origins != self._origins:
            self._since = since
            self._origins = origins
            self._save()

    def stuck(self, chapter_id: str, now: datetime | None = None) -> bool:
        """Whether the chapter converts for longer than it should."""
        since = self._since.get(chapter_id)
        return since is not None and (now or dt_util.utcnow()) - since >= STUCK_AFTER

    def since(self, chapter_id: str) -> datetime | None:
        """Since when the chapter converts, as far as the integration saw."""
        return self._since.get(chapter_id)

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

    def forget(self, chapter_id: str) -> None:
        """Forget a chapter that was replaced."""
        had_since = self._since.pop(chapter_id, None) is not None
        had_origin = self._origins.pop(chapter_id, None) is not None
        if had_since or had_origin:
            self._save()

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
            "origins": dict(sorted(self._origins.items())),
        }

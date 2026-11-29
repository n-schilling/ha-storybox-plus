"""Blocked figures and listening limits for figures and boxes.

A figure can be blocked: whenever a Toniebox 2 plays it, the integration
pauses the box. A figure and a Toniebox 2 can each carry a listening limit:
so many minutes per day or per 7 days. Once the listening time counted in
that span reaches the limit, the figure (on any box) or the box (with any
figure) is paused the same way, until the span has moved on.

A day is the calendar day of Home Assistant from midnight; 7 days are today
and the 6 days before it. The time comes from the listening sums (see
analytics), so a limit needs them switched on; a blocked figure does not.
Only a Toniebox 2 reports and takes commands, so a Toniebox 1 plays on
regardless and its listening counts toward no limit.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from homeassistant.helpers.storage import Store

type Period = Literal["day", "week"]
PERIODS: tuple[Period, ...] = ("day", "week")
# The days each span covers
PERIOD_DAYS: dict[Period, int] = {"day": 1, "week": 7}
# The most minutes a limit takes: the whole span
MAX_MINUTES: dict[Period, int] = {"day": 24 * 60, "week": 7 * 24 * 60}


@dataclass(frozen=True, slots=True)
class Limit:
    """So many minutes of listening per day or per 7 days."""

    minutes: int
    period: Period

    @property
    def days(self) -> int:
        """Return the days the span covers."""
        return PERIOD_DAYS[self.period]

    @property
    def seconds(self) -> int:
        """Return the limit in seconds."""
        return self.minutes * 60

    def as_dict(self) -> dict[str, Any]:
        """Return the limit as the store and the page keep it."""
        return {"minutes": self.minutes, "period": self.period}


def valid_limit(minutes: Any, period: Any) -> Limit | None:
    """Return the limit the values make, or None when they make none."""
    if (
        period in PERIODS
        and isinstance(minutes, int)
        and not isinstance(minutes, bool)
        and 1 <= minutes <= MAX_MINUTES[period]
    ):
        return Limit(minutes, period)
    return None


def _read_limit(raw: Any) -> Limit | None:
    return valid_limit(raw.get("minutes"), raw.get("period")) if isinstance(raw, dict) else None


class Limits:
    """The blocked figures and the limits of one account."""

    def __init__(self, store: Store[dict[str, Any]]) -> None:
        """Start empty; async_load reads the store."""
        self._store = store
        self._blocked: set[str] = set()
        self._tonies: dict[str, Limit] = {}
        self._boxes: dict[str, Limit] = {}

    async def async_load(self) -> None:
        """Read the store; what does not fit is left out."""
        raw = await self._store.async_load()
        if not isinstance(raw, dict):
            return
        blocked = raw.get("blocked")
        if isinstance(blocked, list):
            self._blocked = {str(t) for t in blocked if isinstance(t, str)}
        for key, target in (("tonies", self._tonies), ("boxes", self._boxes)):
            items = raw.get(key)
            if isinstance(items, dict):
                for item_id, item in items.items():
                    if (limit := _read_limit(item)) is not None:
                        target[str(item_id)] = limit

    @property
    def active(self) -> bool:
        """Return whether any figure is blocked or anything has a limit."""
        return bool(self._blocked or self._tonies or self._boxes)

    def blocked(self, tonie_id: str) -> bool:
        """Return whether a figure is blocked."""
        return tonie_id in self._blocked

    def tonie(self, tonie_id: str) -> Limit | None:
        """Return the limit of a figure, if it has one."""
        return self._tonies.get(tonie_id)

    def box(self, box_id: str) -> Limit | None:
        """Return the limit of a box, if it has one."""
        return self._boxes.get(box_id)

    async def async_set_blocked(self, tonie_id: str, blocked: bool) -> None:
        """Block a figure or let it play again."""
        if blocked:
            self._blocked.add(tonie_id)
        else:
            self._blocked.discard(tonie_id)
        await self.async_save()

    async def async_set_tonie(self, tonie_id: str, limit: Limit | None) -> None:
        """Keep the limit of a figure; None takes it away."""
        _put(self._tonies, tonie_id, limit)
        await self.async_save()

    async def async_set_box(self, box_id: str, limit: Limit | None) -> None:
        """Keep the limit of a box; None takes it away."""
        _put(self._boxes, box_id, limit)
        await self.async_save()

    async def async_save(self) -> None:
        """Write everything now."""
        await self._store.async_save(
            {
                "blocked": sorted(self._blocked),
                "tonies": {k: v.as_dict() for k, v in self._tonies.items()},
                "boxes": {k: v.as_dict() for k, v in self._boxes.items()},
            }
        )


def _put(target: dict[str, Limit], key: str, limit: Limit | None) -> None:
    if limit is None:
        target.pop(key, None)
    else:
        target[key] = limit

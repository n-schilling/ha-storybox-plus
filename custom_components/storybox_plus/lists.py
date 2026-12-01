"""Lists: figures sorted into lists of the user's own, such as Christmas or borrowed.

Per account the user makes lists with a name and, if wanted, an icon, and
puts figures into them; a figure may be in any number of lists. A list holds
the IDs of its figures, so it belongs to the figures of its account only, on
every box. A figure that leaves the account is not dropped: it shows no more,
and should it come back, it is in its lists again.

The names are short enough for a chip beside a figure: at most ``NAME_MAX``
characters, none empty, no two alike (case does not count). An account keeps
at most ``LISTS_MAX`` lists.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
import re
from typing import Any

from homeassistant.helpers.storage import Store
from homeassistant.util.ulid import ulid_hex

# The longest name of a list, and the most lists an account keeps
NAME_MAX = 24
LISTS_MAX = 50
# An icon of Home Assistant's own: "mdi:pine-tree"
ICON = re.compile(r"^[a-z][a-z0-9_-]*:[a-z0-9][a-z0-9_-]*$")
ICON_MAX = 64


class ListError(Exception):
    """A change of the lists that is refused; ``code`` names why."""

    def __init__(self, code: str) -> None:
        """Keep the reason."""
        super().__init__(code)
        self.code = code


def clean_name(name: str) -> str:
    """Return the name as kept: inner spaces as one, none at the ends."""
    return " ".join(str(name).split())


class FigureLists:
    """The lists of one account, in the order they were made."""

    def __init__(self, store: Store[dict[str, Any]]) -> None:
        """Start empty; async_load reads the store."""
        self._store = store
        # id -> {"name": str, "icon": str | None, "tonies": list[str]}
        self._lists: dict[str, dict[str, Any]] = {}

    async def async_load(self) -> None:
        """Read the store; what does not fit is left out."""
        raw = await self._store.async_load()
        if not isinstance(raw, dict) or not isinstance(raw.get("lists"), list):
            return
        for item in raw["lists"]:
            if not isinstance(item, dict):
                continue
            list_id, name, icon = item.get("id"), item.get("name"), item.get("icon")
            tonies = item.get("tonies")
            if not isinstance(list_id, str) or not isinstance(name, str) or not clean_name(name):
                continue
            self._lists[list_id] = {
                "name": clean_name(name)[:NAME_MAX],
                "icon": icon if isinstance(icon, str) and ICON.match(icon) else None,
                "tonies": list(
                    dict.fromkeys(t for t in tonies if isinstance(t, str))
                    if isinstance(tonies, list)
                    else ()
                ),
            }

    def describe(self, known: Collection[str] | None = None) -> list[dict[str, Any]]:
        """Return every list with its figures; ``known``: only these figures count."""
        return [
            {
                "id": list_id,
                "name": item["name"],
                "icon": item["icon"],
                "tonies": [t for t in item["tonies"] if known is None or t in known],
            }
            for list_id, item in self._lists.items()
        ]

    def has(self, list_id: str) -> bool:
        """Return whether the account has the list."""
        return list_id in self._lists

    def of(self, tonie_id: str) -> list[str]:
        """Return the names of the lists a figure is in, in the order of the lists."""
        return [item["name"] for item in self._lists.values() if tonie_id in item["tonies"]]

    def members(self, names_or_ids: Iterable[str]) -> set[str]:
        """Return the figures in any of the lists named (by ID or name).

        A name is matched without regard to case; one that names no list adds nothing.
        """
        wanted = {str(n).casefold() for n in names_or_ids}
        found: set[str] = set()
        for list_id, item in self._lists.items():
            if list_id.casefold() in wanted or item["name"].casefold() in wanted:
                found.update(item["tonies"])
        return found

    def _check_name(self, name: str, own: str | None = None) -> str:
        name = clean_name(name)
        if not name:
            raise ListError("name_empty")
        if len(name) > NAME_MAX:
            raise ListError("name_too_long")
        if any(
            k != own and item["name"].casefold() == name.casefold()
            for k, item in self._lists.items()
        ):
            raise ListError("name_taken")
        return name

    @staticmethod
    def _check_icon(icon: str | None) -> str | None:
        if not icon:
            return None
        if len(icon) > ICON_MAX or not ICON.match(icon):
            raise ListError("invalid_icon")
        return icon

    async def async_create(
        self, name: str, icon: str | None = None, tonie_id: str | None = None
    ) -> str:
        """Make a list, with a figure in it already if given; return its ID."""
        if len(self._lists) >= LISTS_MAX:
            raise ListError("too_many_lists")
        item: dict[str, Any] = {
            "name": self._check_name(name),
            "icon": self._check_icon(icon),
            "tonies": [tonie_id] if tonie_id else [],
        }
        list_id = ulid_hex()
        self._lists[list_id] = item
        await self.async_save()
        return list_id

    async def async_update(self, list_id: str, name: str, icon: str | None) -> None:
        """Rename a list and set its icon (None: no icon)."""
        item = self._get(list_id)
        new_name = self._check_name(name, list_id)
        item["icon"] = self._check_icon(icon)
        item["name"] = new_name
        await self.async_save()

    async def async_remove(self, list_id: str) -> None:
        """Delete a list; its figures stay as they are."""
        self._get(list_id)
        del self._lists[list_id]
        await self.async_save()

    async def async_assign(self, list_id: str, tonie_id: str, member: bool) -> None:
        """Put a figure into a list, or take it out."""
        tonies: list[str] = self._get(list_id)["tonies"]
        if member and tonie_id not in tonies:
            tonies.append(tonie_id)
        elif not member and tonie_id in tonies:
            tonies.remove(tonie_id)
        else:
            return
        await self.async_save()

    def _get(self, list_id: str) -> dict[str, Any]:
        item = self._lists.get(list_id)
        if item is None:
            raise ListError("unknown_list")
        return item

    async def async_save(self) -> None:
        """Write everything now."""
        await self._store.async_save(
            {"lists": [{"id": k, **v, "tonies": list(v["tonies"])} for k, v in self._lists.items()]}
        )

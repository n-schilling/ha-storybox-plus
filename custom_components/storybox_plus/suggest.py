"""A bought figure suggested at random, by genre, age and language.

The values to choose from come from the figures of the accounts themselves,
never from a list built in: whatever genres, minimum ages and languages the
cloud names for them is what can be picked. An age means "suitable for a
child of this age": every figure meant from that age or younger fits. Each
of the three filters takes several values or none (none: any).

Only bought figures, Tunes and creative albums carry a genre and an age, so
only they are suggested.
Left out are figures that stand on a box now, blocked ones and those whose
listening limit is used up: a suggestion is something to fetch from the
shelf and play. The user's lists narrow it down as well: named lists take
the figures in any of them.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Collection, Iterable
import random
from typing import Any

from .cloud import Tonie, TonieKind


def choices(tonies: Iterable[Tonie]) -> dict[str, Any]:
    """Return the genres, ages and languages the bought figures carry, with how many each."""
    genres: Counter[str] = Counter()
    titles: dict[str, str] = {}
    ages: Counter[int] = Counter()
    languages: Counter[str] = Counter()
    for tonie in tonies:
        if tonie.kind is not TonieKind.CONTENT:
            continue
        if tonie.genre_key:
            genres[tonie.genre_key] += 1
            titles.setdefault(tonie.genre_key, tonie.genre_title or tonie.genre_key)
        if tonie.min_age is not None:
            ages[tonie.min_age] += 1
        if tonie.language:
            languages[tonie.language] += 1
    return {
        "genres": [
            {"key": key, "title": titles[key], "count": count}
            for key, count in sorted(genres.items(), key=lambda kv: titles[kv[0]].casefold())
        ],
        "ages": [{"age": age, "count": count} for age, count in sorted(ages.items())],
        "languages": [
            {"language": code, "count": count} for code, count in sorted(languages.items())
        ],
    }


def fits(
    tonie: Tonie,
    genres: Collection[str] = (),
    age: int | None = None,
    languages: Collection[str] = (),
) -> bool:
    """Return whether a bought figure fits the filters; an empty filter takes any value."""
    if tonie.kind is not TonieKind.CONTENT:
        return False
    if genres and tonie.genre_key not in genres:
        return False
    if age is not None and (tonie.min_age is None or tonie.min_age > age):
        return False
    return not languages or tonie.language in languages


def suggest(
    tonies: Iterable[Tonie],
    allowed: Callable[[Tonie], bool],
    genres: Collection[str] = (),
    age: int | None = None,
    languages: Collection[str] = (),
    pick: Callable[[list[Tonie]], Tonie] = random.choice,
    among: Collection[str] | None = None,
) -> tuple[Tonie | None, int]:
    """Return one fitting figure at random, each with the same chance, and how many fit.

    ``among``: only figures with these IDs (those of the lists chosen); None: any.
    """
    pool = [
        t
        for t in tonies
        if fits(t, genres, age, languages) and (among is None or t.id in among) and allowed(t)
    ]
    return (pick(pool) if pool else None), len(pool)

"""A bought figure suggested at random by genre, age and language."""

from __future__ import annotations

from typing import Any

import probatio as vol
import pytest
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.auth.models import User
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from custom_components.storybox_plus.cloud import Tonie, TonieKind
from custom_components.storybox_plus.cloud.models import parse_content_tonie
from custom_components.storybox_plus.const import DOMAIN
from custom_components.storybox_plus.suggest import choices, fits, suggest

from .conftest import (
    HOUSEHOLD_ID,
    TONIE_ID,
    TONIE_NAME,
    FakeCloud,
    PushChannels,
    content_tonie,
    tb2_box,
)


def _figure(
    tonie_id: str,
    genre: str | None = "audio-play",
    age: int | None = 3,
    language: str | None = "de-DE",
    kind: TonieKind = TonieKind.CONTENT,
) -> Tonie:
    return Tonie(
        id=tonie_id,
        household_id="h",
        kind=kind,
        name=tonie_id,
        language=language,
        genre_key=genre,
        genre_title={"audio-play": "Hörspiel", "music": "Musik"}.get(genre or "", genre),
        min_age=age,
    )


FIGURES = [
    _figure("a"),
    _figure("b", genre="music", age=1, language="en-GB"),
    _figure("c", genre="music", age=5),
    _figure("d", genre=None, age=None, language=None),
    _figure("e", kind=TonieKind.CREATIVE, genre=None, age=None),
]


def test_choices_come_from_the_figures() -> None:
    """Only bought figures count, each value with how many carry it; titles sort the genres."""
    assert choices(FIGURES) == {
        "genres": [
            {"key": "audio-play", "title": "Hörspiel", "count": 1},
            {"key": "music", "title": "Musik", "count": 2},
        ],
        "ages": [{"age": 1, "count": 1}, {"age": 3, "count": 1}, {"age": 5, "count": 1}],
        "languages": [{"language": "de-DE", "count": 2}, {"language": "en-GB", "count": 1}],
    }
    assert choices([]) == {"genres": [], "ages": [], "languages": []}


def test_fits() -> None:
    """An age takes figures meant for it or younger; empty filters take any value."""
    a, _b, _c, d, e = FIGURES
    assert fits(a) and fits(d)
    assert not fits(e)
    assert [f.id for f in FIGURES if fits(f, age=3)] == ["a", "b"]
    assert [f.id for f in FIGURES if fits(f, genres={"music"})] == ["b", "c"]
    assert [f.id for f in FIGURES if fits(f, languages={"de-DE"})] == ["a", "c"]
    assert [f.id for f in FIGURES if fits(f, {"music"}, 5, {"de-DE"})] == ["c"]


def test_suggest_picks_among_the_free_ones() -> None:
    """Each fitting figure that may play has the same chance; none fits: None."""
    seen: list[list[str]] = []

    def pick(pool: list[Tonie]) -> Tonie:
        seen.append([t.id for t in pool])
        return pool[-1]

    figure, matches = suggest(FIGURES, lambda t: t.id != "c", genres={"music"}, pick=pick)
    assert figure is not None and figure.id == "b"
    assert matches == 1
    assert seen == [["b"]]
    assert suggest(FIGURES, lambda t: True, age=0) == (None, 0)


def test_library_values_are_parsed() -> None:
    """Genre and minimum age as the library names them; what does not fit is left out."""
    tonie = parse_content_tonie(content_tonie(), HOUSEHOLD_ID)
    assert tonie is not None
    assert (tonie.genre_key, tonie.genre_title, tonie.min_age) == ("audio-play", "Hörspiel", 3)
    odd = parse_content_tonie({**content_tonie(), "genre": "x", "minAge": -1}, HOUSEHOLD_ID)
    assert odd is not None
    assert (odd.genre_key, odd.min_age) == (None, None)
    untitled = parse_content_tonie({**content_tonie(), "genre": {"key": "music"}}, HOUSEHOLD_ID)
    assert untitled is not None
    assert (untitled.genre_key, untitled.genre_title) == ("music", None)


async def _setup(hass: HomeAssistant, cloud: FakeCloud, entry: MockConfigEntry) -> MockConfigEntry:
    """Set up with no figure on the box, so the bought one is free."""
    cloud.main.boxes[HOUSEHOLD_ID] = [tb2_box(placed=None)]
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _suggest(hass: HomeAssistant, user: User | None = None, **data: Any) -> dict[str, Any]:
    result = await hass.services.async_call(
        DOMAIN,
        "suggest_figure",
        data,
        blocking=True,
        return_response=True,
        context=Context(user_id=user.id) if user else None,
    )
    assert isinstance(result, dict)
    return result


async def test_action_for_every_user(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    config_entry: MockConfigEntry,
    hass_read_only_user: User,
) -> None:
    """Any user may ask; the answer names the figure, how many fit and what can be chosen.

    The fake library carries both language fields; the language name wins, as in the parser.
    """
    await _setup(hass, cloud, config_entry)
    result = await _suggest(hass, hass_read_only_user)
    assert result["figure"] == {
        "id": TONIE_ID,
        "name": TONIE_NAME,
        "series": result["figure"]["series"],
        "genre": "audio-play",
        "genre_title": "Hörspiel",
        "min_age": 3,
        "language": "Deutsch",
        "image_url": f"https://img.example.com/{TONIE_ID}.png",
        "tune": False,
        "album": False,
        "laid_on": [],
    }
    assert result["matches"] == 1
    assert result["choices"] == {
        "genres": [{"key": "audio-play", "title": "Hörspiel", "count": 1}],
        "ages": [{"age": 3, "count": 1}],
        "languages": [{"language": "Deutsch", "count": 1}],
        "lists": [],
        "favourites": 0,
    }
    assert (await _suggest(hass, age=2))["figure"] is None
    assert (await _suggest(hass, genre="music"))["matches"] == 0
    assert (await _suggest(hass, genre=["audio-play"], age=4, language="Deutsch"))["matches"] == 1
    with pytest.raises((vol.Invalid, ServiceValidationError)):
        await _suggest(hass, age=-1)


async def test_blocked_on_a_box_or_used_up_is_left_out(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    config_entry: MockConfigEntry,
) -> None:
    """A figure that may not play now, or that stands on a box, is never suggested."""
    entry = await _setup(hass, cloud, config_entry)
    coordinator = entry.runtime_data.coordinator
    await coordinator.limits.async_set_blocked(TONIE_ID, True)
    assert (await _suggest(hass))["figure"] is None
    await coordinator.limits.async_set_blocked(TONIE_ID, False)
    assert (await _suggest(hass))["figure"] is not None
    channel = push.last
    channel.connect()
    channel.playback(TONIE_ID)
    await hass.async_block_till_done()
    assert (await _suggest(hass))["matches"] == 0
    assert coordinator.figure_free(TONIE_ID, {TONIE_ID}) is False
    assert coordinator.figure_free(TONIE_ID, set()) is True

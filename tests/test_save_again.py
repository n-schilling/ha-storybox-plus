"""Chapters written while the cloud converts them are saved once more; a box that is behind."""

from __future__ import annotations

import logging
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from homeassistant.components.media_player import DOMAIN as MP_DOMAIN
from homeassistant.core import HomeAssistant

from custom_components.storybox_plus.coordinator import (
    SAVE_AGAIN_FAILURES,
    SAVE_AGAIN_PAUSE,
    SAVE_AGAIN_QUICK,
    SAVE_AGAIN_SLOW,
)

from .conftest import (
    BOX_ID,
    CREATIVE_ID,
    CREATIVE_NAME,
    HOUSEHOLD_ID,
    FakeCloud,
    PushChannels,
    entity_id,
)


def _figure(cloud: FakeCloud) -> dict[str, Any]:
    return next(t for t in cloud.main.creative_tonies[HOUSEHOLD_ID] if t["id"] == CREATIVE_ID)


def _converted(cloud: FakeCloud) -> None:
    for chapter in _figure(cloud)["chapters"]:
        chapter.update(transcoding=False, seconds=100)


async def _tick(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, seconds: float = SAVE_AGAIN_PAUSE
) -> None:
    freezer.tick(seconds + 1)
    async_fire_time_changed(hass)
    for _ in range(5):
        await hass.async_block_till_done()


async def _arranged_while_converting(coordinator: Any, cloud: FakeCloud) -> None:
    """A chapter is added and put first at once, as laying an album on does."""
    figure = await coordinator.async_add_chapter(CREATIVE_ID, "Neu", b"ID3", "n.mp3", "audio/mpeg")
    ids = [c.id for c in figure.chapters]
    await coordinator.async_arrange_chapters(CREATIVE_ID, ids[::-1])


async def test_saved_once_more_when_converted(
    hass: HomeAssistant,
    cloud: FakeCloud,
    setup_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The same chapters go to the cloud again, once, and only when all are converted."""
    coordinator = setup_entry.runtime_data.coordinator
    await _arranged_while_converting(coordinator, cloud)
    assert coordinator.conversions.save_again == {CREATIVE_ID}
    assert len(cloud.chapter_patches) == 1
    await _tick(hass, freezer)
    assert len(cloud.chapter_patches) == 1
    _converted(cloud)
    await _tick(hass, freezer)
    assert len(cloud.chapter_patches) == 2
    sent = cloud.chapter_patches[1][2]["chapters"]
    assert [c["title"] for c in sent] == ["Neu", "Song"]
    assert [c["id"] for c in sent] == [c["id"] for c in cloud.chapter_patches[0][2]["chapters"]]
    assert all(c["seconds"] == 100 and not c["transcoding"] for c in sent)
    assert coordinator.conversions.save_again == set()
    await _tick(hass, freezer)
    assert len(cloud.chapter_patches) == 2


async def test_an_edit_in_the_app_stays(
    hass: HomeAssistant,
    cloud: FakeCloud,
    setup_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The figure is read right before: what the app changed meanwhile is written back as it is."""
    coordinator = setup_entry.runtime_data.coordinator
    await _arranged_while_converting(coordinator, cloud)
    _converted(cloud)
    _figure(cloud)["chapters"].pop()
    _figure(cloud)["chapters"][0]["title"] = "Aus der App"
    await _tick(hass, freezer)
    assert [c["title"] for c in cloud.chapter_patches[-1][2]["chapters"]] == ["Aus der App"]
    # An emptied figure needs no write
    patches = len(cloud.chapter_patches)
    coordinator.conversions.set_save_again(CREATIVE_ID, True)
    _figure(cloud)["chapters"].clear()
    coordinator.async_update_listeners()
    await _tick(hass, freezer)
    assert len(cloud.chapter_patches) == patches
    assert coordinator.conversions.save_again == set()


async def test_waits_and_gives_up(
    hass: HomeAssistant,
    cloud: FakeCloud,
    setup_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Not while an album is laid on; slower after a while; a few failures end it."""
    coordinator = setup_entry.runtime_data.coordinator
    await _arranged_while_converting(coordinator, cloud)
    _converted(cloud)
    coordinator._album_busy.add(CREATIVE_ID)
    await _tick(hass, freezer)
    assert len(cloud.chapter_patches) == 1
    coordinator._album_busy.clear()
    coordinator._save_again_done(CREATIVE_ID)
    coordinator.conversions.set_save_again(CREATIVE_ID, True)
    coordinator._save_again_looks[CREATIVE_ID] = (SAVE_AGAIN_QUICK, 0)
    coordinator._save_again_later(CREATIVE_ID)
    cloud.main.chapters_error = (500, {"message": "down"})
    await _tick(hass, freezer)
    assert coordinator._save_again_looks[CREATIVE_ID] == (SAVE_AGAIN_QUICK, 0)
    for _ in range(SAVE_AGAIN_FAILURES):
        assert coordinator.conversions.save_again == {CREATIVE_ID}
        await _tick(hass, freezer, SAVE_AGAIN_SLOW)
    assert "could not be saved once more" in caplog.text
    assert coordinator.conversions.save_again == set()
    # A figure the account has no longer
    coordinator.conversions.set_save_again("gone", True)
    coordinator.async_update_listeners()
    await _tick(hass, freezer)
    assert coordinator.conversions.save_again == set()


def _player(hass: HomeAssistant) -> tuple[str | None, bool]:
    state = hass.states.get(entity_id(hass, MP_DOMAIN, BOX_ID))
    assert state is not None
    return state.attributes.get("media_title"), state.attributes["box_behind"]


async def test_box_behind(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A chapter that lasts differently is of the old content: no title, until the new one plays."""
    caplog.set_level(logging.INFO)

    async def plays(**kwargs: Any) -> tuple[str | None, bool]:
        push.last.playback(**{"tonie_id": CREATIVE_ID, "chapter": 0, **kwargs})
        for _ in range(3):
            await hass.async_block_till_done()
        return _player(hass)

    assert await plays(duration=121.0) == ("Song", False)
    assert await plays(duration=133.0) == (CREATIVE_NAME, True)
    assert caplog.text.count("with other chapters than the cloud names") == 1
    # Paused, the box names no length: what was heard of this content still counts
    assert await plays(duration=None, paused=True) == (CREATIVE_NAME, True)
    assert await plays(duration=133.0) == (CREATIVE_NAME, True)
    assert caplog.text.count("with other chapters than the cloud names") == 1
    # A chapter the figure does not have
    assert await plays(chapter=4, duration=60.0) == (CREATIVE_NAME, True)
    # The new content, told by its version, by the length, or after placing the figure anew
    assert await plays(duration=None, content_version=2) == ("Song", False)
    assert await plays(duration=133.0, content_version=2) == (CREATIVE_NAME, True)
    assert await plays(duration=120.5, content_version=2) == ("Song", False)
    assert await plays(duration=133.0, content_version=2) == (CREATIVE_NAME, True)
    push.last.removed()
    assert await plays(duration=None, content_version=2) == ("Song", False)


async def test_the_box_is_ahead(
    hass: HomeAssistant, cloud: FakeCloud, push: PushChannels, setup_entry: MockConfigEntry
) -> None:
    """Changed in the app since the last poll: the figure is read and the new title shows."""
    _figure(cloud)["chapters"] = [
        {"id": "x", "title": "Aus der App", "file": "x", "seconds": 133, "transcoding": False}
    ]
    push.last.playback(tonie_id=CREATIVE_ID, chapter=0, duration=133.0)
    for _ in range(5):
        await hass.async_block_till_done()
    assert _player(hass) == ("Aus der App", False)

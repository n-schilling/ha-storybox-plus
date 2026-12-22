"""What stays when the last account is removed: kept by default, deleted only when chosen."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.repairs import process_repair_fix_flow, start_repair_fix_flow
from pytest_homeassistant.typing import ClientSessionGenerator

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component

from custom_components.storybox_plus import collection, fetcher, leftovers, upload
from custom_components.storybox_plus.const import DOMAIN
from custom_components.storybox_plus.repairs import LeftoversFlow

from .conftest import FakeCloud, PushChannels, entry_for

PICTURE = f"{'a' * 32}-{'b' * 32}.png"


async def _fill(hass: HomeAssistant, tmp_path: Path) -> Path:
    """A library with one entry, the integration's own hidden files and some of others."""
    base = tmp_path / collection.FOLDER
    base.mkdir(parents=True, exist_ok=True)
    (base / "lied.mp3").write_bytes(b"x" * 1500)
    await hass.data[collection.DATA_COLLECTION].async_items()
    # An album picture: it goes with the last account, whatever is chosen
    (base / ".albums").mkdir()
    (base / ".albums" / PICTURE).write_bytes(b"png")
    # The integration's own: an upload waiting for the cloud, an unfinished upload
    (base / ".converting").mkdir()
    (base / ".converting" / "0123.mp3").write_bytes(b"mp3")
    (base / f"{collection.PARTIAL}abc.mp3").write_bytes(b"half")
    return base


def _others(base: Path) -> None:
    """Files the integration did not make: they stay, whatever is chosen."""
    (base / "notes.txt").write_text("mine")
    # Put there after the library was last listed: no entry knows it
    (base / "extra.mp3").write_bytes(b"mine")
    (base / ".albums" / "holiday.png").write_bytes(b"mine")


def _audio(base: Path) -> list[Path]:
    """The audio files the library could list: hidden ones left out."""
    return [p for p in base.glob("*.mp3") if not p.name.startswith(".")]


def _issue(hass: HomeAssistant) -> ir.IssueEntry | None:
    return ir.async_get(hass).async_get_issue(DOMAIN, leftovers.ISSUE_ID)


async def _remove(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await async_setup_component(hass, "repairs", {})
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()


async def test_last_account_keeps_the_library(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_client: ClientSessionGenerator,
    hass_storage: dict[str, Any],
    tmp_path: Path,
) -> None:
    """Removing the last account leaves everything and offers the choice; keeping changes nothing."""
    hass.config.media_dirs = {"local": str(tmp_path)}
    base = await _fill(hass, tmp_path)
    await hass.data[upload.DATA_UPLOAD].async_set(upload.ACCESS_USERS)
    await _remove(hass, setup_entry)

    issue = _issue(hass)
    assert issue is not None
    assert issue.is_fixable
    # A restart takes it away: without an account the fix would delete nothing
    assert not issue.is_persistent
    assert issue.translation_placeholders == {
        "folder": str(base),
        "files": "1",
        "other": "2",
        "size": "1",
    }

    client = await hass_client()
    flow = await start_repair_fix_flow(client, DOMAIN, leftovers.ISSUE_ID)
    assert flow["type"] == FlowResultType.MENU
    assert flow["menu_options"] == ["keep", "delete"]
    done = await process_repair_fix_flow(client, flow["flow_id"], {"next_step_id": "keep"})
    assert done["type"] == FlowResultType.CREATE_ENTRY
    assert _issue(hass) is None
    assert len(_audio(base)) == 1
    # The album picture went with the account: no album is left to show it
    assert not (base / ".albums").exists()
    assert hass.data[upload.DATA_UPLOAD].access == upload.ACCESS_USERS
    assert f"{DOMAIN}.collection" in hass_storage


async def test_delete_only_own_files(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_client: ClientSessionGenerator,
    hass_storage: dict[str, Any],
    tmp_path: Path,
) -> None:
    """Deleting asks once more with what goes, then takes the own files and the settings only."""
    hass.config.media_dirs = {"local": str(tmp_path)}
    base = await _fill(hass, tmp_path)
    _others(base)
    await hass.data[fetcher.DATA_FETCHER].async_set("http://media-fetcher:8099", "secret")
    await _remove(hass, setup_entry)

    client = await hass_client()
    flow = await start_repair_fix_flow(client, DOMAIN, leftovers.ISSUE_ID)
    confirm = await process_repair_fix_flow(client, flow["flow_id"], {"next_step_id": "delete"})
    assert confirm["type"] == FlowResultType.FORM
    assert confirm["step_id"] == "delete"
    assert confirm["description_placeholders"]["files"] == "1"
    assert confirm["description_placeholders"]["other"] == "2"
    # Nothing is deleted before the confirmation
    assert len(_audio(base)) == 2

    done = await process_repair_fix_flow(client, confirm["flow_id"], {})
    assert done["type"] == FlowResultType.CREATE_ENTRY
    assert _issue(hass) is None
    assert sorted(p.name for p in base.iterdir()) == [".albums", "extra.mp3", "notes.txt"]
    assert [p.name for p in (base / ".albums").iterdir()] == ["holiday.png"]
    for key in ("collection", "upload", "fetcher"):
        assert f"{DOMAIN}.{key}" not in hass_storage
    assert hass.data[fetcher.DATA_FETCHER].url is None
    assert hass.data[upload.DATA_UPLOAD].access == upload.ACCESS_OFF
    assert hass.data[collection.DATA_COLLECTION].files() == set()


async def test_delete_takes_the_empty_folder(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    tmp_path: Path,
) -> None:
    """With nothing of others in it, the folder goes as well."""
    hass.config.media_dirs = {"local": str(tmp_path)}
    base = await _fill(hass, tmp_path)
    await _remove(hass, setup_entry)
    found = await leftovers.async_delete(hass)
    assert len(found.files) == 1
    assert not base.exists()
    # Nothing is left now: the issue goes, and a second removal raises none
    await leftovers.async_offer(hass)
    assert _issue(hass) is None


async def test_nothing_left_no_issue(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    tmp_path: Path,
) -> None:
    """An empty library and default settings leave nothing to tell."""
    hass.config.media_dirs = {"local": str(tmp_path)}
    await _remove(hass, setup_entry)
    assert _issue(hass) is None


async def test_settings_alone_count(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    tmp_path: Path,
) -> None:
    """Without files, an open upload or a set address is still something left."""
    hass.config.media_dirs = {"local": str(tmp_path)}
    await hass.data[upload.DATA_UPLOAD].async_set(upload.ACCESS_LOCAL)
    await _remove(hass, setup_entry)
    issue = _issue(hass)
    assert issue is not None
    assert issue.translation_placeholders is not None
    assert issue.translation_placeholders["files"] == "0"
    assert issue.translation_placeholders["size"] == "0"


async def test_not_the_last_account(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    tmp_path: Path,
) -> None:
    """While another account remains, the library is in use: no issue."""
    hass.config.media_dirs = {"local": str(tmp_path)}
    await _fill(hass, tmp_path)
    second = entry_for(cloud.add_account("second", households=[{"id": "hh2", "name": "Zwei"}]))
    second.add_to_hass(hass)
    assert await hass.config_entries.async_setup(second.entry_id)
    await hass.async_block_till_done()
    await _remove(hass, setup_entry)
    assert _issue(hass) is None


async def test_set_up_again_finds_the_library(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_client: ClientSessionGenerator,
    tmp_path: Path,
) -> None:
    """Setting an account up again takes the issue away; a flow still open deletes nothing."""
    hass.config.media_dirs = {"local": str(tmp_path)}
    base = await _fill(hass, tmp_path)
    await _remove(hass, setup_entry)
    client = await hass_client()
    flow = await start_repair_fix_flow(client, DOMAIN, leftovers.ISSUE_ID)

    again = entry_for(cloud.main)
    again.add_to_hass(hass)
    assert await hass.config_entries.async_setup(again.entry_id)
    await hass.async_block_till_done()
    assert _issue(hass) is None
    assert len(hass.data[collection.DATA_COLLECTION].files()) == 1

    aborted = await process_repair_fix_flow(client, flow["flow_id"], {"next_step_id": "delete"})
    assert aborted["type"] == FlowResultType.ABORT
    assert aborted["reason"] == "set_up_again"
    assert len(_audio(base)) == 1

    # A flow begun while an account is loaded ends at once too
    fresh = LeftoversFlow()
    fresh.hass = hass
    result = await fresh.async_step_init()
    assert result["type"] == FlowResultType.ABORT

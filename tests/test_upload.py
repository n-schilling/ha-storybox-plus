"""Uploading into the library from other devices: the setting, the page and the endpoint."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import aiohttp
from pytest_homeassistant.common import MockConfigEntry, async_capture_events
from pytest_homeassistant.typing import ClientSessionGenerator, WebSocketGenerator

from homeassistant.core import HomeAssistant

from custom_components.storybox_plus import fetcher, upload
from custom_components.storybox_plus.const import DOMAIN

from .conftest import FakeCloud, PushChannels

HEADERS = {upload.HEADER: "1"}


async def _ask(client: Any, msg: dict[str, Any]) -> dict[str, Any]:
    await client.send_json_auto_id(msg)
    return await client.receive_json()


def _form(name: str = "Lied.mp3", content: bytes = b"ID3 song", title: str | None = None) -> Any:
    data = aiohttp.FormData(quote_fields=False)
    if title is not None:
        data.add_field("title", title)
    data.add_field("file", content, filename=name, content_type="audio/mpeg")
    return data


def _files(base: Path) -> list[str]:
    folder = base / "Storybox Plus"
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


async def test_access_setting(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_storage: dict[str, Any],
    hass_read_only_access_token: str,
) -> None:
    """Uploading starts off; the page switches it, and it is kept across restarts."""
    client = await hass_ws_client(hass)
    library = await _ask(client, {"type": f"{DOMAIN}/library"})
    assert library["result"]["upload_access"] == "off"
    overview = await _ask(client, {"type": f"{DOMAIN}/overview"})
    assert overview["result"]["upload_access"] == "off"
    answer = await _ask(client, {"type": f"{DOMAIN}/collection/access", "access": "local"})
    assert answer["result"] == {"upload_access": "local"}
    wrong = await _ask(client, {"type": f"{DOMAIN}/collection/access", "access": "all"})
    assert not wrong["success"]
    # Every signed-in user may ask whether uploading is open: the card hides while it is not
    reader = await hass_ws_client(hass, hass_read_only_access_token)
    assert (await _ask(reader, {"type": f"{DOMAIN}/upload/allowed"}))["result"] == {"allowed": True}
    await hass.data[upload.DATA_UPLOAD].async_set("off")
    assert (await _ask(reader, {"type": f"{DOMAIN}/upload/allowed"}))["result"] == {
        "allowed": False
    }
    await hass.data[upload.DATA_UPLOAD].async_set("local")
    await hass.async_block_till_done()
    settings = upload.UploadSettings(hass)
    await settings.async_load()
    assert settings.access == "local"
    hass_storage[f"{DOMAIN}.upload"] = {"version": 1, "data": {"access": "everybody"}}
    settings = upload.UploadSettings(hass)
    await settings.async_load()
    assert settings.access == "off"


async def test_off(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_client: ClientSessionGenerator,
    tmp_path: Path,
) -> None:
    """Switched off, there is neither page nor endpoint, not even for a user."""
    hass.config.media_dirs = {"local": str(tmp_path)}
    http = await hass_client()
    assert (await http.get(upload.URL)).status == 404
    response = await http.post(upload.URL, data=_form())
    assert response.status == 404
    assert (await response.json())["code"] == "off"
    assert _files(tmp_path) == []


async def test_users(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_client: ClientSessionGenerator,
    hass_client_no_auth: ClientSessionGenerator,
    tmp_path: Path,
) -> None:
    """Every signed-in user uploads; nobody without signing in, even from the home network."""
    hass.config.media_dirs = {"local": str(tmp_path)}
    await hass.data[upload.DATA_UPLOAD].async_set("users")
    events = async_capture_events(hass, upload.EVENT_ADDED)
    http = await hass_client()
    response = await http.post(upload.URL, data=_form(title="Gute Nacht"))
    assert response.status == 201, await response.text()
    body = await response.json()
    assert (body["title"], body["original"]) == ("Gute Nacht", "Lied.mp3")
    assert body["size"] == len(b"ID3 song")
    assert body["by"]
    # The file goes by its ID; the title lives in the store
    assert _files(tmp_path) == [f"{body['id']}.mp3"]
    await hass.async_block_till_done()
    assert events[0].data["id"] == body["id"]
    assert events[0].data["by"]

    anonymous = await hass_client_no_auth()
    refused = await anonymous.post(upload.URL, data=_form(), headers=HEADERS)
    assert refused.status == 403
    assert (await refused.json())["code"] == "not_allowed"
    # Nobody could use the page now: the address has none
    assert (await anonymous.get(upload.URL)).status == 404
    await hass.data[upload.DATA_UPLOAD].async_set("local")
    page = await anonymous.get(upload.URL)
    assert page.status == 200
    assert "X-Storybox-Upload" in await page.text()
    assert "frame-ancestors" in page.headers["Content-Security-Policy"]


async def test_local(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_client_no_auth: ClientSessionGenerator,
    tmp_path: Path,
) -> None:
    """Without signing in from the home network with the header; a file is titled after its name."""
    hass.config.media_dirs = {"local": str(tmp_path)}
    await hass.data[upload.DATA_UPLOAD].async_set("local")
    http = await hass_client_no_auth()
    # This machine itself is no device of the home network: a proxy could stand there
    refused = await http.post(upload.URL, data=_form(), headers=HEADERS)
    assert refused.status == 403
    with patch.object(upload, "_remote", return_value="192.168.1.20"):
        await _local_uploads(hass, http, tmp_path)


async def _local_uploads(hass: HomeAssistant, http: Any, tmp_path: Path) -> None:
    response = await http.post(upload.URL, data=_form("Morgen Lied.MP3"), headers=HEADERS)
    assert response.status == 201, await response.text()
    first = await response.json()
    assert first["title"] == "Morgen Lied"
    kept = [f"{first['id']}.mp3"]
    assert _files(tmp_path) == kept
    # The same title again is a second entry of its own
    again = await http.post(upload.URL, data=_form("Morgen Lied.mp3"), headers=HEADERS)
    second = await again.json()
    assert second["title"] == "Morgen Lied"
    assert second["id"] != first["id"]
    kept = sorted([*kept, f"{second['id']}.mp3"])
    # A form of another web page cannot send the header
    assert (await http.post(upload.URL, data=_form())).status == 403
    # Through Home Assistant Cloud never
    with patch.object(upload, "is_cloud_connection", return_value=True):
        assert (await http.post(upload.URL, data=_form(), headers=HEADERS)).status == 403
    # A foreign name pointed at Home Assistant (DNS rebinding) does not count
    foreign = {**HEADERS, "Host": "evil.example.com"}
    assert (await http.post(upload.URL, data=_form(), headers=foreign)).status == 403

    for form, status, code in (
        (_form("notes.txt"), 415, "not_audio"),
        (_form("leer.mp3", b""), 400, "empty_file"),
        (_form(title="x" * (upload.TITLE_READ_MAX + 1)), 400, "no_file"),
    ):
        answer = await http.post(upload.URL, data=form, headers=HEADERS)
        assert answer.status == status
        assert (await answer.json())["code"] == code
    no_file = aiohttp.FormData()
    no_file.add_field("title", "x")
    answer = await http.post(upload.URL, data=no_file, headers=HEADERS)
    assert (await answer.json())["code"] == "no_file"
    answer = await http.post(upload.URL, data=b"plain", headers=HEADERS)
    assert (await answer.json())["code"] == "no_file"
    # Too large by its declared length, before anything is read
    with patch.object(upload, "MEDIA_MAX_BYTES", 4), patch.object(upload, "FORM_OVERHEAD", 0):
        answer = await http.post(upload.URL, data=_form(), headers=HEADERS)
    assert (answer.status, (await answer.json())["code"]) == (413, "too_large")
    # Too large while it arrives, when the declared length was less
    with patch.object(upload, "MEDIA_MAX_BYTES", 4):
        answer = await http.post(upload.URL, data=_form(), headers=HEADERS)
    assert answer.status == 413
    # A disk that is almost full
    with patch.object(upload.collection, "FREE_MIN_BYTES", 2**62):
        answer = await http.post(upload.URL, data=_form(), headers=HEADERS)
    assert (answer.status, (await answer.json())["code"]) == (507, "no_space")
    # More uploads at once than allowed: the next one is told to come back
    with patch.object(upload, "UPLOADS_AT_ONCE", 0):
        answer = await http.post(upload.URL, data=_form(), headers=HEADERS)
    assert (answer.status, (await answer.json())["code"]) == (503, "busy")
    # A sender that stops sending
    with patch.object(upload, "_stalls", side_effect=TimeoutError):
        answer = await http.post(upload.URL, data=_form(), headers=HEADERS)
    assert (answer.status, (await answer.json())["code"]) == (408, "stalled")
    # Nothing half is left behind
    assert _files(tmp_path) == kept
    # A folder that cannot be written answers with its own code, early or late
    with patch.object(upload.collection, "check_space", side_effect=PermissionError("ro")):
        answer = await http.post(upload.URL, data=_form(), headers=HEADERS)
    assert (answer.status, (await answer.json())["code"]) == (500, "write_failed")
    with patch.object(upload, "_open", side_effect=PermissionError("read-only")):
        answer = await http.post(upload.URL, data=_form(), headers=HEADERS)
    assert (answer.status, (await answer.json())["code"]) == (500, "write_failed")
    with patch.object(upload.collection, "_finish", side_effect=OSError("disk full")):
        answer = await http.post(upload.URL, data=_form(), headers=HEADERS)
    assert (answer.status, (await answer.json())["code"]) == (500, "write_failed")
    assert _files(tmp_path) == kept


async def test_leftovers(hass: HomeAssistant, tmp_path: Path) -> None:
    """What an upload cut off by a restart left behind goes at the next start."""
    hass.config.media_dirs = {"local": str(tmp_path)}
    folder = tmp_path / "Storybox Plus"
    folder.mkdir()
    (folder / ".upload-abc.mp3").write_bytes(b"half")
    (folder / "Lied.mp3").write_bytes(b"whole")
    hass.data.pop(upload.DATA_UPLOAD, None)
    hass.data.pop(upload.collection.DATA_COLLECTION, None)
    with patch.object(hass, "http", MagicMock()):
        await upload.async_setup_upload(hass)
    assert _files(tmp_path) == ["Lied.mp3"]
    assert upload.collection.remove_partial(tmp_path / "nothing") == 0


def test_who(hass: HomeAssistant) -> None:
    """Without signing in only an address of the home network counts."""

    def request(remote: str | None, host: str = "192.168.1.5:8123") -> Any:
        req = MagicMock()
        req.get.return_value = None
        req.headers = HEADERS
        req.remote = remote
        req.host = host
        return req

    assert upload.who(hass, request("192.168.1.20"), "local") == "192.168.1.20"
    assert upload.who(hass, request("fd00::5"), "local") == "fd00::5"
    assert upload.who(hass, request("8.8.8.8"), "local") is None
    assert upload.who(hass, request(None), "local") is None
    assert upload.who(hass, request("192.168.1.20"), "users") is None
    # Neither this machine nor the apps' network: a proxy or tunnel there passes on anybody
    assert upload.who(hass, request("127.0.0.1"), "local") is None
    assert upload.who(hass, request("::1"), "local") is None
    assert upload.who(hass, request("172.30.33.4"), "local") is None
    # Home Assistant named by an address or one of its own names only
    hass.config.internal_url = "http://ha.home.lan:8123"
    for host in ("[fd00::1]:8123", "homeassistant.local:8123", "HA.home.lan", "10.0.0.2"):
        assert upload.who(hass, request("192.168.1.20", host), "local") == "192.168.1.20", host
    for host in ("evil.example.com", "ha.home.lan.evil.example.com:8123"):
        assert upload.who(hass, request("192.168.1.20", host), "local") is None, host
    hass.config.internal_url = None
    assert upload.who(hass, request("192.168.1.20", "ha.home.lan"), "local") is None
    user = MagicMock(is_active=True, name="x")
    user.name = "Oma"
    signed_in = request("8.8.8.8")
    signed_in.get.return_value = user
    assert upload.who(hass, signed_in, "users") == "Oma"
    assert upload.who(hass, signed_in, "off") is None


async def test_fetcher_setting(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """Without the Supervisor the page sets where the Media Fetcher app answers; never sees the token."""
    client = await hass_ws_client(hass)
    overview = await _ask(client, {"type": f"{DOMAIN}/overview"})
    assert overview["result"]["fetcher_setting"] == {"url": None, "token": False}
    set_ = {"type": f"{DOMAIN}/fetcher/set", "url": "http://media-fetcher", "token": "secret"}
    answer = await _ask(client, set_)
    assert answer["result"] == {
        "fetcher_setting": {"url": "http://media-fetcher:8099", "token": True}
    }
    # Left out, the token stays; empty, it goes
    kept = await _ask(client, {"type": f"{DOMAIN}/fetcher/set", "url": "http://media-fetcher:9000"})
    assert kept["result"]["fetcher_setting"] == {"url": "http://media-fetcher:9000", "token": True}
    assert hass.data[fetcher.DATA_FETCHER].token == "secret"
    gone = await _ask(
        client, {"type": f"{DOMAIN}/fetcher/set", "url": "http://media-fetcher:9000", "token": ""}
    )
    assert gone["result"]["fetcher_setting"]["token"] is False
    wrong = await _ask(client, {"type": f"{DOMAIN}/fetcher/set", "url": "https://media-fetcher"})
    assert wrong["error"]["code"] == "invalid_url"
    assert "secret" not in str(await _ask(client, {"type": f"{DOMAIN}/overview"}))
    # With the Supervisor it finds the app itself: nothing to set, nothing shown
    hass.config.components.add("hassio")
    overview = await _ask(client, {"type": f"{DOMAIN}/overview"})
    assert overview["result"]["fetcher_setting"] is None
    refused = await _ask(client, {"type": f"{DOMAIN}/fetcher/set", "url": None})
    assert refused["error"]["code"] == "not_supported"

"""Saving a file of the library in another format, converted by Home Assistant's ffmpeg."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import ClientSessionGenerator, WebSocketGenerator

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.storybox_plus import export
from custom_components.storybox_plus.const import DOMAIN

from .conftest import FakeCloud, PushChannels
from .test_websocket import _upload

# Stands in for ffmpeg: notes its arguments, writes the input with a mark to the
# last argument; a source named "broken" fails, one named "slow" hangs
FAKE_FFMPEG = f"""#!{sys.executable}
import pathlib, sys, time
args = sys.argv[1:]
pathlib.Path(__file__).with_suffix(".args").write_text("\\n".join(args))
source = pathlib.Path(args[args.index("-i") + 1])
data = source.read_bytes()
if b"broken" in data:
    pathlib.Path(args[-1]).write_bytes(b"half")
    print("Invalid data found when processing input", file=sys.stderr)
    sys.exit(1)
if b"slow" in data:
    pathlib.Path(args[-1]).write_bytes(b"half")
    time.sleep(30)
pathlib.Path(args[-1]).write_bytes(b"converted:" + data)
"""


async def _ask(client: Any, msg: dict[str, Any]) -> dict[str, Any]:
    await client.send_json_auto_id(msg)
    return await client.receive_json()


@pytest.fixture
def ffmpeg(tmp_path: Path) -> Path:
    """A fake ffmpeg as Home Assistant's, and the converted files in a folder of the test."""
    script = tmp_path / "bin" / "ffmpeg"
    script.parent.mkdir()
    script.write_text(FAKE_FFMPEG)
    script.chmod(0o755)
    return script


async def _library_file(
    hass: HomeAssistant, client: Any, hass_client: ClientSessionGenerator, data: bytes
) -> str:
    file_id = await _upload(hass_client, "Gute Nacht.mp3", data)
    added = await _ask(
        client, {"type": f"{DOMAIN}/collection/add", "file_id": file_id, "title": "Schlaf/lied"}
    )
    assert added["success"], added
    return str(added["result"]["collection"][0]["id"])


async def test_export_converts_and_hands_out(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_client: ClientSessionGenerator,
    hass_client_no_auth: ClientSessionGenerator,
    tmp_path: Path,
    ffmpeg: Path,
) -> None:
    """A file is converted once, saved under its title, and gone after ten minutes."""
    hass.config.media_dirs = {"local": str(tmp_path / "media")}
    exports = hass.data[export.DATA_EXPORT]
    exports.base = tmp_path / "export"
    client = await hass_ws_client(hass)
    item_id = await _library_file(hass, client, hass_client, b"ID3 lullaby")

    with (
        patch.object(export.shutil, "which", return_value=str(ffmpeg)),
        patch.object(export, "async_call_later") as later,
    ):
        answer = await _ask(
            client, {"type": f"{DOMAIN}/collection/export", "item_id": item_id, "format": "m4a"}
        )
        assert answer["success"], answer
        again = await _ask(
            client, {"type": f"{DOMAIN}/collection/export", "item_id": item_id, "format": "m4a"}
        )
    url = answer["result"]["url"]
    assert answer["result"]["name"] == "Schlaf_lied.m4a"
    # Asked again, the same file is handed out without converting anew
    assert again["result"]["url"].split("?")[0] == url.split("?")[0]
    assert len(list(exports.base.iterdir())) == 1

    args = ffmpeg.with_suffix(".args").read_text().split("\n")
    assert args[args.index("-protocol_whitelist") + 1] == "file"
    assert args[args.index("-map") + 1] == "0:a:0"
    assert "title=Schlaf/lied" in args
    assert args[args.index("-c:a") + 1] == "aac"

    # The signed address works without signing in; the bare one does not
    response = await (await hass_client_no_auth()).get(url)
    assert response.status == 200
    assert await response.read() == b"converted:ID3 lullaby"
    assert response.headers["Content-Type"] == "audio/mp4"
    assert response.headers["Content-Disposition"] == (
        "attachment; filename=\"Schlaf_lied.m4a\"; filename*=UTF-8''Schlaf_lied.m4a"
    )
    bare = await (await hass_client_no_auth()).get(url.split("?")[0])
    assert bare.status == 401

    # Ten minutes later the file is deleted; a second call finds nothing left
    (call,) = later.call_args_list
    assert call.args[1] == export.KEEP_SECONDS
    call.args[2](dt_util.utcnow())
    call.args[2](dt_util.utcnow())
    await hass.async_block_till_done()
    assert list(exports.base.iterdir()) == []
    gone = await (await hass_client()).get(url)
    assert gone.status == 404


async def test_export_refusals(
    hass: HomeAssistant,
    cloud: FakeCloud,
    push: PushChannels,
    setup_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_client: ClientSessionGenerator,
    tmp_path: Path,
    ffmpeg: Path,
) -> None:
    """Unknown files and formats, a missing ffmpeg and a failing or hanging one are named."""
    hass.config.media_dirs = {"local": str(tmp_path / "media")}
    exports = hass.data[export.DATA_EXPORT]
    exports.base = tmp_path / "export"
    client = await hass_ws_client(hass)
    broken = await _library_file(hass, client, hass_client, b"broken")
    slow = await _library_file(hass, client, hass_client, b"slow")

    def ask(item_id: str, fmt: str = "mp3") -> dict[str, Any]:
        return {"type": f"{DOMAIN}/collection/export", "item_id": item_id, "format": fmt}

    assert (await _ask(client, ask("nope")))["error"]["code"] == "unknown_item"
    assert (await _ask(client, ask(broken, "exe")))["error"]["code"] == "invalid_format"
    with patch.object(export.shutil, "which", return_value=None):
        assert (await _ask(client, ask(broken)))["error"]["code"] == "no_ffmpeg"
    with patch.object(export.shutil, "which", return_value=str(ffmpeg)):
        assert (await _ask(client, ask(broken)))["error"]["code"] == "convert_failed"
        with patch.object(export, "CONVERT_SECONDS", 0.5):
            assert (await _ask(client, ask(slow, "wav")))["error"]["code"] == "convert_failed"
        # Nothing half made is left behind
        assert list(exports.base.iterdir()) == []
        with patch.object(export.collection.shutil, "disk_usage") as usage:
            usage.return_value.free = 0
            assert (await _ask(client, ask(broken, "flac")))["error"]["code"] == "no_space"
        with patch.object(exports, "_async_run", side_effect=PermissionError("read-only")):
            assert (await _ask(client, ask(broken)))["error"]["code"] == "convert_failed"


async def test_export_uses_the_ffmpeg_integrations_binary(hass: HomeAssistant) -> None:
    """The ffmpeg integration's binary counts; without it, ffmpeg from the path."""
    exports = export.Exports(hass)
    with patch.object(export.shutil, "which", return_value="/usr/bin/x") as which:
        assert exports.binary() == "/usr/bin/x"
        hass.data["ffmpeg"] = type("Manager", (), {"binary": "/opt/ffmpeg"})()
        exports.binary()
    assert [c.args[0] for c in which.call_args_list] == ["ffmpeg", "/opt/ffmpeg"]


def test_file_names() -> None:
    """Characters a file system refuses become underscores; an empty title is "audio"."""
    assert export.file_name('A: "b"/c?', "mp3") == "A_ _b__c_.mp3"
    assert export.file_name("  ", "wav") == "audio.wav"
    assert export._disposition("Schäfchen.mp3") == (
        "attachment; filename=\"Sch_fchen.mp3\"; filename*=UTF-8''Sch%C3%A4fchen.mp3"
    )


async def test_setup_clears_leftovers(hass: HomeAssistant, tmp_path: Path) -> None:
    """Files left by an earlier run are deleted at start."""
    with patch.object(export.tempfile, "gettempdir", return_value=str(tmp_path)):
        left = tmp_path / f"{DOMAIN}-export" / "old.mp3"
        left.parent.mkdir()
        left.write_bytes(b"old")
        hass.http = MagicMock()
        await export.async_setup_export(hass)
        await export.async_setup_export(hass)
    assert not left.parent.exists()
    hass.http.register_view.assert_called_once()

"""No real radio or compiler operations in these tests."""
import json
import os
from pathlib import Path
import signal

import pytest

from chatnet import wifi_radio


def test_radio_rejects_unsupported_platform_before_creating_state(monkeypatch, tmp_path):
    monkeypatch.setattr(wifi_radio.sys, "platform", "linux")
    target = tmp_path / "uncreated"
    with pytest.raises(ValueError, match="macOS"):
        wifi_radio.radio_operation(state_dir=target)
    assert not target.exists()


def test_channel_requires_explicit_disassociation_before_any_process(monkeypatch, tmp_path):
    monkeypatch.setattr(wifi_radio.sys, "platform", "darwin")
    monkeypatch.setattr(wifi_radio, "_run", lambda *a, **k: pytest.fail("must not run"))
    target = tmp_path / "uncreated"
    with pytest.raises(ValueError, match="allow_disassociate"):
        wifi_radio.radio_operation("channel", channel=11, state_dir=target)
    assert not target.exists()


def test_invalid_interface_is_rejected_before_process(monkeypatch, tmp_path):
    monkeypatch.setattr(wifi_radio.sys, "platform", "darwin")
    monkeypatch.setattr(wifi_radio, "_run", lambda *a, **k: pytest.fail("must not run"))
    with pytest.raises(ValueError, match="interface"):
        wifi_radio.radio_operation(interface="en1;other", state_dir=tmp_path)


def test_status_helper_stays_private_and_does_not_request_channel_change(monkeypatch, tmp_path):
    monkeypatch.setattr(wifi_radio.sys, "platform", "darwin")
    seen = []

    def fake_run(argv, *, env, timeout):
        seen.append((argv, env, timeout))
        if argv[0] == "/usr/bin/swiftc":
            Path(argv[-1]).write_bytes(b"synthetic executable placeholder")
            return b""
        return json.dumps({"interface": "en1", "power_on": True, "ssid": None}).encode()

    monkeypatch.setattr(wifi_radio, "_run", fake_run)
    result = wifi_radio.radio_operation(state_dir=tmp_path)
    assert result["ssid"] is None
    assert len(seen) == 2
    assert seen[-1][0][-2:] == ["status", "en1"]
    assert seen[0][2] == 40
    assert seen[-1][2] == 12
    build = tmp_path / "radio-helper"
    assert build.stat().st_mode & 0o777 == 0o700
    assert next(build.glob("*.swift")).stat().st_mode & 0o777 == 0o600
    assert next(build.glob("*.bin")).stat().st_mode & 0o777 == 0o700
    assert Path(seen[0][1]["TMPDIR"]).is_relative_to(tmp_path)


def test_cache_reader_rejects_fifo_without_waiting(tmp_path):
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo, 0o600)
    with pytest.raises(ValueError, match="regular file"):
        wifi_radio._read_cache(fifo, 64)


def test_changed_cached_binary_is_not_executed(monkeypatch, tmp_path):
    monkeypatch.setattr(wifi_radio.sys, "platform", "darwin")
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        if argv[0] == "/usr/bin/swiftc":
            Path(argv[-1]).write_bytes(b"fixture binary")
            return b""
        return b"{}"

    monkeypatch.setattr(wifi_radio, "_run", fake_run)
    wifi_radio.radio_operation(state_dir=tmp_path)
    next((tmp_path / "radio-helper").glob("*.bin")).write_bytes(b"changed binary")
    with pytest.raises(ValueError, match="identity mismatch"):
        wifi_radio.radio_operation(state_dir=tmp_path)
    assert len(calls) == 2


def test_keyboard_interrupt_stops_new_process_group(monkeypatch):
    class Process:
        pid = 1234567
        returncode = None
        calls = 0

        def poll(self):
            return self.returncode

        def communicate(self, timeout):
            self.calls += 1
            if self.calls == 1:
                raise KeyboardInterrupt
            self.returncode = -signal.SIGTERM
            return b"", b""

    process = Process()
    killed = []
    monkeypatch.setattr(wifi_radio.subprocess, "Popen", lambda *a, **kw: process)
    monkeypatch.setattr(wifi_radio.os, "killpg", lambda pid, sig: killed.append((pid, sig)))
    with pytest.raises(KeyboardInterrupt):
        wifi_radio._run(["fixture"])
    assert killed == [(process.pid, signal.SIGTERM)]
    assert process.returncode == -signal.SIGTERM

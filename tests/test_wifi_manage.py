"""Public management contracts, input boundaries and real child cleanup."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from types import SimpleNamespace
from unittest.mock import Mock

from click.testing import CliRunner
import pytest

from chatnet.cli import main
from chatnet import wifi_manage as api
from chatnet.wifi_common import WifiError, run_command


@pytest.fixture
def backend(monkeypatch):
    obj = SimpleNamespace(
        interfaces=Mock(return_value=[{"interface": "wlan0"}]),
        status=Mock(return_value={"interface": "wlan0", "connected": False, "ssid": None}),
        scan=Mock(return_value=[{"ssid": "LAB-EXAMPLE", "bssid": None}]),
        profiles=Mock(return_value=[]),
        connect=Mock(return_value={"status": "connected", "internet_verified": False}),
        disconnect=Mock(return_value={"status": "disconnected"}),
    )
    monkeypatch.setattr(api, "_backend", lambda: obj)
    return obj


def test_select_only_wireless_interface_and_preserve_unknown_identity(backend):
    assert api.wifi_status()["ssid"] is None
    backend.status.assert_called_once_with("wlan0")
    backend.interfaces.return_value.append({"interface": "wlan1"})
    with pytest.raises(WifiError, match="Multiple"):
        api.scan_wifi()
    assert not backend.scan.called


@pytest.mark.parametrize("arguments", [
    {}, {"ssid": "LAB-EXAMPLE", "profile": "lab"},
    {"ssid": "a" * 33}, {"ssid": "lab\nname"},
    {"profile": "lab", "password": "Example-test-2026"},
    {"profile": "lab", "bssid": "02:00:00:00:00:01"},
    {"ssid": "LAB-EXAMPLE", "password": ""},
    {"ssid": "LAB-EXAMPLE", "password": "bad\u0085secret"},
    {"ssid": "LAB-EXAMPLE", "password": "Example-test-2026", "open_network": True},
    {"ssid": "LAB-EXAMPLE", "bssid": "ff:ff:ff:ff:ff:ff"},
    {"ssid": "LAB-EXAMPLE", "timeout": 0},
])
def test_invalid_connection_does_not_reach_system(backend, arguments):
    with pytest.raises(WifiError):
        api.connect_wifi("wlan0", **arguments)
    assert not backend.connect.called


def test_python_connect_exact_target_and_disconnect_requires_explicit_interface(backend):
    api.connect_wifi("wlan0", ssid="LAB-EXAMPLE", password="Example-test-2026", bssid="020000000001")
    assert backend.connect.call_args.kwargs["bssid"] == "02:00:00:00:00:01"
    with pytest.raises(WifiError):
        api.disconnect_wifi(None)
    assert not backend.disconnect.called


def test_public_api_leaves_security_specific_password_length_to_backend(backend):
    api.connect_wifi("wlan0", ssid="LAB-EXAMPLE", password="x")
    assert backend.connect.call_args.kwargs["password"] == "x"
    with pytest.raises(WifiError):
        api.connect_wifi("wlan0", ssid="LAB-EXAMPLE", password="x" * 1025)


def test_cli_stdin_password_is_not_echoed_or_interpreted_as_a_list(backend):
    result = CliRunner().invoke(main, ["wifi", "connect", "--ssid", "LAB-EXAMPLE", "--password-stdin", "-I"],
                                input="Example-test-2026\nSecond-test-2026\n")
    assert result.exit_code == 0, result.output
    assert backend.connect.call_count == 1
    assert backend.connect.call_args.kwargs["password"] == "Example-test-2026"
    assert "Example-test" not in result.output


def test_cli_missing_credentials_noninteractive_does_not_prompt(backend):
    backend.connect.side_effect = WifiError("credentials_required", "Passphrase required")
    result = CliRunner().invoke(main, ["wifi", "connect", "--ssid", "LAB-EXAMPLE", "-I"],
                                env={"CHATARCH_AUTO_PROMPT": "0"})
    assert result.exit_code != 0
    assert backend.connect.call_count == 1


def test_cli_surfaces_owned_profile_cleanup_failure(backend):
    error = WifiError("command_timeout", "Connection timed out")
    error.created_profile_cleanup_failed = True
    error.created_profile_uuid = "12345678-1234-1234-1234-123456789abc"
    backend.connect.side_effect = error
    result = CliRunner().invoke(main, ["wifi", "connect", "--profile", "lab", "-I"])
    assert result.exit_code != 0
    assert "cleanup is incomplete" in result.output
    assert error.created_profile_uuid in result.output


def test_cli_cannot_report_unverified_identity_as_success(backend):
    backend.connect.return_value = {"status": "association_unverified", "after": {"ssid": None}}
    result = CliRunner().invoke(main, ["wifi", "connect", "--profile", "lab", "-I"])
    assert result.exit_code == 2
    assert json.loads(result.output)["after"]["ssid"] is None
    backend.disconnect.return_value = {"status": "disassociation_unverified"}
    result = CliRunner().invoke(main, ["wifi", "disconnect", "--interface", "wlan0"])
    assert result.exit_code == 2


def test_unknown_platform_capabilities_are_honest(monkeypatch):
    monkeypatch.setattr(api.sys, "platform", "win32")
    assert api.wifi_capabilities()["available"] is False
    with pytest.raises(WifiError):
        api.wifi_status("Wi-Fi")


def test_real_runner_stdin_transport_and_sanitized_failure():
    assert run_command([sys.executable, "-c", "import sys; print(len(sys.stdin.read()))"], input_text="Example-test-2026").strip() == "17"
    with pytest.raises(WifiError) as info:
        run_command([sys.executable, "-c", "import sys; print(sys.stdin.read(), file=sys.stderr); sys.exit(4)"], input_text="Example-test-2026")
    assert info.value.returncode == 4
    assert "Example-test" not in str(info.value)


def test_real_runner_timeout_and_output_bound():
    started = time.monotonic()
    with pytest.raises(WifiError) as info:
        run_command([sys.executable, "-c", "import time; time.sleep(30)"], timeout=0.1)
    assert info.value.code == "command_timeout"
    assert time.monotonic() - started < 3
    with pytest.raises(WifiError) as info:
        run_command([sys.executable, "-c", "import os; [os.write(2,b'x'*65536) for _ in range(40)]"])
    assert info.value.code == "output_limit"


def test_cli_sigterm_cleans_owned_child(tmp_path):
    child_file = tmp_path / "child.pid"
    child = "import os,sys,time; from pathlib import Path; Path(sys.argv[1]).write_text(str(os.getpid())); time.sleep(30)"
    program = "\n".join([
        "import sys", "sys.path.insert(0, " + repr(str(Path(__file__).resolve().parents[1] / "src")) + ")",
        "from chatnet.cli import main", "from chatnet import wifi_manage", "from chatnet.wifi_common import run_command",
        "wifi_manage.wifi_status=lambda interface: run_command([sys.executable,'-c'," + repr(child) + "," + repr(str(child_file)) + "],timeout=30)",
        "main(['wifi','status','--interface','wlan0'])",
    ])
    parent = subprocess.Popen([sys.executable, "-c", program], stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    pid = None
    try:
        deadline = time.monotonic() + 5
        while not child_file.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert child_file.exists()
        pid = int(child_file.read_text())
        parent.send_signal(signal.SIGTERM)
        assert parent.wait(timeout=5) == 143
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)
    finally:
        if parent.poll() is None:
            os.killpg(parent.pid, signal.SIGKILL)
            parent.wait(timeout=5)
        if pid is not None:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        parent.communicate(timeout=5)

"""CoreWLAN adapter tests use synthetic identities and never change a radio."""
import hashlib
import json
import os
from pathlib import Path

import pytest

from chatnet import wifi_macos as api
from chatnet.wifi_common import WifiError


SSID = "LAB-SYNTHETIC"
BSSID = "02:00:00:00:00:01"


@pytest.fixture(autouse=True)
def macos(monkeypatch):
    monkeypatch.setattr(api.sys, "platform", "darwin")


@pytest.fixture
def transport(monkeypatch):
    calls, answers = [], []
    monkeypatch.setattr(api, "_helper", lambda timeout: (Path("/private/synthetic-helper"), {"CACHE": "synthetic"}))

    def run(argv, **kwargs):
        calls.append((argv, kwargs))
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return json.dumps(answer)

    monkeypatch.setattr(api, "_run", run)
    return calls, answers


def snapshot(connected=False, ssid=None, bssid=None):
    return {"interface": "en9", "connected": connected, "ssid": ssid, "bssid": bssid,
            "profile": None, "power_on": True,
            "identity_visibility": {"ssid": "known" if ssid else "unknown", "bssid": "known" if bssid else "unknown"},
            "internet_checked": False}


def test_capabilities_and_non_macos_rejection(monkeypatch):
    monkeypatch.setattr(api, "interfaces", lambda: [{"interface": "en9"}])
    result = api.capabilities()
    assert result["backend"] == "corewlan"
    assert result["available"] is True
    assert set(result) >= {"platform", "operations", "dependencies", "limitations"}
    monkeypatch.setattr(api.sys, "platform", "linux")
    assert api.capabilities()["available"] is False
    monkeypatch.setattr(api, "_helper", lambda **kwargs: pytest.fail("must not prepare on Linux"))
    with pytest.raises(WifiError) as info:
        api.status("en9")
    assert info.value.code == "unsupported_platform"


def test_capabilities_require_visible_hardware_and_working_helper(monkeypatch):
    monkeypatch.setattr(api, "interfaces", lambda: [])
    result = api.capabilities()
    assert result["available"] is False and result["platform_supported"] is True
    assert result["error_code"] == "interface_unavailable"

    def unavailable():
        raise WifiError("backend_unavailable", "Required system tool is unavailable")

    monkeypatch.setattr(api, "interfaces", unavailable)
    result = api.capabilities()
    assert result["available"] is False and result["error_code"] == "backend_unavailable"


def test_unknown_status_stays_unknown_and_interface_is_explicit(transport):
    calls, answers = transport
    answers.append({"ok": True, "data": snapshot(True)})
    result = api.status("en9")
    assert result["connected"] is True and result["ssid"] is None and result["bssid"] is None
    assert result["profile"] is None and result["identity_visibility"]["ssid"] == "unknown"
    assert json.loads(calls[0][1]["input_text"]) == {"operation": "status", "interface": "en9"}
    with pytest.raises(WifiError):
        api.status("en9;unexpected")
    assert len(calls) == 1


def test_password_only_in_stdin_and_unknown_after_is_unverified(transport):
    calls, answers = transport
    answers.append({"ok": True, "data": {"status": "association_unverified", "after": snapshot(True),
                                          "target_identity_verified": False, "internet_checked": False}})
    secret = "SYNTHETIC-test-password"
    result = api.connect("en9", ssid=SSID, password=secret, bssid=BSSID)
    argv, kwargs = calls[0]
    assert secret not in repr(argv) and secret not in repr(kwargs["env"])
    assert json.loads(kwargs["input_text"])["password"] == secret
    assert result["status"] == "association_unverified"
    assert result["after"]["ssid"] is None and result["target_identity_verified"] is False
    assert secret not in json.dumps(result) and result["internet_checked"] is False


def test_helper_error_message_cannot_echo_secret(transport):
    _, answers = transport
    answers.append({"ok": False, "code": "association_failed", "message": "SYNTHETIC-SECRET"})
    with pytest.raises(WifiError) as info:
        api.connect("en9", ssid=SSID, password="SYNTHETIC-SECRET")
    assert info.value.code == "association_failed"
    assert "SYNTHETIC-SECRET" not in str(info.value)


def test_password_uses_utf8_byte_boundary_and_accepts_short_sae_input(transport):
    calls, answers = transport
    for password in ("s", "é" * 512):
        answers.append({"ok": True, "data": {"status": "association_unverified", "after": snapshot(True)}})
        api.connect("en9", ssid=SSID, password=password)
        assert json.loads(calls[-1][1]["input_text"])["password"] == password
    for password in ("", "é" * 512 + "x"):
        with pytest.raises(WifiError) as info:
            api.connect("en9", ssid=SSID, password=password)
        assert info.value.code == "invalid_password"
    assert len(calls) == 2


def test_password_rejects_every_unicode_control_before_system(transport):
    calls, _ = transport
    for value in (*range(0x20), *range(0x7F, 0xA0)):
        with pytest.raises(WifiError) as info:
            api.connect("en9", ssid=SSID, password="SYNTHETIC" + chr(value) + "test")
        assert info.value.code == "invalid_password"
    assert not calls


@pytest.mark.parametrize("kwargs", [
    {}, {"ssid": SSID, "profile": SSID}, {"ssid": "x" * 33, "open_network": True},
    {"ssid": "\ud800", "open_network": True}, {"ssid": SSID, "password": "\ud800"},
    {"ssid": SSID, "password": "x\nsecret"},
    {"ssid": SSID, "password": "SYNTHETIC-test", "open_network": True},
    {"ssid": SSID, "open_network": "yes"},
    {"ssid": SSID, "open_network": True, "bssid": "not-a-mac"},
    {"ssid": SSID, "open_network": True, "timeout": True},
    {"profile": SSID, "password": "SYNTHETIC-test"}, {"profile": SSID, "bssid": BSSID},
])
def test_invalid_request_never_reaches_system(monkeypatch, kwargs):
    monkeypatch.setattr(api, "_request", lambda *args, **values: pytest.fail("invalid request reached CoreWLAN"))
    with pytest.raises(WifiError):
        api.connect("en9", **kwargs)


def test_no_credential_does_not_guess_or_use_keychain(transport):
    calls, answers = transport
    answers.append({"ok": True, "data": snapshot(False)})
    with pytest.raises(WifiError) as info:
        api.connect("en9", ssid=SSID, timeout=1)
    assert info.value.code == "credentials_required"
    assert len(calls) == 1 and calls[0][1]["timeout"] <= 1
    assert json.loads(calls[0][1]["input_text"])["operation"] == "status"


def test_already_associated_does_not_validate_another_password(transport):
    _, answers = transport
    answers.append({"ok": True, "data": snapshot(True, SSID, BSSID)})
    result = api.connect("en9", ssid=SSID)
    assert result["status"] == "already_connected"
    assert result["internet_checked"] is False


def test_open_requires_explicit_choice_and_scan_filter_is_exact(transport):
    calls, answers = transport
    answers.append({"ok": True, "data": {"status": "connected", "after": snapshot(True, SSID, BSSID)}})
    api.connect("en9", ssid=SSID, open_network=True)
    assert json.loads(calls[0][1]["input_text"])["open_network"] is True
    answers.append({"ok": True, "data": [{"interface": "en9", "ssid": None, "bssid": None}]})
    assert api.scan("en9", SSID)[0]["ssid"] is None
    assert json.loads(calls[1][1]["input_text"])["ssid"] == SSID


def test_saved_profile_normal_os_request_and_partial_identity(monkeypatch):
    requests, native = [], []

    def request(operation, interface, **kwargs):
        requests.append((operation, kwargs))
        if operation == "profiles":
            return [{"profile": SSID, "ssid": SSID}]
        return snapshot(False) if len(requests) == 2 else snapshot(True)

    monkeypatch.setattr(api, "_request", request)
    monkeypatch.setattr(api, "_run", lambda argv, **kwargs: native.append((argv, kwargs)) or "")
    result = api.connect("en9", profile=SSID, timeout=1)
    assert native[0][0] == ["/usr/sbin/networksetup", "-setairportnetwork", "en9", SSID]
    assert "input_text" not in native[0][1]
    assert all(0 < kwargs["timeout"] <= 1 for _, kwargs in requests)
    assert 0 < native[0][1]["timeout"] <= 1
    assert result["status"] == "association_unverified" and result["after"]["ssid"] is None


def test_saved_profile_exit_zero_error_is_rejected(monkeypatch):
    monkeypatch.setattr(api, "_profiles", lambda *a, **k: [{"profile": SSID}])
    monkeypatch.setattr(api, "_request", lambda *a, **k: snapshot(False))
    monkeypatch.setattr(api, "_run", lambda *a, **k: "Failed to join network. Error: -3900\n")
    with pytest.raises(WifiError) as info:
        api.connect("en9", profile=SSID)
    assert info.value.code == "saved_profile_failed"


def test_profile_budget_exhaustion_prevents_later_native_request(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(api.time, "monotonic", lambda: clock[0])

    def profiles(*args, **kwargs):
        clock[0] = 2
        return [{"profile": SSID}]

    monkeypatch.setattr(api, "_profiles", profiles)
    monkeypatch.setattr(api, "_request", lambda *a, **k: pytest.fail("deadline must stop subsequent status"))
    with pytest.raises(WifiError) as info:
        api.connect("en9", profile=SSID, timeout=1)
    assert info.value.code == "operation_timeout"


def test_profile_fallback_keeps_name_spacing_and_no_secrets(monkeypatch):
    def unavailable(*args, **kwargs):
        raise WifiError("profiles_unavailable", "not exposed")

    monkeypatch.setattr(api, "_request", unavailable)
    monkeypatch.setattr(api, "_run", lambda *a, **k: "Preferred networks on en9:\n\t LAB-SYNTHETIC \n")
    rows = api.profiles("en9")
    assert rows[0]["profile"] == " LAB-SYNTHETIC "
    assert rows[0]["credentials_available"] is None


def test_disconnect_retains_unverified_state_without_reconnect(transport):
    calls, answers = transport
    answers.append({"ok": True, "data": {"status": "disassociation_unverified", "after": snapshot(True)}})
    result = api.disconnect("en9")
    assert result["status"] == "disassociation_unverified"
    assert len(calls) == 1 and json.loads(calls[0][1]["input_text"])["operation"] == "disconnect"


@pytest.fixture
def compiler(monkeypatch, tmp_path):
    monkeypatch.setenv("CHATARCH_HOME", str(tmp_path / "chatarch"))
    calls = []

    def compile_only(argv, **kwargs):
        calls.append((argv, kwargs))
        Path(argv[-1]).write_bytes(b"synthetic executable, never run")
        return ""

    monkeypatch.setattr(api, "_run", compile_only)
    return calls


def test_cache_hash_receipt_permissions_and_reuse(compiler):
    binary, env = api._helper()
    assert binary.stat().st_mode & 0o777 == 0o700
    receipt = json.loads(binary.with_suffix(".json").read_text())
    assert receipt["binary_sha256"] == hashlib.sha256(binary.read_bytes()).hexdigest()
    assert receipt["source_sha256"] == hashlib.sha256(api.SWIFT_SOURCE.encode()).hexdigest()
    assert binary.with_suffix(".swift").stat().st_mode & 0o777 == 0o600
    assert binary.parent.stat().st_mode & 0o777 == 0o700
    assert all(Path(env[key]).is_relative_to(binary.parent) for key in ("TMPDIR", "CLANG_MODULE_CACHE_PATH", "SWIFT_MODULECACHE_PATH"))
    assert api._helper()[0] == binary and len(compiler) == 1
    binary.write_bytes(b"tampered")
    with pytest.raises(WifiError) as info:
        api._helper()
    assert info.value.code == "unsafe_cache" and len(compiler) == 1


@pytest.mark.parametrize("suffix", [".swift", ".bin", ".json"])
def test_cache_refuses_dangling_symlink_before_compilation(compiler, suffix):
    binary, _ = api._helper()
    path = binary.with_suffix(suffix)
    backup = path.with_name(path.name + ".test-backup")
    path.rename(backup)
    path.symlink_to(path.parent / "not-present")
    with pytest.raises(WifiError) as info:
        api._helper()
    assert info.value.code == "unsafe_cache" and len(compiler) == 1


@pytest.mark.parametrize("kind", ["symlink", "fifo", "public"])
def test_cache_rejects_nonregular_or_nonprivate_files(tmp_path, kind):
    path = tmp_path / "unsafe"
    if kind == "symlink":
        destination = tmp_path / "real"
        destination.write_bytes(b"synthetic")
        path.symlink_to(destination)
    elif kind == "fifo":
        os.mkfifo(path, 0o600)
    else:
        path.write_bytes(b"synthetic")
        path.chmod(0o644)
    with pytest.raises(WifiError) as info:
        api._cache_read(path, 100)
    assert info.value.code == "unsafe_cache"


def test_system_home_alias_canonicalized_but_child_symlink_rejected(monkeypatch, tmp_path):
    real = tmp_path / "real-home"
    real.mkdir()
    alias = tmp_path / "reported-home"
    alias.symlink_to(real, target_is_directory=True)
    monkeypatch.setattr(api.Path, "home", lambda: alias)
    cache = api._private_dir(alias / ".chatarch/state")
    assert cache == real / ".chatarch/state"
    (real / ".chatarch/escape").symlink_to(real, target_is_directory=True)
    with pytest.raises(WifiError):
        api._private_dir(alias / ".chatarch/escape/state")

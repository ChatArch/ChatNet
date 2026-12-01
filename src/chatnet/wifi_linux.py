"""NetworkManager client Wi-Fi adapter using public, bounded nmcli commands.

Only NetworkManager-managed infrastructure Wi-Fi is supported. New connections
are session-only profiles, autoconnect is disabled, and supplied secrets are
passed through a private anonymous fd with ``connection up passwd-file``.
Existing profiles are never edited or deleted. No secret properties are read.

References: https://networkmanager.dev/docs/api/latest/nmcli.html
and settings-802-11-wireless-security.html (psk-flags=2 means not-saved).
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
import inspect
import math
import os
import re
import shutil
import sys
import time
import uuid

from .wifi_common import WifiError, run_command

BACKEND = "networkmanager"
_ENV = {"LC_ALL": "C", "LANG": "C", "PAGER": "", "TERM": "dumb"}
_OPERATIONS = ["interfaces", "status", "scan", "profiles", "connect", "disconnect"]
_DEADLINE = ContextVar("chatnet_wifi_nm_deadline", default=None)
_LIMITATIONS = [
    "Requires a running NetworkManager and a managed, available Wi-Fi interface.",
    "New profiles are session-only, do not autoconnect, and do not save passwords.",
    "New networks require a visible SSID and support explicit open, WPA2-PSK, or SAE only.",
    "Enterprise networks require an existing configured profile; certificate policy is not changed.",
    "Binary SSIDs and control characters are unsupported by the nmcli text adapter.",
    "Supplying a password requires Linux memfd and /proc/self/fd; it never validates an already active password.",
    "An existing profile accepts a supplied password only when its secret policy is already not-saved.",
    "An OS activation can outlive a tool timeout; recheck interface state after any failure.",
]
_PROFILE_FIELDS = ["connection.id", "connection.uuid", "connection.interface-name",
                   "802-11-wireless.ssid", "802-11-wireless.bssid",
                   "802-11-wireless-security.key-mgmt", "802-11-wireless.mode",
                   "802-11-wireless-security.psk-flags", "802-1x.password-flags"]
_DEVICE_FIELDS = ["GENERAL.DEVICE", "GENERAL.TYPE", "GENERAL.NM-MANAGED", "GENERAL.STATE",
                  "GENERAL.CONNECTION", "GENERAL.CON-UUID"]


def _bounded(seconds=None):
    """Nested operations inherit the earliest monotonic deadline."""
    def decorate(function):
        signature = inspect.signature(function)

        @wraps(function)
        def bounded(*args, **kwargs):
            if seconds is None:
                arguments = signature.bind(*args, **kwargs)
                arguments.apply_defaults()
                duration = _timeout(arguments.arguments["timeout"]) + 15
            else:
                duration = seconds
            deadline = time.monotonic() + duration
            previous = _DEADLINE.get()
            token = _DEADLINE.set(min(previous, deadline) if previous is not None else deadline)
            try:
                return function(*args, **kwargs)
            finally:
                _DEADLINE.reset(token)
        return bounded
    return decorate


def _tool():
    if not sys.platform.startswith("linux"):
        raise WifiError("unsupported_platform", "The NetworkManager adapter requires Linux")
    executable = shutil.which("nmcli")
    if not executable:
        raise WifiError("backend_unavailable", "NetworkManager nmcli is not installed")
    return executable


def _nmcli(arguments, *, timeout=15, pass_fds=()):
    deadline = _DEADLINE.get()
    if deadline is not None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise WifiError("command_timeout", "The Wi-Fi operation exhausted its total time budget; recheck interface state")
        timeout = min(timeout, remaining)
    try:
        return run_command([_tool(), "--terse", "--escape", "yes", "--colors", "no", *arguments],
                           timeout=timeout, env=_ENV, pass_fds=pass_fds)
    except WifiError as error:
        code = getattr(error, "returncode", None)
        if code in (3, 8, 10):
            mapped = {3: ("command_timeout", "NetworkManager operation timed out; recheck the interface state"),
                      8: ("backend_unavailable", "NetworkManager is not running"),
                      10: ("not_found", "NetworkManager could not find the requested device, profile, or AP")}[code]
            translated = WifiError(*mapped)
            translated.returncode = code
            raise translated from None
        raise


def _text(value, label, *, max_bytes=1024):
    try:
        valid = (isinstance(value, str) and bool(value) and len(value.encode("utf-8")) <= max_bytes
                 and not any(ord(c) < 32 or ord(c) == 127 for c in value))
    except UnicodeError:
        valid = False
    if not valid:
        raise WifiError("invalid_input", "Invalid " + label)
    return value


def _interface(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,14}", value):
        raise WifiError("invalid_interface", "An explicit valid Linux interface name is required")
    return value


def _bssid(value):
    if value is None:
        return None
    if (not isinstance(value, str) or not re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", value)
            or int(value[:2], 16) & 1 or value.lower() == "00:00:00:00:00:00"):
        raise WifiError("invalid_input", "Invalid unicast BSSID")
    return value.lower()


def _timeout(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not 1 <= value <= 120:
        raise WifiError("invalid_input", "Timeout must be between 1 and 120 seconds")
    return math.ceil(value)


def _split(line):
    """nmcli terse table escaping covers both separators and literal slashes."""
    fields, field, escaped = [], [], False
    for char in line:
        if escaped:
            if char not in (":", "\\"):
                raise WifiError("invalid_output", "Unsupported NetworkManager text escape")
            field.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == ":":
            fields.append("".join(field)); field = []
        else:
            field.append(char)
    if escaped:
        raise WifiError("invalid_output", "Truncated NetworkManager text escape")
    fields.append("".join(field))
    return fields


def _rows(output, count):
    rows = []
    for line in output.splitlines():
        if not line:
            continue
        row = _split(line)
        if len(row) != count or any(any(ord(c) < 32 or ord(c) == 127 for c in item) for item in row):
            raise WifiError("invalid_output", "Unexpected NetworkManager table output")
        rows.append(row)
    return rows


def _values(arguments, fields):
    # Real nmcli 1.36: tabular connection/device show prints one value per line.
    output = _nmcli(["--mode", "tabular", "--fields", ",".join(fields), *arguments])
    values = output.splitlines()
    if len(values) != len(fields):
        raise WifiError("invalid_output", "Unexpected NetworkManager property output")
    decoded = []
    for value in values:
        if any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise WifiError("invalid_output", "Unsupported control character in NetworkManager output")
        parts = _split(value)
        # Colon escaping is enabled in tabular mode, including scalar values.
        if len(parts) != 1:
            raise WifiError("invalid_output", "Unescaped NetworkManager scalar value")
        decoded.append(parts[0])
    return dict(zip(fields, decoded))


def _properties(arguments, fields):
    # Missing settings are omitted, not blank-filled. Multiline values are raw
    # (nmcli --escape applies to terse tabular output), so split only once.
    output = _nmcli(["--mode", "multiline", "--fields", ",".join(fields), *arguments])
    result = {}
    for line in output.splitlines():
        name, separator, value = line.partition(":")
        if not separator or name not in fields or name in result or any(ord(c)<32 or ord(c)==127 for c in value):
            raise WifiError("invalid_output", "Unexpected NetworkManager profile property output")
        result[name] = value
    if any(name not in result for name in ("connection.id", "connection.uuid", "802-11-wireless.ssid")):
        raise WifiError("invalid_output", "NetworkManager profile identity is incomplete")
    return {name:result.get(name, "") for name in fields}


def _device(interface, *, ready=False):
    interface = _interface(interface)
    fields = _values(["device", "show", interface], _DEVICE_FIELDS)
    if fields.get("GENERAL.DEVICE") != interface or fields.get("GENERAL.TYPE") != "wifi":
        raise WifiError("invalid_interface", "The selected interface is not a NetworkManager Wi-Fi device")
    if fields.get("GENERAL.NM-MANAGED") != "yes":
        raise WifiError("unsupported_backend", "This Wi-Fi interface is not managed by NetworkManager")
    match = re.match(r"^(\d+)(?: |$)", fields.get("GENERAL.STATE", ""))
    if not match:
        raise WifiError("invalid_output", "NetworkManager did not report a device state")
    state = int(match[1])
    if ready and state < 30:
        raise WifiError("interface_unavailable", "The Wi-Fi interface is unavailable; check its radio and system policy")
    return {"interface": interface, "managed": True, "state_code": state,
            "state": fields["GENERAL.STATE"], "profile": fields.get("GENERAL.CONNECTION") or None,
            "profile_uuid": fields.get("GENERAL.CON-UUID") or None}


@_bounded(30)
def capabilities():
    result = {"backend": BACKEND, "platform": sys.platform, "available": False,
              "operations": [], "dependencies": ["nmcli"], "limitations": list(_LIMITATIONS)}
    try:
        devices = interfaces()
        available = [item["interface"] for item in devices if item.get("available")]
        result.update(available=bool(available), interfaces=devices,
                      operations=list(_OPERATIONS) if available else [])
        if not available:
            result["reason"] = "No available NetworkManager-managed Wi-Fi interface"
    except WifiError as error:
        result.update(reason=str(error), error_code=error.code)
    return result


@_bounded(30)
def interfaces():
    output = _nmcli(["--fields", "DEVICE,TYPE,STATE,CONNECTION", "device", "status"])
    result = []
    for name, kind, state, connection in _rows(output, 4):
        if kind != "wifi":
            continue
        try:
            device = _device(name)
        except WifiError as error:
            if error.code == "unsupported_backend":
                continue
            raise
        result.append({"backend": BACKEND, **device, "available": device["state_code"] >= 30})
    return result


def _scan(interface, *, rescan="auto", ssid=None):
    output = _nmcli(["--fields", "IN-USE,SSID,BSSID,CHAN,FREQ,SIGNAL,SECURITY",
                     "device", "wifi", "list", "ifname", interface, "--rescan", rescan], timeout=30)
    result = []
    for active, name, address, channel, frequency, strength, security in _rows(output, 7):
        if ssid is not None and name != ssid:
            continue
        try:
            numeric_frequency = int(frequency.removesuffix(" MHz"))
            numeric_channel, numeric_signal = int(channel), int(strength)
            address = _bssid(address)
        except (ValueError, WifiError):
            raise WifiError("invalid_output", "NetworkManager returned invalid AP metadata") from None
        if not 0 <= numeric_signal <= 100 or numeric_channel < 1 or numeric_frequency < 1:
            raise WifiError("invalid_output", "NetworkManager returned invalid AP ranges")
        result.append({"backend": BACKEND, "interface": interface, "ssid": name or None,
                       "bssid": address, "channel": numeric_channel, "frequency_mhz": numeric_frequency,
                       "signal": numeric_signal, "security": security, "in_use": active == "*"})
    return result


@_bounded(30)
def scan(interface, ssid=None):
    interface = _interface(interface)
    if ssid is not None:
        _text(ssid, "SSID", max_bytes=32)
    _device(interface, ready=True)
    return _scan(interface, ssid=ssid)


def _profile(uuid_value):
    values = _properties(["connection", "show", "uuid", uuid_value], _PROFILE_FIELDS)
    security = values["802-11-wireless-security.key-mgmt"]
    flag_name = "802-1x.password-flags" if security.startswith("wpa-eap") else "802-11-wireless-security.psk-flags"
    flags = values[flag_name]
    if flags and not re.match(r"^\d+(?: |$)", flags):
        raise WifiError("invalid_output", "NetworkManager returned invalid secret policy metadata")
    return {"backend": BACKEND, "profile": values["connection.id"], "uuid": values["connection.uuid"],
            "interface": values["connection.interface-name"] or None, "ssid": values["802-11-wireless.ssid"] or None,
            "bssid": values["802-11-wireless.bssid"].lower() or None,
            "security": security, "mode": values["802-11-wireless.mode"],
            "secret_flags": int(flags.split()[0]) if flags else 0}


@_bounded(30)
def profiles(interface):
    interface = _interface(interface)
    device = _device(interface)
    output = _nmcli(["--fields", "NAME,UUID,TYPE,DEVICE", "connection", "show"])
    identifiers = [row[1] for row in _rows(output, 4) if row[2] in ("802-11-wireless", "wifi")]
    if len(identifiers) > 256:
        raise WifiError("output_limit", "Too many Wi-Fi profiles for this bounded adapter")
    result = []
    for identifier in identifiers:
        item = _profile(identifier)
        if item["interface"] in (None, "*", interface):
            item.update(interface=interface, active=item["uuid"] == device["profile_uuid"])
            result.append(item)
    return result


@_bounded(30)
def status(interface):
    interface = _interface(interface)
    device = _device(interface)
    result = {"backend": BACKEND, **device, "connected": device["state_code"] == 100,
              "ssid": None, "bssid": None, "identity_visibility": "not_connected"}
    if not result["connected"]:
        return result
    active = [item for item in _scan(interface, rescan="no") if item["in_use"]]
    if len(active) > 1:
        raise WifiError("invalid_output", "NetworkManager reported multiple active APs for one interface")
    if active:
        result.update(ssid=active[0]["ssid"], bssid=active[0]["bssid"], identity_source="active_ap_cache")
    elif device["profile_uuid"]:
        result.update(ssid=_profile(device["profile_uuid"])["ssid"], identity_source="active_profile")
    result["identity_visibility"] = "visible" if result["ssid"] and result["bssid"] else "partial"
    return result


def _security(summary):
    summary = summary.upper().strip()
    if summary in ("", "--"):
        return ""
    if "802.1X" in summary or "EAP" in summary or "OWE" in summary or "WEP" in summary:
        raise WifiError("unsupported_security", "This network requires a preconfigured system profile")
    if "WPA2" in summary:
        return "wpa-psk"
    if "WPA3" in summary or "SAE" in summary:
        return "sae"
    raise WifiError("unsupported_security", "New profiles support open, WPA2-PSK, or SAE networks only")


def _validate_password(password, security):
    if password is None:
        return
    _text(password, "password", max_bytes=1024)
    if security == "wpa-psk" and not (8 <= len(password.encode("utf-8")) <= 63
                                                      or re.fullmatch(r"[0-9a-fA-F]{64}", password)):
        raise WifiError("invalid_input", "WPA2-PSK requires 8..63 UTF-8 bytes or a 64-digit hexadecimal key")


@contextmanager
def _secret_file(password, property_name):
    """No named file, environment variable, or argv value contains the secret."""
    if password is None:
        yield None, ()
        return
    if not hasattr(os, "memfd_create") or not os.path.isdir("/proc/self/fd"):
        raise WifiError("unsupported_backend", "Password transport requires Linux memfd and /proc/self/fd")
    fd = None
    try:
        fd = os.memfd_create("chatnet-wifi-secret", os.MFD_CLOEXEC)
        os.fchmod(fd, 0o600)
        payload = memoryview((property_name + ":" + password + "\n").encode("utf-8"))
        while payload:
            written = os.write(fd, payload)
            if written <= 0:
                raise OSError("secret transport write failed")
            payload = payload[written:]
        os.lseek(fd, 0, os.SEEK_SET)
        yield "/proc/self/fd/" + str(fd), (fd,)
    except OSError:
        raise WifiError("permission_denied", "Cannot create or use the private password transport") from None
    finally:
        if fd is not None:
            os.close(fd)


def _activation_policy(item, password):
    security = item["security"]
    if item["mode"] not in ("", "infrastructure") or security not in ("", "wpa-psk", "sae", "wpa-eap", "wpa-eap-suite-b-192"):
        raise WifiError("unsupported_security", "This profile is not a supported infrastructure Wi-Fi client")
    if not security and password is not None:
        raise WifiError("invalid_input", "A password must not be supplied for an open profile")
    if password is not None and not item.get("secret_flags", 0) & 2:
        raise WifiError("secret_policy_conflict", "This saved profile may persist supplied secrets; update it in the system manager or activate it without a new password")
    _validate_password(password, security)


def _activate(interface, item, password, bssid, timeout):
    _activation_policy(item, password)
    security = item["security"]
    prop = "802-1x.password" if security.startswith("wpa-eap") else "802-11-wireless-security.psk"
    with _secret_file(password, prop) as (path, descriptors):
        argv = ["--wait", str(timeout), "connection", "up", "uuid", item["uuid"], "ifname", interface]
        if bssid:
            argv += ["ap", bssid]
        if path:
            argv += ["passwd-file", path]
        _nmcli(argv, timeout=timeout+5, pass_fds=descriptors)


def _delete_created_profile(identifier):
    """Only this invocation's UUID gets a separate 10s cleanup grace."""
    token = _DEADLINE.set(time.monotonic() + 10)
    try:
        _nmcli(["--wait", "5", "connection", "delete", "uuid", identifier], timeout=10)
    finally:
        _DEADLINE.reset(token)


@_bounded()
def connect(interface, *, ssid=None, profile=None, password=None, bssid=None, timeout=30, open_network=False):
    interface, timeout, bssid = _interface(interface), _timeout(timeout), _bssid(bssid)
    if type(open_network) is not bool or (ssid is None and profile is None):
        raise WifiError("invalid_input", "Select an explicit SSID or saved profile")
    if ssid is not None:
        _text(ssid, "SSID", max_bytes=32)
    if profile is not None:
        _text(profile, "profile")
        if password is not None:
            raise WifiError("invalid_input", "Profile activation reuses system credentials; do not supply a new password with profile")
    if password is not None:
        _text(password, "password", max_bytes=1024)
    _device(interface, ready=True)
    known = profiles(interface)
    if profile is not None:
        matches = [item for item in known if item["uuid"] == profile]
        if not matches:
            matches = [item for item in known if item["profile"] == profile]
    else:
        matches = [item for item in known if item["ssid"] == ssid and
                   (not bssid or item["bssid"] in (None, bssid)) and
                   (not open_network or not item["security"])]
    if len(matches) > 1:
        raise WifiError("ambiguous_target", "Multiple Wi-Fi profiles match; select one by UUID")
    if profile is not None and not matches:
        raise WifiError("not_found", "The requested Wi-Fi profile is unavailable for this interface")
    created = None
    try:
        if matches:
            item = matches[0]
            if ssid is not None and item["ssid"] != ssid:
                raise WifiError("invalid_input", "Profile and SSID do not identify the same network")
            if bssid and item["bssid"] not in (None, bssid):
                raise WifiError("invalid_input", "The profile is restricted to another BSSID")
            if open_network and item["security"]:
                raise WifiError("invalid_input", "Explicit open selection conflicts with the secured profile")
        else:
            aps = scan(interface, ssid)
            aps = [ap for ap in aps if not bssid or ap["bssid"] == bssid]
            if not aps:
                raise WifiError("not_found", "The requested Wi-Fi AP is not visible; hidden-network setup requires a system profile")
            security_modes = {_security(ap["security"]) for ap in aps}
            if len(security_modes) != 1:
                raise WifiError("ambiguous_target", "This SSID advertises different security modes; specify a BSSID")
            security = security_modes.pop()
            if not security and not open_network:
                raise WifiError("open_confirmation_required", "Connecting to a new open network requires explicit open selection")
            if security and open_network:
                raise WifiError("invalid_input", "The selected AP is secured; open selection is not applicable")
            if security and password is None:
                raise WifiError("credentials_required", "A password is required for this new personal network")
            _validate_password(password, security)
            if not security and password is not None:
                raise WifiError("invalid_input", "A password must not be supplied for an open network")
            created = str(uuid.uuid4())
            item = {"uuid": created, "profile": "chatnet-wifi-" + created, "ssid": ssid,
                    "bssid": bssid, "security": security, "mode": "infrastructure", "secret_flags": 2 if security else 0}
            argv = ["--wait", "10", "connection", "add", "save", "no", "type", "wifi", "ifname", interface,
                    "con-name", item["profile"], "connection.uuid", created, "autoconnect", "no",
                    "ssid", ssid, "802-11-wireless.mode", "infrastructure"]
            if bssid:
                argv += ["802-11-wireless.bssid", bssid]
            if security:
                argv += ["802-11-wireless-security.key-mgmt", security, "802-11-wireless-security.psk-flags", "2",
                         "802-11-wireless-security.wps-method", "1"]
            _nmcli(argv)
        _activation_policy(item, password)
        before = status(interface)
        if (before["connected"] and before["profile_uuid"] == item["uuid"] and before["ssid"] == item["ssid"]
                and (not bssid or before["bssid"] == bssid)):
            return {"backend": BACKEND, "interface": interface, "status": "already_connected", "after": before,
                    "profile_created": False, "password_verification_performed": False}
        _activate(interface, item, password, bssid, timeout)
        after = status(interface)
        if (not after["connected"] or after["profile_uuid"] != item["uuid"] or after["ssid"] != item["ssid"]
                or (bssid and after["bssid"] != bssid)):
            raise WifiError("verification_failed", "Activation did not establish the requested identity; recheck interface state")
        return {"backend": BACKEND, "interface": interface, "status": "connected", "after": after,
                "profile_created": created is not None, "profile_persistence": "session" if created else "existing",
                "password_saved_by_chatnet": False, "password_verification_performed": False}
    except BaseException as error:
        if created is not None:
            # UUID was generated by this invocation; no preexisting profile is touched.
            try:
                _delete_created_profile(created)
            except WifiError as cleanup_error:
                if cleanup_error.code != "not_found":
                    error.created_profile_cleanup_failed = True
                    error.created_profile_uuid = created
        raise


@_bounded()
def disconnect(interface, timeout=15):
    interface, timeout = _interface(interface), _timeout(timeout)
    _device(interface)
    _nmcli(["--wait", str(timeout), "device", "disconnect", interface], timeout=timeout+5)
    after = status(interface)
    if after["connected"] or 40 <= after["state_code"] <= 90:
        raise WifiError("verification_failed", "The requested Wi-Fi interface did not become disconnected")
    return {"backend": BACKEND, "interface": interface, "status": "disconnected", "after": after}

"""macOS Wi-Fi management via CoreWLAN; no password extraction or Internet test.

Apple SDK contracts: CWInterface.scanForNetworksWithSSID, associateToNetwork,
disassociate and CWConfiguration.networkProfiles. SSID/BSSID visibility depends
on Location Services authorization; nil values remain unknown.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import time
import unicodedata
import uuid

from chatnet.wifi_common import WifiError, run_command


SWIFT_SOURCE = r'''
import Foundation
import CoreWLAN

func emit(_ value: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: value, options: [.sortedKeys]),
          let text = String(data: data, encoding: .utf8) else {
        print("{\"ok\":false,\"code\":\"invalid_output\"}"); return
    }
    print(text)
}
func fail(_ code: String) -> Never { emit(["ok": false, "code": code]); exit(0) }
func nullable(_ value: String?) -> Any {
    guard let value = value, !value.isEmpty else { return NSNull() }
    return value
}
func securityName(_ value: CWSecurity) -> String {
    switch value {
    case .none: return "open"
    case .WEP: return "wep"
    case .wpaPersonal: return "wpa_personal"
    case .wpaPersonalMixed: return "wpa_personal_mixed"
    case .wpa2Personal: return "wpa2_personal"
    case .personal: return "personal"
    case .dynamicWEP: return "dynamic_wep"
    case .wpaEnterprise: return "wpa_enterprise"
    case .wpaEnterpriseMixed: return "wpa_enterprise_mixed"
    case .wpa2Enterprise: return "wpa2_enterprise"
    case .enterprise: return "enterprise"
    case .wpa3Personal: return "wpa3_personal"
    case .wpa3Enterprise: return "wpa3_enterprise"
    case .wpa3Transition: return "wpa3_transition"
    case .OWE: return "owe"
    case .oweTransition: return "owe_transition"
    default: return "unknown"
    }
}
let personalTypes: [CWSecurity] = [.wpaPersonal, .wpaPersonalMixed, .wpa2Personal, .personal,
                                 .wpa3Personal, .wpa3Transition]
let securityTypes: [CWSecurity] = [.none, .WEP, .wpaPersonal, .wpaPersonalMixed, .wpa2Personal,
    .personal, .dynamicWEP, .wpaEnterprise, .wpaEnterpriseMixed, .wpa2Enterprise,
    .enterprise, .wpa3Personal, .wpa3Enterprise, .wpa3Transition, .OWE, .oweTransition]

func snapshot(_ iface: CWInterface, _ name: String) -> [String: Any] {
    let ssid = iface.ssid(), bssid = iface.bssid(), mode = iface.interfaceMode()
    let connected: Any
    if mode == .station { connected = true }
    else if mode == .none { connected = false }
    else { connected = NSNull() }
    return ["interface": name, "connected": connected, "ssid": nullable(ssid),
            "bssid": nullable(bssid), "profile": NSNull(), "power_on": iface.powerOn(),
            "interface_mode": mode.rawValue, "security": securityName(iface.security()),
            "channel": iface.wlanChannel().map { $0.channelNumber as Any } ?? NSNull(),
            "rssi_dbm": iface.rssiValue(), "noise_dbm": iface.noiseMeasurement(),
            "identity_visibility": ["ssid": ssid == nil ? "unknown" : "known",
                                    "bssid": bssid == nil ? "unknown" : "known"],
            "connected_source": "corewlan_interface_mode", "internet_checked": false]
}
func networkRow(_ network: CWNetwork, _ name: String) -> [String: Any] {
    let supported = securityTypes.filter { network.supportsSecurity($0) }.map { securityName($0) }
    return ["interface": name, "ssid": nullable(network.ssid), "bssid": nullable(network.bssid),
            "channel": network.wlanChannel.map { $0.channelNumber as Any } ?? NSNull(),
            "rssi_dbm": network.rssiValue, "noise_dbm": network.noiseMeasurement,
            "security_types": supported, "security_source": "advertised_support",
            "identity_visibility": ["ssid": network.ssid == nil ? "unknown" : "known",
                                    "bssid": network.bssid == nil ? "unknown" : "known"]]
}

let input = FileHandle.standardInput.readData(ofLength: 16385)
guard input.count <= 16384,
      let request = (try? JSONSerialization.jsonObject(with: input)) as? [String: Any],
      let operation = request["operation"] as? String else { fail("invalid_request") }
let client = CWWiFiClient.shared()
let allInterfaces = client.interfaces() ?? []
if operation == "interfaces" {
    emit(["ok": true, "data": allInterfaces.compactMap { iface -> [String: Any]? in
        guard let name = iface.interfaceName else { return nil }
        return ["interface": name, "power_on": iface.powerOn()]
    }]); exit(0)
}
guard let name = request["interface"] as? String,
      let iface = allInterfaces.first(where: { $0.interfaceName == name }) else { fail("interface_unavailable") }
do {
    switch operation {
    case "status": emit(["ok": true, "data": snapshot(iface, name)])
    case "profiles":
        guard let configuration = iface.configuration() else { fail("profiles_unavailable") }
        let items = configuration.networkProfiles.array.compactMap { value -> [String: Any]? in
            guard let profile = value as? CWNetworkProfile else { return nil }
            return ["interface": name, "profile": nullable(profile.ssid), "ssid": nullable(profile.ssid),
                    "security": securityName(profile.security), "credentials_available": NSNull()]
        }
        if items.count > 1024 { fail("output_limit") }
        emit(["ok": true, "data": items])
    case "scan":
        let filter = (request["ssid"] as? String)?.data(using: .utf8)
        let networks = try iface.scanForNetworks(withSSID: filter)
        if networks.count > 512 { fail("output_limit") }
        emit(["ok": true, "data": networks.sorted { $0.rssiValue > $1.rssiValue }.map { networkRow($0, name) }])
    case "connect":
        guard iface.powerOn() else { fail("radio_off") }
        guard let target = request["ssid"] as? String, let targetData = target.data(using: .utf8) else { fail("invalid_request") }
        let wantedBSSID = (request["bssid"] as? String)?.lowercased()
        let password = request["password"] as? String
        let openNetwork = request["open_network"] as? Bool ?? false
        if (openNetwork && password != nil) || (!openNetwork && password == nil) { fail("credentials_required") }
        let before = snapshot(iface, name)
        if iface.interfaceMode() == .station && iface.ssidData() == targetData &&
           (wantedBSSID == nil || iface.bssid()?.lowercased() == wantedBSSID) {
            emit(["ok": true, "data": ["status": "already_connected", "after": before,
                  "association_api_returned": false, "target_identity_verified": true, "internet_checked": false]])
            exit(0)
        }
        let found = try iface.scanForNetworks(withSSID: targetData)
        var matches = found.filter { $0.ssidData == targetData }
        if matches.isEmpty {
            if found.contains(where: { $0.ssidData == nil }) { fail("identity_unavailable") }
            fail("network_not_found")
        }
        if let wanted = wantedBSSID {
            let pinned = matches.filter { $0.bssid?.lowercased() == wanted }
            if pinned.isEmpty {
                if matches.contains(where: { $0.bssid == nil }) { fail("identity_unavailable") }
                fail("network_not_found")
            }
            matches = pinned
        }
        matches = matches.filter { network in
            if openNetwork { return network.supportsSecurity(.none) }
            return personalTypes.contains { network.supportsSecurity($0) }
        }
        guard let selected = matches.sorted(by: { $0.rssiValue > $1.rssiValue }).first else { fail("unsupported_security") }
        try iface.associate(to: selected, password: password)
        let after = snapshot(iface, name)
        let verified = iface.interfaceMode() == .station && iface.ssidData() == targetData &&
                       (wantedBSSID == nil || iface.bssid()?.lowercased() == wantedBSSID)
        emit(["ok": true, "data": ["status": verified ? "connected" : "association_unverified",
              "after": after, "association_api_returned": true, "target_identity_verified": verified,
              "internet_checked": false]])
    case "disconnect":
        iface.disassociate()
        let after = snapshot(iface, name)
        emit(["ok": true, "data": ["status": iface.interfaceMode() == .none ? "disconnected" : "disassociation_unverified",
              "after": after, "disassociation_requested": true, "internet_checked": false]])
    default: fail("invalid_request")
    }
} catch {
    let code = (error as NSError).code
    if code == -3930 { fail("permission_denied") }
    if code == -3905 || code == -3925 { fail("operation_timeout") }
    fail(operation == "connect" ? "association_failed" : "operation_failed")
}
'''

_ERRORS = {
    "invalid_request": "Invalid CoreWLAN request",
    "interface_unavailable": "The requested Wi-Fi interface is unavailable",
    "profiles_unavailable": "The system did not expose saved Wi-Fi profiles",
    "output_limit": "The system returned too many Wi-Fi records",
    "radio_off": "The Wi-Fi radio is powered off; no implicit power change was made",
    "credentials_required": "A known Personal password or explicit open-network selection is required",
    "identity_unavailable": "The OS hid network identity; authorize normal Location Services access or use the system UI",
    "network_not_found": "No visible network matched the exact requested SSID and optional BSSID",
    "unsupported_security": "This connection path supports Personal or explicitly selected open networks only",
    "permission_denied": "macOS denied the Wi-Fi operation; use normal system authorization",
    "operation_timeout": "The system Wi-Fi operation timed out; recheck the actual interface state",
    "association_failed": "macOS could not associate using the supplied connection settings",
    "operation_failed": "The CoreWLAN operation failed; check system permissions and network state",
}


def _run(argv, *, input_text=None, timeout=30, env=None):
    """Small seam for bounded, sanitized system execution and test doubles."""
    return run_command(argv, input_text=input_text, timeout=timeout, env=env)


def _supported():
    if sys.platform != "darwin":
        raise WifiError("unsupported_platform", "The CoreWLAN backend requires macOS")


def _interface(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", value):
        raise WifiError("invalid_interface", "An explicit BSD Wi-Fi interface name is required")
    return value


def _ssid(value):
    try:
        valid = isinstance(value, str) and 1 <= len(value.encode("utf-8")) <= 32 and not any(c in value for c in "\x00\r\n")
    except UnicodeError:
        valid = False
    if not valid:
        raise WifiError("invalid_ssid", "SSID must contain 1..32 UTF-8 bytes without line breaks")
    return value


def _timeout(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= 120:
        raise WifiError("invalid_timeout", "Wi-Fi timeout must be greater than zero and at most 120 seconds")
    return float(value)


def _private_dir(path):
    path = path.expanduser().absolute()
    # macOS may report /var/root as HOME while /var is a system symlink.
    # Canonicalize that trusted home prefix, then reject symlinks below it.
    home = Path.home().absolute()
    try:
        path = home.resolve() / path.relative_to(home)
    except ValueError:
        pass
    for parent in (path, *path.parents):
        if parent.is_symlink():
            raise WifiError("unsafe_cache", "CoreWLAN cache directories must not contain symlinks")
    missing, cursor = [], path
    while not cursor.exists():
        missing.append(cursor); cursor = cursor.parent
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    for created in missing:
        created.chmod(0o700)
    if path.stat().st_uid != os.getuid():
        raise WifiError("unsafe_cache", "CoreWLAN cache directory has an unexpected owner")
    path.chmod(0o700)
    return path


def _cache_read(path, limit):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_size > limit:
                raise WifiError("unsafe_cache", "CoreWLAN cache must use private bounded regular files")
            with os.fdopen(fd, "rb", closefd=False) as stream:
                data = stream.read(limit + 1)
            if len(data) > limit:
                raise WifiError("unsafe_cache", "CoreWLAN cache file exceeds its size limit")
            return data
        finally:
            os.close(fd)
    except OSError:
        raise WifiError("unsafe_cache", "CoreWLAN cache file could not be safely opened") from None


def _write_private(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)


def _helper(timeout=45):
    _supported()
    deadline = time.monotonic() + timeout
    base = Path(os.environ.get("CHATARCH_HOME") or "~/.chatarch").expanduser()
    cache = _private_dir(base / "state/chatnet/wifi/macos-helper")
    source_hash = hashlib.sha256(SWIFT_SOURCE.encode()).hexdigest()
    stamp = hashlib.sha256(b"corewlan-management-v1\0" + SWIFT_SOURCE.encode()).hexdigest()[:20]
    source, binary, receipt = (cache / (stamp + suffix) for suffix in (".swift", ".bin", ".json"))
    if any(path.is_symlink() for path in (source, binary, receipt)):
        raise WifiError("unsafe_cache", "CoreWLAN helper cache files must not be symlinks")
    lock_fd = os.open(cache / (stamp + ".lock"), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        lock_info = os.fstat(lock_fd)
        if not stat.S_ISREG(lock_info.st_mode) or lock_info.st_uid != os.getuid() or lock_info.st_mode & 0o077:
            raise WifiError("unsafe_cache", "CoreWLAN cache lock is not a private regular file")
        while True:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise WifiError("helper_timeout", "Timed out waiting for the CoreWLAN helper cache")
                time.sleep(0.05)
        if source.exists() and _cache_read(source, 65536) != SWIFT_SOURCE.encode():
            raise WifiError("unsafe_cache", "CoreWLAN helper source identity mismatch")
        if not source.exists():
            _write_private(source, SWIFT_SOURCE.encode())
        env = os.environ.copy()
        for key, suffix in (("TMPDIR", "tmp"), ("CLANG_MODULE_CACHE_PATH", "clang"), ("SWIFT_MODULECACHE_PATH", "swift")):
            env[key] = str(_private_dir(cache / suffix))
        if binary.exists() != receipt.exists():
            raise WifiError("unsafe_cache", "Incomplete CoreWLAN helper cache; use a fresh ChatArch state directory")
        if not binary.exists():
            temporary = cache / (stamp + "." + uuid.uuid4().hex + ".building")
            try:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise WifiError("helper_timeout", "CoreWLAN helper preparation exceeded its time budget")
                _run(["/usr/bin/xcrun", "swiftc", str(source), "-o", str(temporary)],
                     env=env, timeout=min(40, remaining))
                temporary.chmod(0o700)
                binary_hash = hashlib.sha256(_cache_read(temporary, 16*1024*1024)).hexdigest()
                os.replace(temporary, binary)
                _write_private(receipt, json.dumps({"source_sha256": source_hash, "binary_sha256": binary_hash}).encode())
            except BaseException:
                if temporary.exists() and not temporary.is_symlink():
                    trash = _private_dir(cache / ".trash")
                    temporary.rename(trash / temporary.name)
                raise
        try:
            saved = json.loads(_cache_read(receipt, 4096))
        except (ValueError, UnicodeError):
            raise WifiError("unsafe_cache", "Invalid CoreWLAN helper cache receipt") from None
        actual_hash = hashlib.sha256(_cache_read(binary, 16*1024*1024)).hexdigest()
        if saved != {"source_sha256": source_hash, "binary_sha256": actual_hash} or not os.access(binary, os.X_OK):
            raise WifiError("unsafe_cache", "CoreWLAN helper binary identity mismatch")
        return binary, env
    finally:
        os.close(lock_fd)


def _request(operation, interface=None, *, timeout=30, **values):
    _supported()
    budget = _timeout(timeout)
    started = time.monotonic()
    payload = {"operation": operation, **values}
    if interface is not None:
        payload["interface"] = _interface(interface)
    try:
        binary, env = _helper(timeout=budget)
    except OSError:
        raise WifiError("helper_setup_failed", "The private CoreWLAN helper cache could not be prepared") from None
    remaining = budget - (time.monotonic() - started)
    if remaining <= 0:
        raise WifiError("helper_timeout", "CoreWLAN helper preparation used the operation time budget")
    text = _run([str(binary)], input_text=json.dumps(payload), timeout=remaining, env=env)
    try:
        result = json.loads(text)
    except (ValueError, TypeError):
        raise WifiError("invalid_output", "CoreWLAN helper returned invalid structured output") from None
    if not isinstance(result, dict) or result.get("ok") is not True:
        code = result.get("code") if isinstance(result, dict) else None
        if code not in _ERRORS:
            code = "operation_failed"
        raise WifiError(code, _ERRORS[code])
    return result.get("data")


def _tag(value):
    if not isinstance(value, dict):
        raise WifiError("invalid_output", "CoreWLAN helper returned an invalid record")
    return {**value, "backend": "corewlan", "platform": "darwin"}


def capabilities():
    supported = sys.platform == "darwin"
    result = {"backend": "corewlan", "platform": "darwin", "available": False,
              "platform_supported": supported, "interfaces": [],
              "operations": ["interfaces", "status", "scan", "profiles", "connect", "disconnect"],
              "dependencies": ["macOS CoreWLAN", "Swift command line tools on first use", "networksetup for saved-profile connection"],
              "limitations": ["SSID/BSSID may be hidden by OS Location Services authorization",
                              "Only Personal passwords and explicit open-network association are configured",
                              "Saved profiles use normal OS credential handling; no keychain extraction",
                              "Saved-profile connection cannot pin a BSSID", "Association does not establish Internet access"]}
    if not supported:
        result["reason"] = "CoreWLAN requires macOS"
        result["error_code"] = "unsupported_platform"
        return result
    try:
        rows = interfaces()
    except WifiError as error:
        result.update(reason=str(error), error_code=error.code)
        return result
    result["interfaces"] = rows
    result["available"] = bool(rows)
    if not rows:
        result.update(reason="CoreWLAN did not expose a Wi-Fi interface", error_code="interface_unavailable")
    return result


def interfaces():
    rows = _request("interfaces")
    if not isinstance(rows, list):
        raise WifiError("invalid_output", "CoreWLAN interface enumeration returned invalid output")
    return [_tag(row) for row in rows]


def status(interface):
    return _tag(_request("status", _interface(interface)))


def scan(interface, ssid=None):
    values = {} if ssid is None else {"ssid": _ssid(ssid)}
    rows = _request("scan", _interface(interface), timeout=45, **values)
    if not isinstance(rows, list):
        raise WifiError("invalid_output", "CoreWLAN scan returned invalid output")
    return [_tag(row) for row in rows]


def _profiles(interface, timeout=30):
    interface = _interface(interface)
    deadline = time.monotonic() + _timeout(timeout)
    try:
        rows = _request("profiles", interface, timeout=timeout)
    except WifiError as error:
        if error.code != "profiles_unavailable":
            raise
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise WifiError("operation_timeout", _ERRORS["operation_timeout"])
        text = _run(["/usr/sbin/networksetup", "-listpreferredwirelessnetworks", interface], timeout=min(10, remaining))
        lines = text.splitlines()
        if lines and lines[0].startswith("There are no preferred wireless networks"):
            rows = []
        elif lines and lines[0].startswith("Preferred networks on "):
            names = [line[1:] for line in lines[1:] if line.startswith("\t")]
            rows = [{"interface": interface, "profile": name, "ssid": name,
                     "security": "unknown", "credentials_available": None} for name in names]
        else:
            raise WifiError("profiles_unavailable", "The OS did not expose saved Wi-Fi profile names")
    if not isinstance(rows, list) or len(rows) > 1024:
        raise WifiError("invalid_output", "CoreWLAN profiles returned invalid output")
    return [_tag(row) for row in rows]


def profiles(interface):
    return _profiles(interface)


def connect(interface, *, ssid=None, profile=None, password=None, bssid=None, timeout=30, open_network=False):
    """Associate through the OS; CoreWLAN validates the selected security's key format."""
    _supported()
    interface, budget = _interface(interface), _timeout(timeout)
    if bool(ssid) == bool(profile):
        raise WifiError("invalid_target", "Choose exactly one SSID or saved profile")
    target = _ssid(profile if profile is not None else ssid)
    if not isinstance(open_network, bool):
        raise WifiError("invalid_security", "open_network must be an explicit boolean")
    if password is not None:
        try:
            valid = (isinstance(password, str) and 1 <= len(password.encode("utf-8")) <= 1024
                     and not any(unicodedata.category(c) == "Cc" for c in password))
        except UnicodeError:
            valid = False
        if not valid:
            raise WifiError("invalid_password", "The supplied password has an invalid format")
    if open_network and password is not None:
        raise WifiError("invalid_security", "Open-network selection cannot include a password")
    if bssid is not None:
        if not isinstance(bssid, str) or not re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", bssid):
            raise WifiError("invalid_bssid", "BSSID must be six colon-separated hex bytes")
        bssid = bssid.lower()
    if profile is None:
        if password is None and not open_network:
            before = _tag(_request("status", interface, timeout=budget))
            if before.get("connected") is True and before.get("ssid") == target and (bssid is None or before.get("bssid") == bssid):
                return {"backend": "corewlan", "platform": "darwin", "status": "already_connected",
                        "after": before, "target_identity_verified": True, "internet_checked": False}
            raise WifiError("credentials_required", _ERRORS["credentials_required"])
        data = _request("connect", interface, timeout=budget, ssid=target, password=password,
                        bssid=bssid, open_network=open_network)
        if not isinstance(data, dict) or not isinstance(data.get("after"), dict):
            raise WifiError("invalid_output", "CoreWLAN association returned invalid output")
        data["after"] = _tag(data["after"])
        return _tag(data)
    if password is not None or open_network or bssid is not None:
        raise WifiError("invalid_profile_options", "Saved-profile connection cannot add password, open or BSSID overrides")
    deadline = time.monotonic() + budget

    def remaining():
        value = deadline - time.monotonic()
        if value <= 0:
            raise WifiError("operation_timeout", _ERRORS["operation_timeout"])
        return value

    if target not in {row.get("profile") for row in _profiles(interface, timeout=remaining())}:
        raise WifiError("profile_not_found", "The named saved Wi-Fi profile is unavailable")
    before = _tag(_request("status", interface, timeout=remaining()))
    if before.get("connected") is True and before.get("ssid") == target:
        return _tag({"status": "already_connected", "after": before, "target_identity_verified": True, "internet_checked": False})
    if before.get("power_on") is False:
        raise WifiError("radio_off", _ERRORS["radio_off"])
    text = _run(["/usr/sbin/networksetup", "-setairportnetwork", interface, target], timeout=remaining())
    if re.search(r"(?:^|\s)-\d{3,}|could not|failed|error|not find|not a valid|requires", text, re.I):
        raise WifiError("saved_profile_failed", "macOS could not reuse this saved profile through its normal credential interface")
    after = _tag(_request("status", interface, timeout=remaining()))
    verified = after.get("connected") is True and after.get("ssid") == target
    return _tag({"status": "connected" if verified else "association_unverified", "after": after,
                 "system_request_returned": True, "target_identity_verified": verified, "internet_checked": False})


def disconnect(interface, timeout=15):
    data = _request("disconnect", _interface(interface), timeout=_timeout(timeout))
    if not isinstance(data, dict) or not isinstance(data.get("after"), dict):
        raise WifiError("invalid_output", "CoreWLAN disassociation returned invalid output")
    data["after"] = _tag(data["after"])
    return _tag(data)

"""Unified Wi-Fi management API backed by the host operating system.

No driver installation, cloud service, password guessing or secret persistence
is performed here. Existing credentials remain managed by the operating system.
"""
from __future__ import annotations

import importlib
import re
import sys
import unicodedata

from chatnet.wifi_common import WifiError


def _backend():
    suffix = {"darwin": "macos", "linux": "linux"}.get(sys.platform)
    if suffix is None:
        raise WifiError("unsupported_platform", "Wi-Fi management supports macOS CoreWLAN and Linux NetworkManager")
    return importlib.import_module("chatnet.wifi_" + suffix)


def wifi_capabilities() -> dict:
    """Describe available host tools and limitations without changing networking."""
    if sys.platform not in ("darwin", "linux"):
        return {"platform": sys.platform, "backend": None, "available": False,
                "operations": [], "dependencies": [],
                "limitations": ["Wi-Fi management supports macOS and NetworkManager-based Linux only"]}
    return _backend().capabilities()


def list_wifi_interfaces() -> dict:
    """List wireless interfaces, never treat a wired interface as a Wi-Fi device."""
    return {"interfaces": _backend().interfaces()}


def _interface(backend, interface: str | None) -> str:
    if interface is None:
        choices = backend.interfaces()
        if not choices:
            raise WifiError("not_found", "No wireless interface is available")
        if len(choices) != 1:
            raise WifiError("ambiguous_target", "Multiple wireless interfaces are present; specify --interface")
        interface = choices[0]["interface"]
    if not isinstance(interface, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}", interface):
        raise WifiError("invalid_interface", "Invalid wireless interface name")
    return interface


def _ssid(value: str) -> str:
    try:
        valid = isinstance(value, str) and 1 <= len(value.encode("utf-8")) <= 32 and not any(unicodedata.category(c) == "Cc" for c in value)
    except UnicodeError:
        valid = False
    if not valid:
        raise WifiError("invalid_ssid", "SSID must contain 1–32 UTF-8 bytes without control characters")
    return value


def validate_password(value: str) -> str:
    """Validate a Personal-network passphrase without echoing its contents."""
    if not isinstance(value, str) or any(unicodedata.category(c) == "Cc" for c in value):
        raise WifiError("invalid_password", "Invalid Wi-Fi passphrase format")
    try:
        valid = 1 <= len(value.encode("utf-8")) <= 1024
    except UnicodeError:
        valid = False
    if not valid:
        raise WifiError("invalid_password", "Use a 1–1024 byte passphrase; the system backend validates the network's authentication format")
    return value


def wifi_status(interface: str | None = None) -> dict:
    """Read wireless association status; it is not an Internet connectivity test."""
    backend = _backend()
    return backend.status(_interface(backend, interface))


def scan_wifi(interface: str | None = None, *, ssid: str | None = None) -> dict:
    """Ask the system for a bounded scan; scanning may transmit probe requests."""
    if ssid is not None:
        _ssid(ssid)
    backend = _backend()
    selected = _interface(backend, interface)
    return {"interface": selected, "networks": backend.scan(selected, ssid=ssid)}


def list_wifi_profiles(interface: str | None = None) -> dict:
    """List system-managed saved network metadata, without reading secrets."""
    backend = _backend()
    selected = _interface(backend, interface)
    return {"interface": selected, "profiles": backend.profiles(selected)}


def connect_wifi(interface: str | None = None, *, ssid: str | None = None,
                 profile: str | None = None, password: str | None = None,
                 bssid: str | None = None, timeout: int = 30,
                 open_network: bool = False) -> dict:
    """Connect one selected network through the OS; never tries a password list.

    A saved profile uses its existing system credential configuration. Supplying
    a password applies to an SSID connection only, never edits a saved secret.
    """
    if (ssid is None) == (profile is None):
        raise WifiError("ambiguous_target", "Provide exactly one SSID or saved profile")
    if type(timeout) is not int or not 1 <= timeout <= 120:
        raise WifiError("invalid_timeout", "Connection timeout must be 1–120 seconds")
    if type(open_network) is not bool:
        raise WifiError("invalid_arguments", "open_network must be boolean")
    if profile is not None:
        if not isinstance(profile, str) or not 1 <= len(profile) <= 256 or profile.startswith("-") or any(ord(c) < 32 or ord(c) == 127 for c in profile):
            raise WifiError("invalid_profile", "Invalid saved profile identifier")
        if password is not None or bssid is not None or open_network:
            raise WifiError("invalid_arguments", "Saved-profile activation uses existing credentials; select an SSID to supply a passphrase or BSSID")
    if ssid is not None:
        _ssid(ssid)
    if password is not None:
        validate_password(password)
        if open_network:
            raise WifiError("invalid_arguments", "An open network cannot also receive a passphrase")
    if bssid is not None:
        from chatnet.wifi_audit import normalize_bssid
        try:
            raw = normalize_bssid(bssid)
        except ValueError:
            raise WifiError("invalid_bssid", "BSSID must be a nonzero unicast MAC address") from None
        bssid = ":".join(raw[index:index + 2] for index in range(0, 12, 2))
    backend = _backend()
    return backend.connect(_interface(backend, interface), ssid=ssid, profile=profile,
                           password=password, bssid=bssid, timeout=timeout,
                           open_network=open_network)


def disconnect_wifi(interface: str, *, timeout: int = 15) -> dict:
    """Disconnect the explicitly selected Wi-Fi interface; profiles are retained."""
    if interface is None:
        raise WifiError("invalid_interface", "Disconnect requires an explicit wireless interface")
    if type(timeout) is not int or not 1 <= timeout <= 120:
        raise WifiError("invalid_timeout", "Disconnect timeout must be 1–120 seconds")
    backend = _backend()
    return backend.disconnect(_interface(backend, interface), timeout=timeout)

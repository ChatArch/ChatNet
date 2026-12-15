"""TP-LINK router management via the local TPLogin data service."""

from __future__ import annotations

from http.client import HTTPException
from ipaddress import IPv4Address
from itertools import zip_longest
import json
import re
from urllib.parse import quote, unquote, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from chatenv import EnvStore, get_paths
from chatnet.config import TPLinkConfig


class TPLoginError(RuntimeError):
    """A router error that can be shown without exposing request data."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def validate_url(url: str) -> str:
    """Accept a router base URL, including an explicit port for local tunnels."""
    try:
        parts = urlsplit(url)
        if (parts.scheme in {"http", "https"} and parts.hostname and parts.port != 0
                and parts.username is None and not parts.query and not parts.fragment):
            return url.rstrip("/")
    except (ValueError, TypeError):
        pass
    raise ValueError("Invalid TPLOGIN_URL. Use an HTTP(S) URL without credentials.")


def validate_mapping(start: int, end: int | None, ip: str, port: int, proto: str | None = None) -> None:
    end = start if end is None else end
    if any(type(p) is not int or not 1 <= p <= 65535 for p in (start, end, port)):
        raise ValueError("Ports must be between 1 and 65535.")
    if end < start or port + end - start > 65535:
        raise ValueError("Invalid external or internal port range.")
    try:
        address = IPv4Address(ip)
    except ValueError:
        raise ValueError("Expected a destination IPv4 address.") from None
    if not isinstance(ip, str) or address.is_unspecified or address.is_multicast or address.is_reserved:
        raise ValueError("Expected a unicast destination IPv4 address.")
    if proto not in (None, "tcp", "udp", "all"):
        raise ValueError("Protocol must be tcp, udp or all.")


def check_conflicts(rules, start: int, end: int | None, proto: str, *, exclude: str | None = None) -> None:
    """Reject intersecting external ports for the same transport."""
    end = start if end is None else end
    for rule in rules:
        if rule.get("name") == exclude and exclude is not None:
            continue
        other = rule["proto"]
        if {other, proto} == {"tcp", "udp"}:
            continue
        first = int(rule["src_dport_start"])
        last = int(rule.get("src_dport_end") or first)
        if first <= end and start <= last:
            raise ValueError(f"External port conflict with {rule.get('name', 'another rule')}.")


def _mapping(start, end, ip, port, proto):
    return {
        "src_dport_start": str(start), "src_dport_end": str(end if end is not None else start),
        "dest_ip": ip, "dest_port": str(port), "proto": proto,
    }


def _require_success(data):
    if not isinstance(data, dict) or data.get("error_code", 0) != 0:
        raise TPLoginError("The router did not confirm the request.")
    return data


class TPLogin:
    """A direct session for one configured router. Never replay a failed write."""

    DEFAULT_AUTH_KEY = "RDpbLfCPsJZ7fiv"
    DEFAULT_AUTH_DICTIONARY = "yLwVl0zKqws7LgKPRQ84Mdt708T1qQ3Ha7xv3H7NyU84p21BriUWBU43odz3iP4rBL3cD02KZciXTysVXiV8ngg6vL48rPJyAUw0HurW20xqxv9aYb4M9wK1Ae0wlro510qXeU07kV57fQMc8L6aLgMLwygtc0F10a0Dg70TOoouyFhdysuRMO51yY5ZlOZZLEal1h0t9YQW0Ko7oBwmCAHoic4HYbUyVeU3sfQ1xtXcPcf1aT303wAQhv66qzW"

    def __init__(self, url=None, password=None, auth_key=None, auth_dictionary=None):
        if url is None or password is None:
            store = EnvStore(get_paths().envs_dir)
            TPLinkConfig.load_from_sources(env_values=store.load_active(TPLinkConfig))
        self.url = validate_url(TPLinkConfig.TPLOGIN_URL.value if url is None else url)
        self.password = TPLinkConfig.TPLOGIN_AUTH_PASSWORD.value if password is None else password
        self.auth_key = auth_key
        self.auth_dictionary = auth_dictionary
        self.stok = None
        self._opener = build_opener(ProxyHandler({}), _NoRedirect())

    def _request(self, path, payload=None):
        body = None if payload is None else json.dumps(payload).encode()
        headers = {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json; charset=UTF-8"}
        try:
            with self._opener.open(Request(self.url + path, body, headers), timeout=8) as response:
                return response.read().decode("utf-8")
        except (HTTPException, OSError, ValueError):
            # HTTP exceptions may include the session token in the request URL.
            raise TPLoginError("Router request failed. Check the address and connection.") from None

    def _fetch_auth_params(self):
        try:
            js = self._request("/web-static/dynaform/class.js")
        except TPLoginError:
            return
        match = re.search(r'securityEncode\s*\([^,]+,\s*"([^"]+)"\s*,\s*"([^"]+)"', js)
        if match:
            self.auth_key, self.auth_dictionary = match.groups()

    @staticmethod
    def _security_encode(key: str, password: str, dictionary: str) -> str:
        # TPLogin pads the shorter input with 0xbb before looking up each character.
        pairs = zip_longest(map(ord, key), map(ord, password), fillvalue=0xBB)
        return "".join(dictionary[(left ^ right) % len(dictionary)] for left, right in pairs)

    def _request_json(self, path, payload):
        try:
            data = json.loads(self._request(path, payload))
        except ValueError:
            raise TPLoginError("Invalid JSON from router.") from None
        if not isinstance(data, dict) or data.get("error_code") != 0:
            raise TPLoginError("Router rejected the request. Check authentication and settings.")
        return data

    def login(self):
        self.stok = None
        if not self.password:
            raise TPLoginError("TPLOGIN_AUTH_PASSWORD is required.")
        if not (self.auth_key and self.auth_dictionary):
            self._fetch_auth_params()
        encrypted = self._security_encode(
            self.auth_key or self.DEFAULT_AUTH_KEY, self.password,
            self.auth_dictionary or self.DEFAULT_AUTH_DICTIONARY,
        )
        data = self._request_json("/", {"method": "do", "login": {"password": encrypted}})
        token = data.get("stok")
        if not isinstance(token, str) or not token:
            raise TPLoginError("No session returned by router.")
        self.stok = unquote(token)
        return self.stok

    def get_stok(self):
        return self.stok or self.login()

    def _ds_request(self, method, payload):
        path = f"/stok={quote(self.get_stok(), safe='')}/ds"
        return self._request_json(path, {"method": method, **payload})

    def _read(self, module, name, kind="name"):
        data = _require_success(self._ds_request("get", {module: {kind: name}}))
        try:
            item = data[module][name]
        except (KeyError, TypeError):
            raise TPLoginError(f"Missing router data for {module}.{name}.") from None
        if not isinstance(item, list if kind == "table" else dict):
            raise TPLoginError(f"Invalid router data for {module}.{name}.")
        return item

    def get_device_info(self):
        info = self._read("device_info", "info")
        fields = ("device_name", "device_model", "device_info", "hw_version", "sw_version",
                  "product_id", "vendor_id", "language", "domain_name", "enable_dns",
                  "sys_software_revision", "sys_software_revision_minor", "model", "product_name")
        safe = {k: info[k] for k in fields if k in info and isinstance(info[k], (str, int))}
        return {"device_info": {"info": safe}, "error_code": 0}

    def get_wan_status(self):
        """Return the router's WAN IPv4 and selected non-secret status fields."""
        status = self._read("network", "wan_status")
        ip = status.get("ipaddr")
        try:
            if not isinstance(ip, str) or IPv4Address(ip).is_unspecified:
                raise ValueError
        except ValueError:
            raise TPLoginError("No valid WAN IPv4 address reported by router.") from None
        fields = ("ipaddr", "netmask", "gateway", "proto", "link_status", "pri_dns",
                  "snd_dns", "up_time", "phy_status")
        return {k: status[k] for k in fields if k in status and isinstance(status[k], (str, int))}

    def list_virtual_servers_raw(self):
        return self._read("firewall", "redirect", "table")

    def get_virtual_servers(self):
        return self.list_virtual_servers_raw()

    @staticmethod
    def _rules(table):
        """Normalize numeric fields without losing device-specific data on write."""
        rules = {}
        for item in table:
            if not isinstance(item, dict) or len(item) != 1:
                raise TPLoginError("Malformed virtual server entry.")
            name, entry = next(iter(item.items()))
            if not isinstance(name, str) or not name or name in rules or not isinstance(entry, dict):
                raise TPLoginError("Invalid or duplicate virtual server name.")
            try:
                start = int(entry["src_dport_start"])
                end = int(entry.get("src_dport_end") or start)
                rule = _mapping(start, end, entry["dest_ip"], int(entry["dest_port"]),
                                entry.get("proto", "all").lower())
                if not 1 <= start <= end <= 65535 or not isinstance(rule["dest_ip"], str):
                    raise ValueError
            except (KeyError, ValueError, TypeError, AttributeError):
                raise TPLoginError("Incomplete virtual server entry.") from None
            rules[name] = {"name": name, **rule}
        return rules

    def list_virtual_servers(self):
        return list(self._rules(self.list_virtual_servers_raw()).values())

    def add_virtual_server(self, src_port_start, src_port_end, dest_ip, dest_port, proto="all"):
        validate_mapping(src_port_start, src_port_end, dest_ip, dest_port, proto)
        rules = self.list_virtual_servers()
        check_conflicts(rules, src_port_start, src_port_end, proto)
        indices = [int(r["name"][9:]) for r in rules if re.fullmatch(r"redirect_[0-9]+", r["name"])]
        payload = {
            "table": "redirect",
            "name": f"redirect_{max(indices, default=0) + 1}",
            "para": _mapping(src_port_start, src_port_end, dest_ip, dest_port, proto),
        }
        _require_success(self._ds_request("add", {"firewall": payload}))
        return True

    def delete_virtual_server(self, name: str):
        if name not in self._rules(self.list_virtual_servers_raw()):
            raise ValueError("No matching virtual server.")
        _require_success(self._ds_request("delete", {"firewall": {"name": [name]}}))
        return True

    def update_virtual_server(self, name, src_port_start, src_port_end, dest_ip, dest_port,
                              proto=None, *, dry_run=False):
        """Patch one named IPv4 mapping. Never substitute delete/add for a failed set."""
        validate_mapping(src_port_start, src_port_end, dest_ip, dest_port, proto)
        table = self.list_virtual_servers_raw()
        rules = self._rules(table)
        if name not in rules:
            raise ValueError("No matching virtual server.")
        before = rules[name]
        if not before["dest_ip"] or before["proto"] not in {"all", "tcp", "udp"}:
            raise ValueError("Unsupported source mapping. Expected an IPv4 virtual server.")
        proto = before["proto"] if proto is None else proto
        check_conflicts(rules.values(), src_port_start, src_port_end, proto, exclude=name)
        after = {"name": name, **_mapping(src_port_start, src_port_end, dest_ip, dest_port, proto)}
        delta = {key: value for key, value in after.items() if value != before[key]}
        result = {"before": before, "after": after, "changed": bool(delta), "dry_run": dry_run}
        if dry_run or not delta:
            return result

        _require_success(self._ds_request("set", {"firewall": {name: delta}}))
        # Also check the board-specific fields that are not part of the CLI spec.
        updated = self.list_virtual_servers_raw()
        old_entry = next(row[name] for row in table if name in row)
        new_entry = next((row[name] for row in updated if name in row), {})
        if self._rules(updated) != {**rules, name: after} or any(
            new_entry.get(key) != value for key, value in old_entry.items() if key not in before
        ):
            raise TPLoginError("Update could not be verified. Check the router before retrying.")
        return result

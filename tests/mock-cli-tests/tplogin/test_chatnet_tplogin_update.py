"""Exercise the real command tree and TPLogin against an in-memory router."""

import json
from copy import deepcopy

import pytest
from click.testing import CliRunner

import chatnet
from chatnet.cli import main
from chatnet.tplogin import TPLogin


WAN = {
    "ipaddr": "172.20.4.9", "netmask": "255.255.255.0", "gateway": "172.20.4.1",
    "proto": "dhcp", "link_status": "1", "pri_dns": "192.0.2.1",
    "snd_dns": "192.0.2.2", "up_time": "123", "phy_status": "1",
}
GET_RULES = ("get", {"firewall": {"table": "redirect"}})
OLD = "8022:192.168.1.20:22"
NEW = "8022:192.168.1.21:22"
TARGET = "redirect_2"


class Router:
    def __init__(self):
        self.calls = []
        self.failure = None
        self.wan = dict(WAN, password="not-for-output", stok="hidden-token")
        self.rules = {
            "redirect_1": dict(src_dport_start="9000", src_dport_end="9010",
                               dest_ip="192.168.1.10", dest_port="80", proto="all"),
            TARGET: dict(src_dport_start="8022", src_dport_end="8022",
                         dest_ip="192.168.1.20", dest_port="22", proto="tcp",
                         wan_port="0", dest_ip6="%3A%3A"),
        }

    def request(self, method, payload):
        self.calls.append((method, deepcopy(payload)))
        if self.failure == method:
            return None
        if method == "get":
            if payload == {"network": {"name": "wan_status"}}:
                return {"network": {"wan_status": deepcopy(self.wan)}}
            if payload == {"device_info": {"name": "info"}}:
                return {"device_info": {"info": {"model": "TL-TEST"}}}
            assert (method, payload) == GET_RULES
            if self.failure == "readback" and len(self.calls) > 1:
                return None
            return {"firewall": {"redirect": [{k: deepcopy(v)} for k, v in self.rules.items()]}}

        data = payload["firewall"]
        if method == "set":
            if self.failure != "stale":
                self.rules[TARGET].update(data[TARGET])
        elif method == "add":
            assert data["table"] == "redirect" and data["name"] not in self.rules
            self.rules[data["name"]] = deepcopy(data["para"])
        elif method == "delete":
            (name,) = data["name"]
            del self.rules[name]
        else:
            pytest.fail(f"Unexpected method {method}")
        return {"error_code": 0}


@pytest.fixture
def router(monkeypatch, tmp_path):
    monkeypatch.setenv("CHATARCH_HOME", str(tmp_path))
    monkeypatch.setenv("TPLOGIN_URL", "http://router.invalid")
    monkeypatch.setenv("TPLOGIN_AUTH_PASSWORD", "fake-password")
    for field in chatnet.TPLinkConfig.get_fields().values():
        monkeypatch.setattr(field, "value", field.default)
    device = Router()
    monkeypatch.setattr(TPLogin, "_ds_request", device.request)
    monkeypatch.setattr(TPLogin, "login", lambda self: pytest.fail("Unexpected real login"))
    return device


def run(*args, fail=False):
    result = CliRunner().invoke(main, ["tplogin", *args], catch_exceptions=False)
    for secret in ("fake-password", "not-for-output", "hidden-token"):
        assert secret not in result.output
    assert (result.exit_code != 0) == fail, result.output
    return result.output


def test_wan_filters_device_fields(router):
    assert run("wan", "-I").strip() == WAN["ipaddr"]
    assert json.loads(run("wan", "--json", "-I")) == WAN
    assert chatnet.TPLogin().get_wan_status() == WAN
    assert router.calls == [("get", {"network": {"name": "wan_status"}})] * 3


def test_wan_missing_password(router, monkeypatch):
    monkeypatch.delenv("TPLOGIN_AUTH_PASSWORD")
    run("wan", "-I", fail=True)
    assert not router.calls

    def ask_password(prompt, *, default, password):
        assert password and not default
        return "fake-password"

    monkeypatch.setattr("chatstyle.core.interactive.is_interactive_available", lambda: True)
    monkeypatch.setattr("chatstyle.tui.prompt.ask_text", ask_password)
    assert run("wan", "-i").strip() == WAN["ipaddr"]


@pytest.mark.parametrize("ip", [None, "", "invalid", "0.0.0.0"])
def test_wan_failure(router, ip):
    if ip is None:
        router.failure = "get"
    else:
        router.wan["ipaddr"] = ip
    run("wan", "-I", fail=True)


@pytest.mark.parametrize(("spec", "options", "changes"), [
    (NEW, [], {"dest_ip": "192.168.1.21"}),
    ("8030-8032:192.168.1.20:23", ["--proto", "udp"],
     {"src_dport_start": "8030", "src_dport_end": "8032", "dest_port": "23", "proto": "udp"}),
])
def test_update_only_changed_fields(router, spec, options, changes):
    expected = deepcopy(router.rules)
    expected[TARGET].update(changes)
    output = run("ufw", "update", spec, "--name", TARGET, *options, "-I")
    assert router.calls == [GET_RULES, ("set", {"firewall": {TARGET: changes}}), GET_RULES]
    assert router.rules == expected
    for text in (TARGET, OLD, spec, "tcp", expected[TARGET]["proto"]):
        assert text in output.lower()


def test_update_preview_and_unchanged(router):
    output = run("ufw", "update", NEW, "--name", TARGET, "--dry-run", "-I")
    assert all(part in output for part in (TARGET, OLD, NEW, "dry-run"))
    assert "unchanged" in run("ufw", "update", OLD, "--name", TARGET, "-I")
    assert router.calls == [GET_RULES, GET_RULES]


def test_update_interactive_missing_spec(router, monkeypatch):
    monkeypatch.setattr("chatstyle.core.interactive.is_interactive_available", lambda: True)
    monkeypatch.setattr("chatstyle.tui.prompt.ask_text", lambda *a, **kw: NEW)
    assert NEW in run("ufw", "update", "--name", TARGET, "--dry-run", "-i")
    assert router.calls == [GET_RULES]


@pytest.mark.parametrize("args", [
    [NEW], ["--name", TARGET], [NEW, "--name", "redirect_99"],
    ["0:192.168.1.21:22", "--name", TARGET],
    ["9005-9015:192.168.1.21:22", "--name", TARGET],
    ["8032-8030:192.168.1.21:22", "--name", TARGET],
    ["8022:999.1.2.3:22", "--name", TARGET],
    ["8022:192.168.1.21:65536", "--name", TARGET],
])
def test_update_failure_no_write(router, args):
    run("ufw", "update", *args, "-I", fail=True)
    assert all(call == GET_RULES for call in router.calls)


@pytest.mark.parametrize(("fault", "methods"), [
    ("get", ["get"]), ("set", ["get", "set"]),
    ("readback", ["get", "set", "get"]), ("stale", ["get", "set", "get"]),
])
def test_update_failure_device(router, fault, methods):
    router.failure = fault
    run("ufw", "update", NEW, "--name", TARGET, "-I", fail=True)
    assert [method for method, _ in router.calls] == methods


def test_legacy_inspection(router):
    assert "TL-TEST" in run("info")
    output = run("ufw", "status")
    assert run("ufw") == output
    assert all(name in output for name in router.rules)


def test_legacy_backup_round_trip(router, tmp_path):
    path = tmp_path / "rules.json"
    spec = "8040:192.168.1.20:53"
    run("ufw", "add", spec, "--proto", "udp", "-I")
    expected = deepcopy(router.rules)
    run("ufw", "dump", str(path))
    backup = json.loads(path.read_text(encoding="utf-8"))
    assert backup["rules"] == [
        {"spec": "9000-9010:192.168.1.10:80", "proto": "all"},
        {"spec": OLD, "proto": "tcp"},
        {"spec": spec, "proto": "udp"},
    ]
    assert set(backup) == {"format", "rules"}
    assert backup["format"] == "chattool.tplogin.ufw.v1"
    run("ufw", "delete", "--name", "redirect_3")
    assert "redirect_3" not in router.rules
    run("ufw", "load", str(path))
    run("ufw", "load", str(path), "--merge")
    assert router.rules == expected
    assert [method for method, _ in router.calls if method != "get"] == ["add", "delete", "add"]


@pytest.mark.parametrize("rules", [[], [OLD, NEW]])
def test_legacy_failure_preflight(router, tmp_path, rules):
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps({"rules": rules}), encoding="utf-8")
    run("ufw", "load", str(path), "--replace", "-I", fail=True)
    assert all(call == GET_RULES for call in router.calls)

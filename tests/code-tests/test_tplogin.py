"""Offline tests for TPLogin configuration and the HTTP boundary."""

import json
from io import BytesIO
from traceback import format_exception
from unittest.mock import patch

import pytest
from chatenv import EnvStore

from chatnet import TPLinkConfig, TPLogin, TPLoginError


URL = "http://router.invalid"
PASSWORD = "dummy-router-password"
TOKEN = "dummy-session-token"


def test_legacy_config_and_local_check(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("CHATARCH_HOME", str(tmp_path))
    for field in TPLinkConfig.get_fields().values():
        monkeypatch.setattr(field, "value", field.default)
        monkeypatch.delenv(field.env_key, raising=False)
    store = EnvStore(tmp_path / "envs")
    path = store.save_active(TPLinkConfig, {"TPLOGIN_URL": URL, "TPLOGIN_AUTH_PASSWORD": PASSWORD})
    assert path == tmp_path / "envs" / "TPLink" / ".env"
    assert TPLinkConfig.TPLOGIN_AUTH_PASSWORD.is_sensitive
    for alias in ("tplink", "tplogin"):
        assert TPLinkConfig.get_config_by_alias(alias) is TPLinkConfig

    with patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("Unexpected HTTP")) as http:
        client = TPLogin()
        assert (client.url, client.password) == (URL, PASSWORD)
        TPLinkConfig.test()
        http.assert_not_called()
    output = capsys.readouterr()
    assert PASSWORD not in output.out + output.err


@pytest.mark.parametrize("failure", ["transport", "malformed", "rejected"])
def test_write_failure_redacts_and_never_retries(failure, caplog, capsys):
    client = TPLogin(URL, PASSWORD)
    client.stok = TOKEN
    rule = dict(src_dport_start="8022", dest_ip="192.168.1.20", dest_port="22", proto="tcp")
    table = {"error_code": 0, "firewall": {"redirect": [{"redirect_1": rule}]}}
    response = {
        "transport": OSError(f"Failure at /stok={TOKEN}/ds"),
        "malformed": BytesIO(f"not JSON: {PASSWORD}".encode()),
        "rejected": BytesIO(json.dumps({"error_code": 1, "stok": TOKEN, "password": PASSWORD}).encode()),
    }[failure]
    with patch.object(client._opener, "open", side_effect=[BytesIO(json.dumps(table).encode()), response]) as http:
        with pytest.raises(TPLoginError) as error:
            client.update_virtual_server("redirect_1", 8022, None, "192.168.1.21", 22)
    requests = [call.args[0] for call in http.call_args_list]
    assert [json.loads(request.data)["method"] for request in requests] == ["get", "set"]
    output = capsys.readouterr()
    text = "".join(format_exception(error.value)) + caplog.text + output.out + output.err
    assert PASSWORD not in text and TOKEN not in text


@pytest.mark.parametrize("url", [f"http://admin:{PASSWORD}@router.invalid", f"{URL}/?stok={TOKEN}"])
def test_invalid_url_does_not_echo_credentials(url):
    with pytest.raises(ValueError) as error:
        TPLogin(url, PASSWORD)
    assert PASSWORD not in str(error.value) and TOKEN not in str(error.value)


@pytest.mark.parametrize("start,end,ip,port", [
    (8000, 8001, "192.168.1.20", 65535),
    (8000, None, "0.0.0.0", 80),
    (8000, None, "224.0.0.1", 80),
])
def test_invalid_mapping_fails_before_io(start, end, ip, port):
    client = TPLogin(URL, PASSWORD)
    with patch.object(client._opener, "open", side_effect=AssertionError("Unexpected HTTP")) as http:
        with pytest.raises(ValueError):
            client.update_virtual_server("redirect_1", start, end, ip, port)
        http.assert_not_called()

"""Synthetic-only offline contracts; no network, capture or GPU execution."""
import json
import os
from pathlib import Path
import stat
import subprocess

import pytest
from click.testing import CliRunner

from chatnet.cli import main
from chatnet.wifi_audit import build_candidates, default_wifi_state_dir, validate_hashes, verify_candidates

SSID = "LAB-SYNTHETIC"
AP = "020000000001"
CLIENT = "020000000002"
SECRET = "Synthetic-Only-Passphrase"


def record(kind="01", ssid=SSID, ap=AP):
    tail = ["", "", ""]
    if kind == "02":
        eapol = bytearray(99)
        eapol[0:4] = bytes([2,3,0,95])
        tail = ["01"*32, eapol.hex(), "00"]
    return "*".join(["WPA",kind,"ab"*16,ap,CLIENT,ssid.encode().hex(),*tail])+"\n"


def inputs(tmp_path):
    hashes, candidates = tmp_path/"input.hc22000", tmp_path/"words.txt"
    hashes.write_text(record())
    candidates.write_text(SECRET+"\n"+SECRET+"\n")
    return hashes, candidates


def fake_hashcat(tmp_path, code, with_match=None):
    if with_match is None:
        with_match=code==0
    executable = tmp_path/"fake-hashcat"
    executable.write_text("#!/usr/bin/env python3\nimport os,sys\nfrom pathlib import Path\n"
                          "assert os.umask(0o077)==0o077\n"
                          "assert '--force' not in sys.argv and '--benchmark' not in sys.argv\n"
                          "assert '--potfile-disable' in sys.argv and '--restore-disable' in sys.argv\n"
                          "assert '--wordlist-autohex-disable' in sys.argv\n"
                          "print('Synthetic-Only-Passphrase')\n"
                          +( "Path(sys.argv[sys.argv.index('--outfile')+1]).write_text('Synthetic-Only-Passphrase\\n')\n" if with_match else "")
                          +f"sys.exit({code})\n")
    executable.chmod(0o700)
    return executable


def test_default_state_and_candidate_bounds_permissions(tmp_path, monkeypatch):
    monkeypatch.setenv("CHATARCH_HOME", "")
    assert default_wifi_state_dir()==Path.home()/".chatarch/state/chatnet/wifi"
    monkeypatch.setenv("CHATARCH_HOME",str(tmp_path/"arch"))
    wordlist=tmp_path/"words.txt"
    wordlist.write_text("short\n"+SECRET+"\n"+SECRET+"\n"+"x"*64+"\n")
    result=build_candidates([SSID,SSID],wordlist,limit=3)
    assert default_wifi_state_dir()==tmp_path/"arch/state/chatnet/wifi"
    assert SECRET not in json.dumps(result)
    for item in result["files"]:
        path=Path(item["path"])
        words=path.read_text().splitlines()
        assert len(words)==len(set(words))==3
        assert all(8<=len(v.encode())<=63 for v in words)
        assert stat.S_IMODE(path.stat().st_mode)==0o600
        assert stat.S_IMODE(path.parent.stat().st_mode)==0o700
    with pytest.raises(ValueError,match="1..10000"):
        build_candidates([SSID],wordlist,limit=10001)


@pytest.mark.parametrize("kind",["01","02"])
def test_hc22000_accepts_scoped_supported_types(tmp_path,kind):
    path=tmp_path/"hashes"
    path.write_text(record(kind))
    assert validate_hashes(path,SSID,"02:00:00:00:00:01")==path.read_bytes()


@pytest.mark.parametrize("value",[
    record(ssid="OTHER-SYNTHETIC"), record(ap="020000000003"), record("03"),
    record().replace("ab"*16,"not-hex"), record("02").replace("0203005f","02030001"),
])
def test_hc22000_rejects_wrong_scope_and_bad_fields(tmp_path,value):
    path=tmp_path/"hashes"
    path.write_text(value)
    with pytest.raises(ValueError):
        validate_hashes(path,SSID,AP)


@pytest.mark.parametrize("code,status,count",[(0,"matched",1),(1,"exhausted",0),(2,"backend_error",0)])
def test_bounded_fake_backend_status_and_secret_files(tmp_path,code,status,count):
    hashes,candidates=inputs(tmp_path)
    result=verify_candidates(fake_hashcat(tmp_path,code),hashes,candidates,SSID,AP,state_dir=tmp_path/"state")
    assert result["status"]==status
    assert result["candidate_count"]==1
    assert result["match_count"]==count
    assert SECRET not in json.dumps(result)
    for path in Path(result["state_dir"]).rglob("*"):
        assert stat.S_IMODE(path.stat().st_mode)==(0o700 if path.is_dir() else 0o600)


def test_exhausted_can_include_partial_matches(tmp_path):
    hashes,candidates=inputs(tmp_path)
    hashes.write_text(record()+record().replace("ab"*16,"cd"*16))
    result=verify_candidates(fake_hashcat(tmp_path,1,with_match=True),hashes,candidates,
                             SSID,AP,state_dir=tmp_path/"state")
    assert result["status"]=="exhausted"
    assert result["match_count"]==1
    assert SECRET not in json.dumps(result)


def test_timeout_terminates_own_process_group(tmp_path,monkeypatch):
    hashes,candidates=inputs(tmp_path)
    backend=fake_hashcat(tmp_path,1)
    real_popen=subprocess.Popen
    seen=[]
    def fast_timeout(*args,**kwargs):
        process=real_popen(*args,**kwargs)
        real_wait=process.wait
        def wait(timeout=None):
            if timeout==31:
                seen.append(process.pid)
                raise subprocess.TimeoutExpired(args[0],timeout)
            return real_wait(timeout=timeout)
        process.wait=wait
        return process
    monkeypatch.setattr("chatnet.wifi_audit.subprocess.Popen",fast_timeout)
    result=verify_candidates(backend,hashes,candidates,SSID,AP,runtime=1,state_dir=tmp_path/"state")
    assert result["status"]=="timed_out"
    with pytest.raises(ProcessLookupError):
        os.killpg(seen[0],0)


def test_wifi_cli_tree_and_exhausted_is_success(tmp_path):
    hashes,candidates=inputs(tmp_path)
    runner=CliRunner()
    tree=runner.invoke(main,["--tree"])
    assert tree.exit_code==0
    assert "wifi" in tree.output and "candidates" in tree.output and "verify" in tree.output
    result=runner.invoke(main,["wifi","verify","--hashcat",str(fake_hashcat(tmp_path,1)),
                        "--hashes",str(hashes),"--candidates",str(candidates),"--ssid",SSID,
                        "--bssid",AP,"--state-dir",str(tmp_path/"state")])
    assert result.exit_code==0,result.output
    assert json.loads(result.output)["status"]=="exhausted"
    assert SECRET not in result.output


def test_oversize_input_rejected_before_launch(tmp_path):
    hashes,candidates=inputs(tmp_path)
    hashes.write_bytes(b"x"*(2*1024*1024+1))
    with pytest.raises(ValueError,match="2 MiB"):
        verify_candidates(tmp_path/"does-not-exist",hashes,candidates,SSID,AP,state_dir=tmp_path/"state")
    assert not (tmp_path/"state").exists()


def test_fifo_input_rejected_without_waiting_or_launching(tmp_path):
    hashes,candidates=inputs(tmp_path)
    fifo=tmp_path/"input-fifo"
    os.mkfifo(fifo)
    with pytest.raises(ValueError,match="regular file"):
        verify_candidates(tmp_path/"does-not-exist",fifo,candidates,SSID,AP,state_dir=tmp_path/"state")
    assert not (tmp_path/"state").exists()


def test_radio_cli_is_thin_and_requires_explicit_interruption(monkeypatch):
    calls=[]
    def fake(operation,**kwargs):
        calls.append((operation,kwargs))
        return {"status":"ok"}
    monkeypatch.setattr("chatnet.wifi_radio.radio_operation",fake)
    runner=CliRunner()
    assert runner.invoke(main,["wifi","radio","status"]).exit_code==0
    rejected=runner.invoke(main,["wifi","radio","channel","--channel","6"])
    assert rejected.exit_code==2
    assert len(calls)==1
    accepted=runner.invoke(main,["wifi","radio","channel","--channel","6","--allow-disassociate"])
    assert accepted.exit_code==0
    assert calls[-1][0]=="channel" and calls[-1][1]["allow_disassociate"] is True


def test_observe_cli_propagates_capture_status(monkeypatch):
    def low_level_must_not_run(*args,**kwargs):
        raise AssertionError("public CLI must use the supervised wrapper")
    monkeypatch.setattr("chatnet.wifi_capture.observe",low_level_must_not_run)
    monkeypatch.setattr("chatnet.wifi_capture.observe_supervised",lambda *args,**kwargs:{"status":"unsupported","exit_code":2})
    result=CliRunner().invoke(main,["wifi","observe","--interface","test0","--target-ssid",SSID])
    assert result.exit_code==2
    assert json.loads(result.output)["status"]=="unsupported"


def test_observe_cli_accepts_backend_boundary_values(monkeypatch):
    calls=[]
    def supervised(*args,**kwargs):
        calls.append(kwargs)
        return {"status":"completed","exit_code":0}
    monkeypatch.setattr("chatnet.wifi_capture.observe_supervised",supervised)
    result=CliRunner().invoke(main,["wifi","observe","--interface","test0","--target-ssid",SSID,
                                  "--duration","180","--max-bytes","24"])
    assert result.exit_code==0,result.output
    assert calls[0]["duration"]==180 and calls[0]["max_bytes"]==24


@pytest.mark.parametrize("option,value",[("--duration","181"),("--max-bytes","23")])
def test_observe_cli_rejects_bounds_before_capture(option,value):
    result=CliRunner().invoke(main,["wifi","observe","--interface","test0","--target-ssid",SSID,option,value])
    assert result.exit_code==2
    assert "Invalid value" in result.output

"""Bounded offline Wi-Fi candidate preparation and scoped Hashcat verification."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import tempfile
from typing import Iterable

MAX_INPUT_BYTES = 2 * 1024 * 1024
MAX_HASH_LINES = 1024
MAX_CANDIDATES = 10000
MAX_SSIDS = 16


def default_wifi_state_dir() -> Path:
    return Path(os.environ.get("CHATARCH_HOME") or "~/.chatarch").expanduser() / "state/chatnet/wifi"


def private_directory(path: Path) -> Path:
    path = path.expanduser().absolute()
    if path.is_symlink():
        raise ValueError("state/output directory must not be a symlink")
    missing = []
    cursor = path
    while not cursor.exists():
        missing.append(cursor)
        cursor = cursor.parent
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    for created in missing:
        created.chmod(0o700)
    path.chmod(0o700)
    return path


def _write_private(path: Path, content: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(content)


def _read_bounded(path: Path) -> bytes:
    # Nonblocking open plus fstat rejects FIFOs/devices without waiting on input.
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("input must be a regular file")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read(MAX_INPUT_BYTES + 1)
    finally:
        os.close(fd)
    if len(data) > MAX_INPUT_BYTES:
        raise ValueError("input exceeds the 2 MiB limit")
    return data


def _ssid_bytes(ssid: str) -> bytes:
    encoded = ssid.encode("utf-8")
    if not 1 <= len(encoded) <= 32 or any(c in ssid for c in "\x00\r\n"):
        raise ValueError("SSID must contain 1..32 UTF-8 bytes without NUL or line breaks")
    return encoded


def _valid_candidate(value: str) -> bool:
    return not any(c in value for c in "\x00\r\n") and 8 <= len(value.encode("utf-8")) <= 63


def _candidate_lines(path: Path, strict: bool = False) -> list[str]:
    try:
        lines = _read_bounded(path).decode("utf-8").splitlines()
    except UnicodeError as exc:
        raise ValueError("candidate input must be UTF-8") from exc
    if len(lines) > 100000:
        raise ValueError("candidate input exceeds the 100000-line limit")
    values = []
    seen = set()
    for value in lines:
        if not _valid_candidate(value):
            if strict:
                raise ValueError("candidate input contains a value outside 8..63 bytes")
            continue
        if value not in seen:
            seen.add(value)
            values.append(value)
    if strict and not 1 <= len(values) <= MAX_CANDIDATES:
        raise ValueError("verification requires 1..10000 unique candidates")
    return values


def build_candidates(ssids: Iterable[str], wordlist: Path, output_dir: Path | None = None,
                     limit: int = 5000) -> dict:
    names = list(dict.fromkeys(ssids))
    if not 1 <= len(names) <= MAX_SSIDS:
        raise ValueError("provide 1..16 distinct SSIDs")
    if not 1 <= limit <= MAX_CANDIDATES:
        raise ValueError("candidate limit must be 1..10000")
    for name in names:
        _ssid_bytes(name)
    common = _candidate_lines(wordlist)
    planned = {}
    results = []
    for ssid in names:
        cases = list(dict.fromkeys([ssid, ssid.lower(), ssid.upper(), ssid.title()]))
        bases = list(dict.fromkeys(cases + [name.replace(" ", "") for name in cases]))
        variants = [base + suffix for base in bases
                    for suffix in ("", "123", "1234", "123456", "!", "2026", "2026!", "88888888")]
        candidates = list(dict.fromkeys(v for v in variants + common if _valid_candidate(v)))[:limit]
        if not candidates:
            raise ValueError("no valid candidates remain after filtering")
        data = ("\n".join(candidates) + "\n").encode("utf-8")
        filename = "ssid-" + hashlib.sha256(_ssid_bytes(ssid)).hexdigest()[:16] + ".txt"
        planned[filename] = data
        results.append({"ssid":ssid, "file":filename, "count":len(candidates),
                        "sha256":hashlib.sha256(data).hexdigest()})
    manifest = {"status":"prepared", "guesses_only":True, "validated":False,
                "limit_per_ssid":limit, "wordlist_sha256":hashlib.sha256(_read_bounded(wordlist)).hexdigest(),
                "networks":results}
    planned["manifest.json"] = (json.dumps(manifest, ensure_ascii=False, indent=2)+"\n").encode("utf-8")
    directory = private_directory(output_dir or default_wifi_state_dir() / "candidates")
    for filename, data in planned.items():
        dest = directory / filename
        if dest.is_symlink() or (dest.exists() and _read_bounded(dest) != data):
            raise ValueError("refusing to overwrite different candidate output")
    for filename, data in planned.items():
        dest = directory / filename
        if not dest.exists():
            _write_private(dest, data)
        dest.chmod(0o600)
    return {"status":"prepared", "guesses_only":True, "validated":False,
            "manifest":str(directory / "manifest.json"),
            "files":[{"path":str(directory / item["file"]), "count":item["count"]} for item in results]}


def normalize_bssid(value: str) -> str:
    if not re.fullmatch(r"(?:[0-9a-fA-F]{12}|(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2})", value):
        raise ValueError("BSSID must be six hex bytes, with optional colons")
    normalized = value.replace(":", "").lower()
    raw = bytes.fromhex(normalized)
    if raw == b"\x00"*6 or raw[0] & 1:
        raise ValueError("BSSID must be a nonzero unicast address")
    return normalized


def validate_hashes(path: Path, ssid: str, bssid: str) -> bytes:
    wanted_ssid, wanted_ap = _ssid_bytes(ssid), normalize_bssid(bssid)
    try:
        lines = _read_bounded(path).decode("ascii").splitlines()
    except UnicodeError as exc:
        raise ValueError("hc22000 input must be ASCII") from exc
    if not 1 <= len(lines) <= MAX_HASH_LINES:
        raise ValueError("provide 1..1024 hc22000 records")
    for number, line in enumerate(lines, 1):
        fields = line.split("*")
        prefix = "hc22000 line %d: " % number
        if len(fields) != 9 or fields[0] != "WPA" or fields[1] not in {"01", "02"}:
            raise ValueError(prefix + "only nine-field WPA*01/WPA*02 records are supported")
        for value, size in [(fields[2],32), (fields[3],12), (fields[4],12)]:
            if not re.fullmatch(r"[0-9a-fA-F]{%d}" % size, value):
                raise ValueError(prefix + "invalid MIC/PMKID or MAC hex field")
        if not re.fullmatch(r"(?:[0-9a-fA-F]{2}){1,32}", fields[5]):
            raise ValueError(prefix + "invalid SSID hex field")
        if fields[3].lower() != wanted_ap or bytes.fromhex(fields[5]) != wanted_ssid:
            raise ValueError(prefix + "SSID/AP outside the explicitly selected scope")
        if fields[1] == "01":
            if fields[6] or fields[7] or (fields[8] and not re.fullmatch(r"[0-9a-fA-F]{2}", fields[8])):
                raise ValueError(prefix + "invalid PMKID trailing fields")
        else:
            if not re.fullmatch(r"[0-9a-fA-F]{64}", fields[6]) or not re.fullmatch(r"(?:[0-9a-fA-F]{2}){99,256}", fields[7]):
                raise ValueError(prefix + "invalid AP nonce or EAPOL size/hex")
            if not re.fullmatch(r"[0-9a-fA-F]{2}", fields[8]) or (int(fields[8],16) & 7) > 5:
                raise ValueError(prefix + "invalid EAPOL message-pair field")
            eapol = bytes.fromhex(fields[7])
            if eapol[1] != 3 or int.from_bytes(eapol[2:4], "big") != len(eapol)-4:
                raise ValueError(prefix + "invalid EAPOL-Key header/length")
    return ("\n".join(dict.fromkeys(lines))+"\n").encode("ascii")


def _stop_group(process: subprocess.Popen) -> None:
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=3)
            # A reaped leader does not prove its helper processes have exited.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            return
        except subprocess.TimeoutExpired:
            continue


def verify_candidates(hashcat: Path, hashes: Path, candidates: Path, ssid: str, bssid: str,
                      runtime: int = 30, state_dir: Path | None = None,
                      device: int = 1, backend: str = "auto") -> dict:
    if os.name != "posix":
        raise ValueError("bounded process-group verification requires a POSIX host")
    if not 1 <= runtime <= 120 or not 1 <= device <= 128 or backend not in {"auto","cuda","opencl"}:
        raise ValueError("invalid runtime, device or backend")
    normalized_hashes = validate_hashes(hashes, ssid, bssid)
    words = _candidate_lines(candidates, strict=True)
    binary = Path(hashcat).expanduser().resolve()
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise ValueError("Hashcat path must name an executable file")
    root = private_directory(state_dir or default_wifi_state_dir())
    run_dir = Path(tempfile.mkdtemp(prefix="verify-", dir=root))
    for name, data in [("input.hc22000",normalized_hashes), ("candidates.txt",("\n".join(words)+"\n").encode("utf-8"))]:
        _write_private(run_dir / name, data)
    env = os.environ.copy()
    for key, folder in {"TMPDIR":"tmp", "XDG_CACHE_HOME":"xdg-cache", "XDG_DATA_HOME":"xdg-data",
                        "CUDA_CACHE_PATH":"cuda-cache", "__GL_SHADER_DISK_CACHE_PATH":"shader-cache"}.items():
        env[key] = str(private_directory(run_dir / folder))
    env["CUDA_CACHE_MAXSIZE"] = "33554432"
    for folder in ["profile","cache"]:
        private_directory(run_dir / folder)
    matches = run_dir / "matches.txt"
    _write_private(matches, b"")
    argv = [str(binary), "-m","22000","-a","0","-d",str(device),
            "--potfile-disable","--restore-disable","--logfile-disable","--wordlist-autohex-disable", "--runtime",str(runtime),
            "--session",run_dir.name,"--profile-dir",str(run_dir/"profile"),
            "--cache-path",str(run_dir/"cache"),"--outfile",str(matches),"--outfile-format","2",
            "--hwmon-temp-abort","80"]
    if backend == "cuda":
        argv.append("--backend-ignore-opencl")
    elif backend == "opencl":
        argv.append("--backend-ignore-cuda")
    argv.extend([str(run_dir/"input.hc22000"),str(run_dir/"candidates.txt")])
    timed_out = False
    with os.fdopen(os.open(run_dir/"stdout.log",os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as stdout, \
         os.fdopen(os.open(run_dir/"stderr.log",os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as stderr:
        process = subprocess.Popen(argv, cwd=binary.parent, env=env, stdin=subprocess.DEVNULL,
                                   stdout=stdout, stderr=stderr, start_new_session=True,
                                   umask=0o077)
        try:
            code = process.wait(timeout=runtime+30)
        except subprocess.TimeoutExpired:
            timed_out = True
            _stop_group(process)
            code = process.returncode
        except BaseException:
            _stop_group(process)
            raise
        finally:
            if process.poll() is not None:
                _stop_group(process)
    count = len(_read_bounded(matches).splitlines())
    status = "timed_out" if timed_out or code == 4 else (
        "matched" if code == 0 and count else "exhausted" if code == 1 else "backend_error")
    result = {"status":status, "exit_code":code, "candidate_count":len(words), "match_count":count,
              "runtime_limit_seconds":runtime, "wall_limit_seconds":runtime+30,
              "state_dir":str(run_dir), "matches_path":str(matches),
              "stdout_path":str(run_dir/"stdout.log"), "stderr_path":str(run_dir/"stderr.log"),
              "online_authentication":False}
    _write_private(run_dir/"result.json",(json.dumps(result,indent=2)+"\n").encode())
    return result

"""Small macOS CoreWLAN radio helper; standalone with Python 3.9+.

Channel selection explicitly permits disassociating this machine. It never
deauthenticates other stations, reads passwords, or changes wired networking.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys


SWIFT_SOURCE = r'''
import Foundation
import CoreWLAN
let args = CommandLine.arguments
func emit(_ value: [String: Any]) {
    if let d = try? JSONSerialization.data(withJSONObject: value, options: [.sortedKeys]),
       let s = String(data: d, encoding: .utf8) { print(s) }
}
guard args.count >= 3, let iface = CWWiFiClient.shared().interface(withName: args[2]) else {
    emit(["error": "interface unavailable"]); exit(2)
}
func status() -> [String: Any] {
    let c = iface.wlanChannel()
    return ["interface": args[2], "power_on": iface.powerOn(),
            "ssid": iface.ssid().map { $0 as Any } ?? NSNull(),
            "bssid": iface.bssid().map { $0 as Any } ?? NSNull(),
            "mode": iface.interfaceMode().rawValue,
            "channel": c.map { $0.channelNumber as Any } ?? NSNull(),
            "channel_width": c.map { $0.channelWidth.rawValue as Any } ?? NSNull(),
            "channel_band": c.map { $0.channelBand.rawValue as Any } ?? NSNull()]
}
do {
    switch args[1] {
    case "status": emit(status())
    case "channel":
        guard args.count == 4, let number = Int(args[3]),
              let supported = iface.supportedWLANChannels() else {
            emit(["error": "channel argument or supported channels unavailable"]); exit(2)
        }
        let choices = supported.filter { $0.channelNumber == number }
        guard Set(choices.map { $0.channelBand.rawValue }).count == 1,
              let selected = choices.sorted(by: { $0.channelWidth.rawValue < $1.channelWidth.rawValue }).first else {
            emit(["error": "channel unsupported or ambiguous across bands"]); exit(2)
        }
        guard iface.powerOn() else {
            emit(["error": "radio is powered off; no implicit power changes"]); exit(2)
        }
        let before = status()
        iface.disassociate()
        try iface.setWLANChannel(selected)
        emit(["before": before, "after": status(), "requested_channel": number,
              "channel_set_returned": true, "original_association_restored": false])
    default: emit(["error": "unknown operation"]); exit(2)
    }
} catch { emit(["error": String(describing: error), "after": status()]); exit(2) }
'''


def _stop_process(process):
    if process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.communicate(timeout=3)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.communicate(timeout=3)


def _run(argv, *, env=None, timeout=10):
    process = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               stdin=subprocess.DEVNULL, env=env, start_new_session=True)
    try:
        out, err = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _stop_process(process)
        raise RuntimeError("CoreWLAN helper timed out") from None
    except BaseException:
        _stop_process(process)
        raise
    if process.returncode:
        message = out.decode("utf-8", errors="replace").strip()
        if not message:
            message = err.decode("utf-8", errors="replace")[-1500:]
        raise RuntimeError(message or "CoreWLAN helper failed")
    return out


def _read_cache(path, limit):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit or info.st_mode & 0o022:
            raise ValueError("helper cache must be a bounded, non-writable-by-others regular file")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            value = stream.read(limit + 1)
        if len(value) > limit:
            raise ValueError("helper cache exceeds size limit")
        return value
    finally:
        os.close(fd)


def radio_operation(operation="status", *, interface="en1", channel=None,
                    allow_disassociate=False, state_dir=None):
    if sys.platform != "darwin":
        raise ValueError("CoreWLAN radio control requires macOS")
    if operation not in ("status", "channel"):
        raise ValueError("unknown radio operation")
    if not interface or not all(c.isalnum() or c in "_-" for c in interface):
        raise ValueError("invalid interface name")
    if operation == "channel" and (not allow_disassociate or not isinstance(channel, int) or not 1 <= channel <= 233):
        raise ValueError("channel selection requires a valid channel and explicit allow_disassociate")
    base = Path(state_dir) if state_dir else Path(os.environ.get("CHATARCH_HOME") or str(Path.home()/".chatarch")) / "state/chatnet/wifi"
    build = base.expanduser().resolve() / "radio-helper"
    if build.is_symlink():
        raise ValueError("helper cache directory cannot be a symbolic link")
    build.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(build, 0o700)
    stamp = hashlib.sha256(b"cache-v2\0" + SWIFT_SOURCE.encode()).hexdigest()[:16]
    source, binary = build / (stamp+".swift"), build / (stamp+".bin")
    receipt = build / (stamp+".sha256")
    if source.is_symlink() or binary.is_symlink() or receipt.is_symlink():
        raise ValueError("helper cache cannot contain symbolic links")
    if source.exists() and _read_cache(source, 65536) != SWIFT_SOURCE.encode():
        raise ValueError("unexpected helper source content")
    if not source.exists():
        with source.open("x") as stream:
            os.chmod(source, 0o600); stream.write(SWIFT_SOURCE)
    env = os.environ.copy()
    for name, suffix in (("TMPDIR", "tmp"), ("CLANG_MODULE_CACHE_PATH", "clang"), ("SWIFT_MODULECACHE_PATH", "swift")):
        directory = build/suffix; directory.mkdir(mode=0o700, exist_ok=True); env[name] = str(directory)
    if not binary.exists():
        if receipt.exists():
            raise ValueError("incomplete helper cache; use a fresh state directory")
        _run(["/usr/bin/swiftc", str(source), "-o", str(binary)], env=env, timeout=40)
        os.chmod(binary, 0o700)
        binary_digest = hashlib.sha256(_read_cache(binary, 16 * 1024 * 1024)).hexdigest()
        with receipt.open("x") as stream:
            os.chmod(receipt, 0o600); stream.write(binary_digest)
    if not receipt.exists() or _read_cache(receipt, 64).decode("ascii") != hashlib.sha256(_read_cache(binary, 16 * 1024 * 1024)).hexdigest():
        raise ValueError("helper binary cache identity mismatch")
    argv = [str(binary), operation, interface]
    if operation == "channel": argv.append(str(channel))
    return json.loads(_run(argv, env=env, timeout=12))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", action="store_true")
    parser.add_argument("operation", nargs="?", choices=("status", "channel"))
    parser.add_argument("--interface", default="en1")
    parser.add_argument("--channel", type=int)
    parser.add_argument("--allow-disassociate", action="store_true")
    parser.add_argument("--state-dir", type=Path)
    args = parser.parse_args()
    if args.tree:
        print("wifi_radio.py\n  status\n  channel --channel INTEGER --allow-disassociate\n  --interface TEXT\n  --state-dir PATH")
        return 0
    if args.operation is None: parser.error("choose status/channel")
    try:
        result = radio_operation(args.operation, interface=args.interface, channel=args.channel,
                                 allow_disassociate=args.allow_disassociate, state_dir=args.state_dir)
    except (OSError, ValueError, RuntimeError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr); return 2
    print(json.dumps(result)); return 0


if __name__ == "__main__":
    raise SystemExit(main())

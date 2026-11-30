"""Bounded, receive-only Wi-Fi observation using stdlib and system libpcap.

Standalone Python 3.9 entry point; importing this file never opens an interface.
No channel changes, association changes, restoration, injection, or conversion.
Native activation/driver calls still require an external process watchdog.

ABI references: local macOS SDK pcap/pcap.h, sys/_types/_timeval.h,
arm/_types.h, sys/_types.h; upstream github.com/the-tcpdump-group/libpcap
pcap/pcap.h. Darwin's timeval uses long/int32 and pcap_pkthdr has an
additional comment[256]. Linux LP64 uses long/long and no comment field.
Radiotap layout: radiotap.org (Introduction, TSFT, Flags, Rate, Channel).
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import json
import math
import os
from pathlib import Path
import selectors
import signal
import struct
import subprocess
import sys
import time
import uuid

SNAPLEN = 65535
DLT_IEEE802_11 = 105
DLT_IEEE802_11_RADIO = 127
MAX_DURATION = 180
MAX_PACKETS = 100000
MAX_BYTES = 16 * 1024 * 1024
MAX_APS = 256
MAX_METADATA_BYTES = 1024 * 1024
MAX_WORKER_INPUT = 16384
SUPERVISOR_OVERHEAD = 15
TERMINATION_GRACE = 1
LLC_EAPOL = b"\xaa\xaa\x03\x00\x00\x00\x88\x8e"


class CaptureError(RuntimeError):
    """A controlled diagnostic code, without native output or packet contents."""


class FrameError(ValueError):
    """Malformed or unsupported frame encoding; never retained."""


def packet_header_type(platform):
    class Timeval(ctypes.Structure):
        _fields_ = [("tv_sec", ctypes.c_long),
                    ("tv_usec", ctypes.c_int32 if platform == "darwin" else ctypes.c_long)]

    fields = [("ts", Timeval), ("caplen", ctypes.c_uint32), ("len", ctypes.c_uint32)]
    if platform == "darwin":
        fields.append(("comment", ctypes.c_char * 256))

    class PacketHeader(ctypes.Structure):
        _fields_ = fields
    return PacketHeader


class _Libpcap:
    def __init__(self):
        if sys.platform not in ("darwin", "linux") or ctypes.sizeof(ctypes.c_long) != 8:
            raise CaptureError("unsupported_native_abi")
        self.handle = None
        self.activated = False
        self.header_type = packet_header_type(sys.platform)
        name = "/usr/lib/libpcap.A.dylib" if sys.platform == "darwin" else ctypes.util.find_library("pcap")
        if not name:
            raise CaptureError("libpcap_unavailable")
        try:
            self.lib = ctypes.CDLL(name)
            signatures = {
                "pcap_create": ([ctypes.c_char_p, ctypes.c_char_p], ctypes.c_void_p),
                "pcap_set_snaplen": ([ctypes.c_void_p, ctypes.c_int], ctypes.c_int),
                "pcap_set_rfmon": ([ctypes.c_void_p, ctypes.c_int], ctypes.c_int),
                "pcap_set_timeout": ([ctypes.c_void_p, ctypes.c_int], ctypes.c_int),
                "pcap_activate": ([ctypes.c_void_p], ctypes.c_int),
                "pcap_setnonblock": ([ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p], ctypes.c_int),
                "pcap_datalink": ([ctypes.c_void_p], ctypes.c_int),
                "pcap_next_ex": ([ctypes.c_void_p, ctypes.POINTER(ctypes.POINTER(self.header_type)),
                                  ctypes.POINTER(ctypes.POINTER(ctypes.c_ubyte))], ctypes.c_int),
                "pcap_close": ([ctypes.c_void_p], None),
            }
            for symbol, (arguments, result) in signatures.items():
                function = getattr(self.lib, symbol)
                function.argtypes, function.restype = arguments, result
        except (OSError, AttributeError):
            raise CaptureError("libpcap_load_failed") from None

    def open(self, interface, monitor):
        error = ctypes.create_string_buffer(256)  # PCAP_ERRBUF_SIZE in both headers.
        self.handle = self.lib.pcap_create(interface.encode("utf-8"), error)
        if not self.handle:
            raise CaptureError("pcap_create_failed")
        for name, value in (("pcap_set_snaplen", SNAPLEN),
                            ("pcap_set_rfmon", int(monitor)), ("pcap_set_timeout", 100)):
            code = getattr(self.lib, name)(self.handle, value)
            if code != 0:
                raise CaptureError(name + ":" + str(code))
        code = self.lib.pcap_activate(self.handle)
        if code < 0:
            raise CaptureError("pcap_activate:" + str(code))
        self.activated = True
        # Positive activation warnings are not silently treated as normal.
        if code > 0:
            raise CaptureError("pcap_activate_warning:" + str(code))
        code = self.lib.pcap_setnonblock(self.handle, 1, error)
        if code != 0:
            raise CaptureError("pcap_setnonblock:" + str(code))
        linktype = self.lib.pcap_datalink(self.handle)
        if linktype not in (DLT_IEEE802_11, DLT_IEEE802_11_RADIO):
            raise CaptureError("unsupported_linktype:" + str(linktype))
        return linktype

    def next_packet(self):
        header = ctypes.POINTER(self.header_type)()
        data = ctypes.POINTER(ctypes.c_ubyte)()
        code = self.lib.pcap_next_ex(self.handle, ctypes.byref(header), ctypes.byref(data))
        if code == 0:
            return None
        if code != 1:
            raise CaptureError("pcap_next_ex:" + str(code))
        if not header or not data:
            raise CaptureError("invalid_native_packet_pointer")
        item = header.contents
        if not 0 < item.caplen <= SNAPLEN or item.caplen != item.len:
            # Do not copy oversized/truncated buffers or partially captured secrets.
            return (0, 0, 0, b"")
        return (item.ts.tv_sec, item.ts.tv_usec, item.len,
                ctypes.string_at(data, item.caplen))

    def close(self):
        if self.handle:
            handle, self.handle = self.handle, None
            self.lib.pcap_close(handle)


def _radiotap(packet):
    if len(packet) < 8 or packet[0] != 0:
        raise FrameError("radiotap_header")
    length = struct.unpack_from("<H", packet, 2)[0]
    if not 8 <= length <= len(packet):
        raise FrameError("radiotap_length")
    offset, first = 4, None
    for _ in range(16):
        if offset + 4 > length:
            raise FrameError("radiotap_bitmap")
        present = struct.unpack_from("<I", packet, offset)[0]
        first = present if first is None else first
        offset += 4
        if not present & (1 << 31):
            break
    else:
        raise FrameError("radiotap_bitmap_limit")
    flags, frequency = 0, None
    # Only the first four fields are needed. Unknown later fields are skipped
    # with it_len; never invent offsets for vendor namespaces or newer fields.
    for bit, alignment, size in ((0, 8, 8), (1, 1, 1), (2, 1, 1), (3, 2, 4)):
        if first & (1 << bit):
            offset = (offset + alignment - 1) & ~(alignment - 1)
            if offset + size > length:
                raise FrameError("radiotap_field")
            if bit == 1:
                flags = packet[offset]
            elif bit == 3:
                frequency = struct.unpack_from("<H", packet, offset)[0]
            offset += size
    if flags & 0x40:
        raise FrameError("bad_fcs")
    frame = packet[length:]
    if flags & 0x10:
        if len(frame) < 4:
            raise FrameError("missing_fcs")
        frame = frame[:-4]
    return frame, frequency, bool(flags & 0x20)


def _ssid_in_elements(body):
    offset, ssid = 0, None
    while offset < len(body):
        if offset + 2 > len(body):
            raise FrameError("truncated_ie_header")
        tag, length = body[offset], body[offset + 1]
        offset += 2
        if offset + length > len(body):
            raise FrameError("truncated_ie_value")
        if tag == 0:
            if ssid is not None or length > 32:
                raise FrameError("ambiguous_ssid")
            ssid = body[offset:offset + length]
        offset += length
    return ssid


def _unicast(address):
    return len(address) == 6 and address != b"\0" * 6 and not address[0] & 1


def parse_frame(packet, linktype):
    """Return (kind, BSSID bytes, optional SSID bytes, reported MHz), or None.

    Strict subset: public beacons/probe responses, auth/association, and
    complete unprotected infrastructure EAPOL-Key. No WDS, fragmentation,
    A-MSDU, encrypted payloads, EAP credentials, or business data are retained.
    """
    if linktype == DLT_IEEE802_11_RADIO:
        frame, frequency, padded = _radiotap(packet)
    elif linktype == DLT_IEEE802_11:
        frame, frequency, padded = packet, None, False
    else:
        raise FrameError("unsupported_linktype")
    if len(frame) < 24:
        raise FrameError("short_80211_header")
    control, sequence = struct.unpack_from("<H", frame)[0], struct.unpack_from("<H", frame, 22)[0]
    if control & 3 or control & (0x4000 | 0x0400) or sequence & 15:
        return None
    kind, subtype = (control >> 2) & 3, (control >> 4) & 15
    addr1, addr2, addr3 = frame[4:10], frame[10:16], frame[16:22]
    if kind == 0:
        if control & (0x0300 | 0x8000) or not _unicast(addr3):
            return None
        body = frame[24:]
        if subtype in (8, 5):
            if addr2 != addr3 or len(body) < 12:
                raise FrameError("invalid_announcement")
            ssid = _ssid_in_elements(body[12:])
            return ("beacon" if subtype == 8 else "probe_response", addr3, ssid, frequency)
        if subtype in (0, 2):
            fixed = 4 if subtype == 0 else 10
            if addr1 != addr3 or not _unicast(addr2) or len(body) < fixed:
                raise FrameError("invalid_association_request")
            return ("association_request", addr3, _ssid_in_elements(body[fixed:]), frequency)
        if subtype in (1, 3):
            if addr2 != addr3 or not _unicast(addr1) or len(body) < 6:
                raise FrameError("invalid_association_response")
            _ssid_in_elements(body[6:])
            return ("association_response", addr3, None, frequency)
        if subtype == 11:
            if len(body) < 6 or not (addr1 == addr3 or addr2 == addr3):
                raise FrameError("invalid_authentication")
            return ("authentication", addr3, None, frequency)
        return None
    if kind != 2 or subtype not in (0, 8):
        return None
    direction = control & 0x0300
    if direction == 0x0100:
        bssid, client = addr1, addr2
    elif direction == 0x0200:
        bssid, client = addr2, addr1
    else:
        return None
    if not _unicast(bssid) or not _unicast(client) or client == bssid:
        return None
    header_length = 24
    if subtype == 8:
        if len(frame) < 26:
            raise FrameError("missing_qos")
        if frame[24] & 0x80:  # A-MSDU could embed unrelated payloads.
            return None
        header_length += 2 + (4 if control & 0x8000 else 0)
    elif control & 0x8000:
        return None
    if padded:
        header_length = (header_length + 3) & ~3
    payload = frame[header_length:]
    if len(payload) < 12 or payload[:8] != LLC_EAPOL:
        return None
    version, packet_type, length = struct.unpack_from("!BBH", payload, 8)
    if version not in (1, 2, 3) or packet_type != 3:
        return None
    # RSN/WPA EAPOL-Key fixed body is 95 bytes including Key Data Length.
    # Exact extent rejects appended/aggregated business data and truncation.
    if length < 95 or len(payload) != 12 + length:
        raise FrameError("eapol_extent")
    body = payload[12:]
    if body[0] not in (2, 254) or struct.unpack_from("!H", body, 93)[0] != length - 95:
        raise FrameError("eapol_key_body")
    return ("eapol_key", bssid, None, frequency)


class TargetFilter:
    def __init__(self, target_ssids):
        self.targets = {value.encode("utf-8") for value in target_ssids}
        self.aps = {}

    def select(self, packet, linktype):
        item = parse_frame(packet, linktype)
        if item is None:
            return None
        kind, bssid, ssid, frequency = item
        if kind in ("beacon", "probe_response"):
            if ssid not in self.targets:
                # A BSSID newly advertising a different public name loses scope.
                if ssid:
                    self.aps.pop(bssid, None)
                return None
            if bssid not in self.aps:
                if len(self.aps) >= MAX_APS:
                    raise CaptureError("ap_limit")
                self.aps[bssid] = {"ssid": ssid.decode("utf-8"), "bssid": bssid.hex(":"),
                                   "frequencies_mhz": set()}
        elif bssid not in self.aps:
            return None
        elif kind == "association_request" and ssid != self.aps[bssid]["ssid"].encode("utf-8"):
            return None
        if frequency is not None:
            self.aps[bssid]["frequencies_mhz"].add(frequency)
        return kind

    def metadata(self):
        return [{**item, "frequencies_mhz": sorted(item["frequencies_mhz"])}
                for _, item in sorted(self.aps.items())]


def _private_file(path):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(path), flags, 0o600)
    os.fchmod(fd, 0o600)
    return os.fdopen(fd, "wb")


def default_output_dir():
    return Path(os.environ.get("CHATARCH_HOME") or str(Path.home() / ".chatarch")).expanduser() / "state" / "chatnet" / "wifi"


def _validated_options(interface, target_ssids, duration, output_dir, monitor, max_packets, max_bytes):
    if not isinstance(interface, str) or not interface or "\0" in interface:
        raise ValueError("interface must be a nonempty name without NUL")
    if not isinstance(target_ssids, (list, tuple)) or not 1 <= len(target_ssids) <= 64:
        raise ValueError("target_ssids must contain 1..64 explicit names")
    if any(not isinstance(x, str) or not 1 <= len(x.encode("utf-8")) <= 32 or "\0" in x for x in target_ssids):
        raise ValueError("provide 1..64 explicit SSIDs, each 1..32 UTF-8 bytes")
    targets = list(dict.fromkeys(target_ssids))
    if not math.isfinite(float(duration)) or not 0 < float(duration) <= MAX_DURATION:
        raise ValueError("duration must be greater than 0 and at most 180 seconds")
    if isinstance(max_packets, bool) or not isinstance(max_packets, int) or not 1 <= max_packets <= MAX_PACKETS:
        raise ValueError("max_packets must be in 1..100000")
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or not 24 <= max_bytes <= MAX_BYTES:
        raise ValueError("max_bytes must be in 24..16777216")
    if not isinstance(monitor, bool):
        raise ValueError("monitor must be bool")
    return {"interface": interface, "target_ssids": targets, "duration": float(duration),
            "output_dir": str(Path(output_dir).expanduser()) if output_dir is not None else None,
            "monitor": monitor, "max_packets": max_packets, "max_bytes": max_bytes}


def observe(interface, target_ssids, duration=120, output_dir=None, monitor=False,
            max_packets=MAX_PACKETS, max_bytes=MAX_BYTES):
    """Low-level worker; public callers should use observe_supervised.

    Native activation/driver/close calls can block. This receive loop alone
    is not a process deadline, and never changes channel or restores Wi-Fi.
    """
    options = _validated_options(interface, target_ssids, duration, output_dir, monitor, max_packets, max_bytes)
    targets = options["target_ssids"]
    base = Path(output_dir).expanduser() if output_dir is not None else default_output_dir()
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = base / (time.strftime("observe-%Y%m%dT%H%M%SZ-", time.gmtime()) + uuid.uuid4().hex[:12])
    directory.mkdir(mode=0o700)
    os.chmod(directory, 0o700)
    started = time.monotonic()
    deadline = started + float(duration)
    filtering, capture, stream = TargetFilter(targets), None, None
    previous_handlers, received_signal = {}, []
    result = {"operation": "observe", "interface": interface, "monitor_requested": monitor,
              "target_ssids": targets, "duration_limit_seconds": float(duration),
              "capture_activated": False, "linktype": None,
              "packets_seen": 0, "packets_saved": 0, "malformed_packets": 0,
              "packets_discarded": 0, "file_bytes": 0, "saved_by_kind": {},
              "status": "completed", "stop_reason": "duration_limit", "exit_code": 0,
              "valid_material_established": False, "credential_verification_performed": False,
              "restoration_performed": False, "output_dir": str(directory), "pcap_file": None,
              "external_watchdog_required": True}

    def stop(signum, _frame):
        received_signal.append(signum)

    try:
        for signum in (signal.SIGTERM, signal.SIGINT):
            previous_handlers[signum] = signal.signal(signum, stop)
        capture = _Libpcap()
        linktype = capture.open(interface, monitor)
        result["capture_activated"], result["linktype"] = capture.activated, linktype
        stream = _private_file(directory / "target-frames.pcap")
        result["pcap_file"] = str(directory / "target-frames.pcap")
        stream.write(struct.pack("<IHHIIII", 0xa1b2c3d4, 2, 4, 0, 0, SNAPLEN, linktype))
        result["file_bytes"] = 24
        while time.monotonic() < deadline and not received_signal:
            if result["packets_seen"] >= max_packets:
                result["stop_reason"] = "packet_limit"
                break
            packet = capture.next_packet()
            if packet is None:
                time.sleep(min(0.02, max(0, deadline - time.monotonic())))
                continue
            result["packets_seen"] += 1
            seconds, microseconds, original_length, data = packet
            if not data or len(data) > SNAPLEN or len(data) != original_length or not 0 <= seconds <= 0xffffffff or not 0 <= microseconds < 1000000:
                result["malformed_packets"] += 1
                continue
            try:
                selected = filtering.select(data, linktype)
            except FrameError:
                result["malformed_packets"] += 1
                continue
            if selected is None:
                result["packets_discarded"] += 1
                continue
            size = 16 + len(data)
            if result["file_bytes"] + size > max_bytes:
                result["stop_reason"] = "file_limit"
                break
            stream.write(struct.pack("<IIII", seconds, microseconds, len(data), original_length))
            stream.write(data)
            result["file_bytes"] += size
            result["packets_saved"] += 1
            result["saved_by_kind"][selected] = result["saved_by_kind"].get(selected, 0) + 1
        if received_signal:
            result.update(status="interrupted", stop_reason="signal", exit_code=128 + received_signal[0])
    except (CaptureError, OSError, ValueError) as error:
        result.update(status="error", stop_reason=str(error) if isinstance(error, CaptureError) else "operation_failed", exit_code=2)
    finally:
        try:
            if stream is not None:
                stream.close()
        except OSError:
            result.update(status="error", stop_reason="file_close_failed", exit_code=2)
        try:
            if capture is not None:
                result["capture_activated"] = capture.activated
                capture.close()
        finally:
            for signum, previous in previous_handlers.items():
                signal.signal(signum, previous)
    result["elapsed_seconds"] = round(time.monotonic() - started, 6)
    result["matched_aps"] = filtering.metadata()
    result["metadata_file"] = str(directory / "metadata.json")
    with _private_file(directory / "metadata.json") as output:
        output.write((json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return result


class _SupervisorSignal(BaseException):
    def __init__(self, signum):
        self.signum = signum


def _terminate_worker(process):
    """TERM then KILL only the owned new process group; bounded reaping."""
    if process.poll() is not None:
        return True
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=TERMINATION_GRACE)
        return True
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=TERMINATION_GRACE)
            return True
        except subprocess.TimeoutExpired:
            return False


def _read_worker_output(process, timeout):
    """Read a capped JSON result without communicate()'s unbounded buffer."""
    data, eof = bytearray(), False
    deadline = time.monotonic() + timeout
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        while not (eof and process.poll() is not None):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise CaptureError("supervisor_timeout")
            for key, _ in selector.select(min(remaining, 0.1)):
                chunk = os.read(key.fileobj.fileno(), min(65536, MAX_METADATA_BYTES + 1 - len(data)))
                if not chunk:
                    selector.unregister(key.fileobj)
                    eof = True
                else:
                    data.extend(chunk)
                    if len(data) > MAX_METADATA_BYTES:
                        raise CaptureError("worker_output_limit")
            if eof and process.poll() is None:
                time.sleep(min(remaining, 0.02))
    return bytes(data)


def _worker_metadata(raw, options, directory):
    """Reject arbitrary/raw worker output; accept only the observation schema."""
    value = json.loads(raw.decode("utf-8"))
    permitted = {"operation", "interface", "monitor_requested", "target_ssids", "duration_limit_seconds",
                 "capture_activated", "linktype", "packets_seen", "packets_saved", "malformed_packets",
                 "packets_discarded", "file_bytes", "saved_by_kind", "status", "stop_reason", "exit_code",
                 "valid_material_established", "credential_verification_performed", "restoration_performed",
                 "output_dir", "pcap_file", "external_watchdog_required", "elapsed_seconds", "matched_aps",
                 "metadata_file"}
    if not isinstance(value, dict) or set(value) - permitted:
        raise ValueError("worker schema")
    if value.get("operation") != "observe" or value.get("interface") != options["interface"] or value.get("target_ssids") != options["target_ssids"]:
        raise ValueError("worker identity")
    if type(value.get("exit_code")) is not int or value["exit_code"] not in (0, 2, 130, 143):
        raise ValueError("worker exit")
    if value.get("status") not in ("completed", "error", "interrupted") or not isinstance(value.get("stop_reason"), str) or len(value["stop_reason"]) > 80:
        raise ValueError("worker status")
    reasons = {"duration_limit", "packet_limit", "file_limit", "signal", "ap_limit",
               "unsupported_native_abi", "libpcap_unavailable", "libpcap_load_failed",
               "pcap_create_failed", "invalid_native_packet_pointer", "operation_failed", "file_close_failed"}
    reason = value["stop_reason"]
    prefix, separator, number = reason.partition(":")
    native_prefixes = {"pcap_set_snaplen", "pcap_set_rfmon", "pcap_set_timeout", "pcap_activate",
                       "pcap_activate_warning", "pcap_setnonblock", "pcap_next_ex", "unsupported_linktype"}
    if reason not in reasons and not (separator and prefix in native_prefixes and number.lstrip("-").isdigit()):
        raise ValueError("worker diagnostic")
    if value.get("linktype") not in (None, 105, 127) or type(value.get("capture_activated")) is not bool:
        raise ValueError("worker capture state")
    if value.get("monitor_requested") is not options["monitor"] or value.get("duration_limit_seconds") != options["duration"]:
        raise ValueError("worker parameters")
    if type(value.get("elapsed_seconds")) not in (int, float) or not math.isfinite(value["elapsed_seconds"]) or value["elapsed_seconds"] < 0:
        raise ValueError("worker elapsed")
    for name in ("packets_seen", "packets_saved", "malformed_packets", "packets_discarded", "file_bytes"):
        if type(value.get(name)) is not int or not 0 <= value[name] <= max(MAX_PACKETS, MAX_BYTES):
            raise ValueError("worker counts")
    kinds = {"beacon", "probe_response", "association_request", "association_response", "authentication", "eapol_key"}
    counts = value.get("saved_by_kind")
    if not isinstance(counts, dict) or set(counts) - kinds or any(type(n) is not int or not 0 <= n <= MAX_PACKETS for n in counts.values()):
        raise ValueError("worker frame counts")
    aps = value.get("matched_aps")
    if not isinstance(aps, list) or len(aps) > MAX_APS:
        raise ValueError("worker APs")
    for ap in aps:
        if not isinstance(ap, dict) or set(ap) != {"ssid", "bssid", "frequencies_mhz"} or ap["ssid"] not in options["target_ssids"]:
            raise ValueError("worker AP scope")
        if not isinstance(ap["bssid"], str) or len(ap["bssid"].split(":")) != 6:
            raise ValueError("worker BSSID")
        if any(len(part) != 2 or any(char not in "0123456789abcdef" for char in part) for part in ap["bssid"].split(":")):
            raise ValueError("worker BSSID")
        if not isinstance(ap["frequencies_mhz"], list) or len(ap["frequencies_mhz"]) > 65536 or any(type(n) is not int or not 0 <= n <= 65535 for n in ap["frequencies_mhz"]):
            raise ValueError("worker frequency")
    for name in ("output_dir", "pcap_file", "metadata_file"):
        path = value.get(name)
        if path is not None and (not isinstance(path, str) or directory.resolve() not in Path(path).resolve().parents):
            raise ValueError("worker output path")
    # Neither worker success nor its frames are proof of valid password material.
    value.update(valid_material_established=False, credential_verification_performed=False,
                 restoration_performed=False, external_watchdog_required=False)
    return value


def observe_supervised(interface, target_ssids, duration=120, output_dir=None, monitor=False,
                       max_packets=MAX_PACKETS, max_bytes=MAX_BYTES):
    """Public entry point: worker deadline duration+15s, then bounded TERM/KILL.

    Supervision terminates the owned process group even during native calls.
    It does not establish Wi-Fi restoration; a kernel task that cannot be
    reaped is reported as cleanup_complete=False, never as successful cleanup.
    """
    options = _validated_options(interface, target_ssids, duration, output_dir, monitor, max_packets, max_bytes)
    base = Path(options["output_dir"]) if options["output_dir"] is not None else default_output_dir()
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = base / ("supervised-" + uuid.uuid4().hex)
    directory.mkdir(mode=0o700)
    os.chmod(directory, 0o700)
    options["output_dir"] = str(directory)
    payload = json.dumps(options, ensure_ascii=False).encode("utf-8")
    if len(payload) > MAX_WORKER_INPUT:
        raise ValueError("worker parameters exceed size limit")
    started, process, handlers = time.monotonic(), None, {}
    result = {"operation": "observe", "interface": interface, "target_ssids": options["target_ssids"],
              "status": "error", "stop_reason": "supervisor_failed", "exit_code": 2,
              "capture_activated": None, "valid_material_established": False,
              "credential_verification_performed": False, "restoration_performed": False,
              "output_dir": str(directory)}

    def interrupted(signum, _frame):
        raise _SupervisorSignal(signum)

    try:
        for number in (signal.SIGTERM, signal.SIGINT):
            handlers[number] = signal.signal(number, interrupted)
        process = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--_worker"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            start_new_session=True, shell=False,
        )
        process.stdin.write(payload)
        process.stdin.close()
        remaining = options["duration"] + SUPERVISOR_OVERHEAD - (time.monotonic() - started)
        raw = _read_worker_output(process, max(0, remaining))
        result = _worker_metadata(raw, options, directory)
        if process.returncode != result["exit_code"]:
            raise ValueError("worker process/result mismatch")
    except (_SupervisorSignal, KeyboardInterrupt) as error:
        signum = error.signum if isinstance(error, _SupervisorSignal) else signal.SIGINT
        result.update(status="interrupted", stop_reason="supervisor_signal", exit_code=128 + signum)
    except CaptureError as error:
        code = str(error)
        result.update(status="timeout" if code == "supervisor_timeout" else "error", stop_reason=code,
                      exit_code=3 if code == "supervisor_timeout" else 2)
    except Exception:
        result.update(status="error", stop_reason="worker_or_supervisor_error", exit_code=2)
    finally:
        # Repeated interactive signals cannot interrupt the owned-child cleanup.
        for number in handlers:
            signal.signal(number, signal.SIG_IGN)
        try:
            complete = True
            if process is not None:
                try:
                    complete = _terminate_worker(process)
                except OSError:
                    complete = False
                for stream in (process.stdin, process.stdout):
                    if stream is not None and not stream.closed:
                        try:
                            stream.close()
                        except OSError:
                            complete = False
            result["cleanup_complete"] = complete
            if not complete:
                result.update(status="error", stop_reason="worker_not_reaped", exit_code=2)
        finally:
            for number, previous in handlers.items():
                signal.signal(number, previous)
        result.update(supervised=True, supervisor_timeout_seconds=options["duration"] + SUPERVISOR_OVERHEAD,
                      termination_grace_seconds=TERMINATION_GRACE,
                      supervisor_elapsed_seconds=round(time.monotonic() - started, 6),
                      valid_material_established=False, credential_verification_performed=False,
                      restoration_performed=False)
        result["worker_metadata_files"] = [str(p) for p in directory.glob("observe-*/metadata.json") if p.is_file()]
        result["supervisor_metadata_file"] = str(directory / "supervisor.json")
        with _private_file(directory / "supervisor.json") as output:
            output.write((json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return result


def _worker_main():
    try:
        raw = sys.stdin.buffer.read(MAX_WORKER_INPUT + 1)
        if len(raw) > MAX_WORKER_INPUT:
            raise ValueError("worker input limit")
        result = observe(**json.loads(raw.decode("utf-8")))
        encoded = json.dumps(result, ensure_ascii=False).encode("utf-8")
        if len(encoded) > MAX_METADATA_BYTES:
            raise ValueError("worker metadata limit")
        sys.stdout.buffer.write(encoded)
        sys.stdout.buffer.flush()
        return result["exit_code"]
    except (OSError, ValueError, TypeError):
        return 2


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", action="store_true", help="show actual command surface without opening libpcap")
    commands = parser.add_subparsers(dest="command")
    command = commands.add_parser("observe", help="bounded passive receive window; no channel change or restoration")
    command.add_argument("--interface", default="en1")
    command.add_argument("--duration", type=float, default=120, help="seconds, greater than 0 and at most 180")
    command.add_argument("--output-dir", help="private run subdirectory under this directory; default $CHATARCH_HOME/state/chatnet/wifi")
    command.add_argument("--target-ssid", action="append", required=True, dest="target_ssids", help="explicit SSID; repeat for multiple targets")
    command.add_argument("--monitor", action="store_true", help="request rfmon at activation; may affect association")
    command.add_argument("--max-packets", type=int, default=MAX_PACKETS)
    command.add_argument("--max-bytes", type=int, default=MAX_BYTES)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.tree:
        print(parser.prog)
        for action in parser._actions:
            if action.option_strings:
                print("  " + ", ".join(action.option_strings))
            if isinstance(action, argparse._SubParsersAction):
                for name, child in action.choices.items():
                    print("  " + name)
                    for option in child._actions:
                        if option.option_strings:
                            print("    " + ", ".join(option.option_strings))
        return 0
    if not args.command:
        parser.print_help()
        return 2
    options = vars(args).copy()
    options.pop("tree")
    options.pop("command")
    try:
        result = observe_supervised(**options)
    except (ValueError, OSError):
        print(json.dumps({"status": "error", "stop_reason": "invalid_arguments_or_output", "exit_code": 2}), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result["exit_code"]


if __name__ == "__main__":
    raise SystemExit(_worker_main() if sys.argv[1:] == ["--_worker"] else main())

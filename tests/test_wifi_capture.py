"""Synthetic frames and stub libpcap only; no network/interface is opened."""
import contextlib
import ctypes
import importlib.util
import io
import json
import os
from pathlib import Path
import signal
import stat
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "standalone_wifi_capture", Path(__file__).resolve().parents[1] / "src/chatnet/wifi_capture.py")
capture = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(capture)

SSID = "SYNTHETIC-ONLY-A"
OTHER_SSID = "SYNTHETIC-ONLY-B"
AP = bytes.fromhex("020000000010")
OTHER_AP = bytes.fromhex("020000000020")
CLIENT = bytes.fromhex("020000000030")


def header(control, addr1, addr2, addr3, sequence=0):
    return struct.pack("<HH", control, 0) + addr1 + addr2 + addr3 + struct.pack("<H", sequence)


def announcement(ssid=SSID, ap=AP, subtype=8):
    value = ssid.encode()
    return header(subtype << 4, b"\xff" * 6, ap, ap) + b"\0" * 12 + bytes((0, len(value))) + value


def radiotap(frame, flags=0, extended=False, tsft=False):
    present = (1 << 1) | (1 << 2) | (1 << 3) | ((1 << 0) if tsft else 0)
    if extended:
        present |= 1 << 31
    data = bytearray(struct.pack("<BBHI", 0, 0, 0, present))
    if extended:
        data.extend(struct.pack("<I", 0))
    if tsft:
        data.extend(b"\0" * ((-len(data)) % 8))
        data.extend(struct.pack("<Q", 1234))
    data.extend(bytes((flags, 12)))
    data.extend(b"\0" * ((-len(data)) % 2))
    data.extend(struct.pack("<HH", 2412, 0x0080))
    struct.pack_into("<H", data, 2, len(data))
    return bytes(data) + frame


def eapol(ap=AP, qos=False, amsdu=False, ordered=False, padded=False, from_ap=False):
    control = 0x0008 | (0x0200 if from_ap else 0x0100)
    if qos:
        control |= 0x0080
    if ordered:
        control |= 0x8000
    frame = header(control, CLIENT if from_ap else ap, ap if from_ap else CLIENT, ap)
    if qos:
        frame += bytes((0x80 if amsdu else 0, 0))
        if ordered:
            frame += b"\0" * 4
    if padded:
        frame += b"\0" * ((-len(frame)) % 4)
    key = b"\x02" + b"\0" * 94
    return frame + capture.LLC_EAPOL + struct.pack("!BBH", 2, 3, len(key)) + key


class FrameBoundaryTests(unittest.TestCase):
    def test_darwin_and_linux_native_headers_match_verified_lp64_layout(self):
        darwin = capture.packet_header_type("darwin")
        linux = capture.packet_header_type("linux")
        self.assertEqual(ctypes.sizeof(darwin), 280)
        self.assertEqual(ctypes.sizeof(linux), 24)
        for native in (darwin, linux):
            self.assertEqual(native.caplen.offset, 16)
            self.assertEqual(native.len.offset, 20)

    def test_radiotap_alignment_extended_bitmap_and_frequency(self):
        for extended in (False, True):
            for tsft in (False, True):
                frame = radiotap(announcement(), extended=extended, tsft=tsft)
                self.assertEqual(capture.parse_frame(frame, 127), ("beacon", AP, SSID.encode(), 2412))

    def test_all_truncated_prefixes_of_announcement_are_rejected(self):
        frame = radiotap(announcement(), extended=True, tsft=True)
        for end in range(len(frame)):
            with self.subTest(end=end):
                filtering = capture.TargetFilter([SSID])
                try:
                    selected = filtering.select(frame[:end], 127)
                except capture.FrameError:
                    selected = None
                self.assertIsNone(selected)
                self.assertEqual(filtering.metadata(), [])

    def test_invalid_radiotap_lengths_bitmaps_version_and_fields(self):
        invalid = [b"", b"\0" * 7, struct.pack("<BBHI", 1, 0, 8, 0),
                   struct.pack("<BBHI", 0, 0, 7, 0), struct.pack("<BBHI", 0, 0, 50, 0),
                   struct.pack("<BBHI", 0, 0, 8, 1 << 31),
                   struct.pack("<BBHI", 0, 0, 8, 1)]
        for frame in invalid:
            with self.subTest(frame=frame):
                with self.assertRaises(capture.FrameError):
                    capture.parse_frame(frame, 127)

    def test_unknown_linktype_rejected(self):
        with self.assertRaises(capture.FrameError):
            capture.parse_frame(announcement(), 1)

    def test_fcs_flag_strips_fcs_and_bad_fcs_is_rejected(self):
        packet = radiotap(announcement() + b"\0" * 4, flags=0x10)
        self.assertEqual(capture.parse_frame(packet, 127)[2], SSID.encode())
        with self.assertRaises(capture.FrameError):
            capture.parse_frame(radiotap(announcement(), flags=0x40), 127)

    def test_ambiguous_or_truncated_ssid_ie_never_establishes_scope(self):
        frames = [announcement() + b"\0\1X", announcement() + b"\xdd",
                  announcement()[:-1], announcement("X" * 33)]
        for frame in frames:
            with self.subTest(frame=frame):
                with self.assertRaises(capture.FrameError):
                    capture.parse_frame(frame, 105)

    def test_only_matching_announcements_establish_bssid_scope(self):
        filtering = capture.TargetFilter([SSID])
        self.assertIsNone(filtering.select(eapol(), 105))
        self.assertIsNone(filtering.select(announcement(OTHER_SSID, OTHER_AP), 105))
        self.assertEqual(filtering.select(announcement(), 105), "beacon")
        self.assertEqual(filtering.select(announcement(subtype=5), 105), "probe_response")
        self.assertEqual(filtering.select(eapol(), 105), "eapol_key")
        self.assertIsNone(filtering.select(eapol(OTHER_AP), 105))
        self.assertEqual(filtering.metadata()[0]["bssid"], AP.hex(":"))

    def test_changed_public_ssid_revokes_scope(self):
        filtering = capture.TargetFilter([SSID])
        filtering.select(announcement(), 105)
        self.assertIsNone(filtering.select(announcement(OTHER_SSID), 105))
        self.assertIsNone(filtering.select(eapol(), 105))
        self.assertEqual(filtering.metadata(), [])

    def test_hidden_ssid_never_creates_scope(self):
        filtering = capture.TargetFilter([SSID])
        self.assertIsNone(filtering.select(announcement(""), 105))
        self.assertEqual(filtering.metadata(), [])

    def test_qos_ordered_and_radio_data_padding(self):
        for ordered in (False, True):
            for from_ap in (False, True):
                filtering = capture.TargetFilter([SSID])
                filtering.select(radiotap(announcement()), 127)
                packet = radiotap(eapol(qos=True, ordered=ordered, padded=True, from_ap=from_ap), flags=0x20)
                self.assertEqual(filtering.select(packet, 127), "eapol_key")

    def test_aggregation_protection_wds_and_fragments_are_not_saved(self):
        frames = [eapol(qos=True, amsdu=True)]
        for flag in (0x4000, 0x0400, 0x0300):
            frame = bytearray(eapol())
            struct.pack_into("<H", frame, 0, struct.unpack_from("<H", frame)[0] | flag)
            frames.append(bytes(frame))
        fragmented = bytearray(eapol())
        struct.pack_into("<H", fragmented, 22, 1)
        frames.append(bytes(fragmented))
        for frame in frames:
            filtering = capture.TargetFilter([SSID])
            filtering.select(announcement(), 105)
            self.assertIsNone(filtering.select(frame, 105))

    def test_business_data_and_eap_credentials_are_not_retained(self):
        business = header(0x0108, AP, CLIENT, AP) + b"\xaa\xaa\x03\0\0\0\x08\0PRIVATE-BUSINESS"
        eap = bytearray(eapol())
        eap[24 + 8 + 1] = 0
        filtering = capture.TargetFilter([SSID])
        filtering.select(announcement(), 105)
        self.assertIsNone(filtering.select(business, 105))
        self.assertIsNone(filtering.select(bytes(eap), 105))

    def test_eapol_declared_extents_and_key_data_must_match(self):
        frames = [eapol()[:-1], eapol() + b"PRIVATE-BUSINESS"]
        bad_length = bytearray(eapol())
        struct.pack_into("!H", bad_length, 24 + 8 + 2, 94)
        frames.append(bytes(bad_length))
        bad_keydata = bytearray(eapol())
        struct.pack_into("!H", bad_keydata, 24 + 12 + 93, 1)
        frames.append(bytes(bad_keydata))
        for frame in frames:
            with self.subTest(size=len(frame)):
                with self.assertRaises(capture.FrameError):
                    capture.parse_frame(frame, 105)

    def test_association_request_ssid_must_match_established_ap(self):
        filtering = capture.TargetFilter([SSID])
        filtering.select(announcement(), 105)
        for value, expected in ((SSID, "association_request"), (OTHER_SSID, None)):
            request = header(0x0000, AP, CLIENT, AP) + b"\0" * 4 + bytes((0, len(value))) + value.encode()
            self.assertEqual(filtering.select(request, 105), expected)
        self.assertEqual(filtering.select(header(0x00b0, AP, CLIENT, AP) + b"\0" * 6, 105), "authentication")


class NativeBindingStubTests(unittest.TestCase):
    def make_backend(self, activate_code=0):
        class Function:
            def __init__(self, result=0):
                self.result, self.calls = result, []
            def __call__(self, *arguments):
                self.calls.append(arguments)
                return self.result(*arguments) if callable(self.result) else self.result

        class Library:
            pass

        library = Library()
        for name in ("pcap_create", "pcap_set_snaplen", "pcap_set_rfmon", "pcap_set_timeout",
                     "pcap_activate", "pcap_setnonblock", "pcap_datalink", "pcap_next_ex", "pcap_close"):
            setattr(library, name, Function())
        library.pcap_create.result = 17
        library.pcap_activate.result = activate_code
        library.pcap_datalink.result = 127
        with patch.object(capture.sys, "platform", "darwin"), patch.object(capture.ctypes, "CDLL", return_value=library):
            backend = capture._Libpcap()
        return backend, library

    def test_ctypes_setup_uses_exact_typed_pointers_and_receive_only_symbols(self):
        backend, library = self.make_backend()
        self.assertEqual(backend.open("synthetic0", True), 127)
        self.assertEqual(library.pcap_create.argtypes, [ctypes.c_char_p, ctypes.c_char_p])
        self.assertIs(library.pcap_create.restype, ctypes.c_void_p)
        self.assertEqual(library.pcap_next_ex.argtypes[1], ctypes.POINTER(ctypes.POINTER(backend.header_type)))
        self.assertEqual(library.pcap_set_snaplen.calls[0][1], 65535)
        self.assertEqual(library.pcap_set_rfmon.calls[0][1], 1)
        self.assertEqual(library.pcap_set_timeout.calls[0][1], 100)
        self.assertEqual(library.pcap_setnonblock.calls[0][1], 1)
        backend.close()
        backend.close()
        self.assertEqual(library.pcap_close.calls, [(17,)])
        self.assertFalse(hasattr(library, "pcap_inject"))

    def test_negative_activation_and_positive_warning_are_explicit(self):
        for code in (-8, 1):
            with self.subTest(code=code):
                backend, library = self.make_backend(activate_code=code)
                try:
                    with self.assertRaises(capture.CaptureError):
                        backend.open("synthetic0", True)
                finally:
                    backend.close()
                self.assertEqual(backend.activated, code > 0)
                self.assertEqual(library.pcap_close.calls, [(17,)])

    def test_native_packet_pointers_are_copied_only_with_valid_lengths(self):
        backend, library = self.make_backend()
        backend.open("synthetic0", False)
        frame = announcement()
        header_value = backend.header_type()
        header_value.ts.tv_sec, header_value.ts.tv_usec = 123, 456
        header_value.caplen = header_value.len = len(frame)
        buffer = (ctypes.c_ubyte * len(frame)).from_buffer_copy(frame)

        def produce(_handle, header_out, data_out):
            ctypes.cast(header_out, ctypes.POINTER(ctypes.POINTER(backend.header_type)))[0] = ctypes.pointer(header_value)
            ctypes.cast(data_out, ctypes.POINTER(ctypes.POINTER(ctypes.c_ubyte)))[0] = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte))
            return 1

        library.pcap_next_ex.result = produce
        self.assertEqual(backend.next_packet(), (123, 456, len(frame), frame))
        header_value.caplen = 65536
        with patch.object(capture.ctypes, "string_at") as copy:
            self.assertEqual(backend.next_packet(), (0, 0, 0, b""))
            copy.assert_not_called()
        backend.close()


class ObserveStubTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=os.environ.get("CHATNET_TEST_TMP"))
        self.addCleanup(self.temporary.cleanup)
        self.output = Path(self.temporary.name)
        self.clock = 0

    def tick(self):
        self.clock += 0.01
        return self.clock

    def run_window(self, packets=(), *, linktype=105, signal_number=None, **options):
        events = iter(packets)
        class Backend:
            activated = False
            closed = False
            def open(self, interface, monitor):
                self.activated = True
                if linktype not in (105, 127):
                    raise capture.CaptureError("unsupported_linktype:" + str(linktype))
                return linktype
            def next_packet(self):
                if signal_number is not None:
                    signal.getsignal(signal_number)(signal_number, None)
                    return None
                frame = next(events, None)
                if isinstance(frame, Exception):
                    raise frame
                return None if frame is None else (123, 456, len(frame), frame)
            def close(self):
                self.closed = True

        backend = Backend()
        with patch.object(capture, "_Libpcap", return_value=backend), \
             patch.object(capture.time, "monotonic", side_effect=self.tick), \
             patch.object(capture.time, "sleep"):
            result = capture.observe("synthetic0", [SSID], duration=0.5, output_dir=self.output, **options)
        self.assertTrue(backend.closed)
        self.assertFalse(result["valid_material_established"])
        self.assertFalse(result["restoration_performed"])
        self.assertEqual(json.loads(Path(result["metadata_file"]).read_text()), result)
        return result

    def test_retained_pcap_contains_only_target_announcements_and_keys(self):
        target_key, other_key = eapol(), eapol(OTHER_AP)
        packets = [other_key, announcement(OTHER_SSID, OTHER_AP), announcement(), target_key,
                   other_key, header(0x0108, AP, CLIENT, AP) + b"PRIVATE-BUSINESS"]
        result = self.run_window(packets)
        raw = Path(result["pcap_file"]).read_bytes()
        self.assertEqual(result["packets_seen"], 6)
        self.assertEqual(result["packets_saved"], 2)
        self.assertEqual(struct.unpack_from("<IHHIIII", raw)[-1], 105)
        frames, offset = [], 24
        while offset < len(raw):
            sec, usec, length, original = struct.unpack_from("<IIII", raw, offset)
            offset += 16
            frames.append(raw[offset:offset + length])
            offset += length
        self.assertEqual(frames, [announcement(), target_key])
        self.assertNotIn(b"PRIVATE-BUSINESS", raw)
        self.assertNotIn(b"PRIVATE-BUSINESS", Path(result["metadata_file"]).read_bytes())
        self.assertEqual(stat.S_IMODE(Path(result["output_dir"]).stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(Path(result["pcap_file"]).stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(Path(result["metadata_file"]).stat().st_mode), 0o600)

    def test_packet_and_file_caps(self):
        packet_limited = self.run_window([announcement()] * 3, max_packets=1)
        self.assertEqual(packet_limited["stop_reason"], "packet_limit")
        self.assertEqual(packet_limited["packets_seen"], 1)
        file_limited = self.run_window([announcement()], max_bytes=24)
        self.assertEqual(file_limited["stop_reason"], "file_limit")
        self.assertEqual(Path(file_limited["pcap_file"]).stat().st_size, 24)

    def test_no_packets_deadline_still_closes(self):
        result = self.run_window()
        self.assertEqual(result["stop_reason"], "duration_limit")
        self.assertLess(result["elapsed_seconds"], 1)
        self.assertEqual(result["packets_seen"], 0)

    def test_sigterm_and_sigint_close_and_restore_handlers(self):
        for number in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(number=number):
                previous = signal.getsignal(number)
                result = self.run_window(signal_number=number)
                self.assertEqual(result["status"], "interrupted")
                self.assertEqual(result["exit_code"], 128 + number)
                self.assertIs(signal.getsignal(number), previous)

    def test_native_failure_and_unknown_linktype_close_without_payload(self):
        failed = self.run_window([capture.CaptureError("synthetic_read_failure")])
        self.assertEqual(failed["exit_code"], 2)
        unknown = self.run_window(linktype=1)
        self.assertEqual(unknown["stop_reason"], "unsupported_linktype:1")
        self.assertIsNone(unknown["pcap_file"])
        self.assertEqual(list(Path(unknown["output_dir"]).glob("*.pcap")), [])

    def test_argument_limits_fail_before_loading_libpcap(self):
        for values in ({"duration": 181}, {"duration": float("nan")}, {"duration": 0},
                       {"max_packets": 100001}, {"max_bytes": 23}, {"monitor": "yes"},
                       {"target_ssids": "not-a-list"}, {"target_ssids": [""]},
                       {"target_ssids": ["X" * 33]}):
            arguments = {"interface": "synthetic0", "target_ssids": [SSID], "output_dir": self.output}
            arguments.update(values)
            with self.subTest(values=values), patch.object(capture, "_Libpcap") as backend:
                with self.assertRaises(ValueError):
                    capture.observe(**arguments)
                backend.assert_not_called()

    def test_help_and_tree_do_not_open_libpcap(self):
        with patch.object(capture, "_Libpcap") as backend, contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(capture.main(["--tree"]), 0)
            self.assertIn("--target-ssid", out.getvalue())
            with self.assertRaises(SystemExit) as help_result:
                capture.main(["observe", "--help"])
            self.assertEqual(help_result.exception.code, 0)
        backend.assert_not_called()


class SupervisorStubTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=os.environ.get("CHATNET_TEST_TMP"))
        self.addCleanup(self.temporary.cleanup)
        self.output = Path(self.temporary.name)

    def fake_process(self, running=False):
        class Input:
            closed = False
            def __init__(self):
                self.data = b""
            def write(self, data):
                self.data += data
            def close(self):
                self.closed = True

        class Process:
            pid = 424242
            returncode = None if running else 0
            def __init__(self):
                self.stdin, self.stdout = Input(), io.BytesIO()
            def poll(self):
                return self.returncode
            def wait(self, timeout):
                self.returncode = -15
                return self.returncode
        return Process()

    def metadata(self, process):
        options = json.loads(process.stdin.data)
        directory = str(Path(options["output_dir"]) / "observe-synthetic")
        return {"operation": "observe", "interface": options["interface"],
                "target_ssids": options["target_ssids"], "monitor_requested": options["monitor"],
                "duration_limit_seconds": options["duration"], "capture_activated": True, "linktype": 127,
                "packets_seen": 0, "packets_saved": 0, "malformed_packets": 0, "packets_discarded": 0,
                "file_bytes": 24, "saved_by_kind": {}, "matched_aps": [], "elapsed_seconds": 0.1,
                "status": "completed", "stop_reason": "duration_limit", "exit_code": 0,
                "valid_material_established": False, "restoration_performed": False,
                "credential_verification_performed": False, "external_watchdog_required": True,
                "output_dir": directory, "pcap_file": directory + "/target-frames.pcap",
                "metadata_file": directory + "/metadata.json"}

    def run_supervised(self, process, reader=None):
        if reader is None:
            reader = lambda *_args: json.dumps(self.metadata(process)).encode()
        with patch.object(capture.subprocess, "Popen", return_value=process) as spawn, \
             patch.object(capture, "_read_worker_output", side_effect=reader), \
             patch.object(capture.os, "killpg") as kill:
            result = capture.observe_supervised("synthetic0", [SSID], duration=1, output_dir=self.output, monitor=True)
        self.assertEqual(json.loads(Path(result["supervisor_metadata_file"]).read_text()), result)
        self.assertFalse(result["valid_material_established"])
        self.assertFalse(result["restoration_performed"])
        self.assertTrue(process.stdin.closed)
        self.assertTrue(process.stdout.closed)
        return result, spawn, kill

    def test_empty_chatarch_home_falls_back_to_private_home(self):
        with patch.dict(os.environ, {"CHATARCH_HOME": ""}):
            self.assertEqual(capture.default_output_dir(), Path.home() / ".chatarch/state/chatnet/wifi")

    def test_public_supervisor_stdin_json_and_new_group_without_shell(self):
        process = self.fake_process()
        result, spawn, kill = self.run_supervised(process)
        command = spawn.call_args.args[0]
        self.assertEqual(command[-1], "--_worker")
        self.assertNotIn(SSID, repr(command))
        self.assertTrue(spawn.call_args.kwargs["start_new_session"])
        self.assertFalse(spawn.call_args.kwargs["shell"])
        self.assertEqual(spawn.call_args.kwargs["stderr"], subprocess.DEVNULL)
        self.assertEqual(json.loads(process.stdin.data)["target_ssids"], [SSID])
        self.assertEqual(result["exit_code"], 0)
        self.assertTrue(result["supervised"])
        self.assertFalse(result["external_watchdog_required"])
        self.assertEqual(result["supervisor_timeout_seconds"], 16)
        kill.assert_not_called()
        self.assertEqual(stat.S_IMODE(Path(result["supervisor_metadata_file"]).stat().st_mode), 0o600)

    def test_timeout_and_unexpected_exception_clean_up_owned_worker(self):
        for error, expected in ((capture.CaptureError("supervisor_timeout"), 3), (RuntimeError("SYNTHETIC-PRIVATE-RAW"), 2)):
            with self.subTest(error=type(error).__name__):
                process = self.fake_process(running=True)
                result, spawn, kill = self.run_supervised(process, reader=error)
                self.assertEqual(result["exit_code"], expected)
                self.assertTrue(result["cleanup_complete"])
                self.assertNotIn("SYNTHETIC-PRIVATE-RAW", json.dumps(result))
                kill.assert_called_once_with(process.pid, signal.SIGTERM)

    def test_ctrl_c_and_term_clean_up_and_restore_parent_handlers(self):
        for error, code in ((KeyboardInterrupt(), 130), (capture._SupervisorSignal(signal.SIGTERM), 143)):
            with self.subTest(code=code):
                previous = signal.getsignal(signal.SIGINT)
                process = self.fake_process(running=True)
                result, spawn, kill = self.run_supervised(process, reader=error)
                self.assertEqual(result["exit_code"], code)
                self.assertIs(signal.getsignal(signal.SIGINT), previous)
                kill.assert_called_once_with(process.pid, signal.SIGTERM)

    def test_termination_escalates_only_exact_owned_process_group(self):
        process = self.fake_process(running=True)
        with patch.object(capture.os, "killpg") as kill, \
             patch.object(process, "wait", side_effect=[subprocess.TimeoutExpired("synthetic", 1), -9]):
            self.assertTrue(capture._terminate_worker(process))
        self.assertEqual([call.args for call in kill.call_args_list],
                         [(process.pid, signal.SIGTERM), (process.pid, signal.SIGKILL)])

    def test_unreapable_worker_is_failure_not_cleanup_success(self):
        process = self.fake_process(running=True)
        with patch.object(process, "wait", side_effect=subprocess.TimeoutExpired("synthetic", 1)):
            result, spawn, kill = self.run_supervised(process, reader=capture.CaptureError("supervisor_timeout"))
        self.assertFalse(result["cleanup_complete"])
        self.assertEqual(result["stop_reason"], "worker_not_reaped")
        self.assertEqual(result["exit_code"], 2)

    def test_raw_or_extra_worker_output_is_not_echoed(self):
        process = self.fake_process()
        result, *_ = self.run_supervised(process, reader=lambda *_: b"SYNTHETIC-PRIVATE-RAW")
        self.assertEqual(result["exit_code"], 2)
        self.assertNotIn("SYNTHETIC-PRIVATE-RAW", json.dumps(result))
        for field in ("extra_packet", "elapsed_seconds", "stop_reason"):
            process = self.fake_process()
            def invalid(*_args):
                value = self.metadata(process)
                value[field] = "SYNTHETIC-PRIVATE-RAW"
                return json.dumps(value).encode()
            result, *_ = self.run_supervised(process, reader=invalid)
            self.assertEqual(result["exit_code"], 2)
            self.assertNotIn("SYNTHETIC-PRIVATE-RAW", json.dumps(result))

    def test_worker_stdout_size_limit_precedes_json_parsing(self):
        process = self.fake_process()
        class Key:
            fileobj = process.stdout
        class Selector:
            def __enter__(self): return self
            def __exit__(self, *_args): pass
            def register(self, *_args): pass
            def select(self, *_args): return [(Key(), 1)]
        with patch.object(capture.selectors, "DefaultSelector", return_value=Selector()), \
             patch.object(capture.os, "read", return_value=b"X" * 17), \
             patch.object(process.stdout, "fileno", return_value=999), \
             patch.object(capture, "MAX_METADATA_BYTES", 16):
            with self.assertRaisesRegex(capture.CaptureError, "worker_output_limit"):
                capture._read_worker_output(process, 1)

    def test_standalone_public_main_calls_supervisor(self):
        with patch.object(capture, "observe_supervised", return_value={"exit_code": 0}) as supervised, \
             patch.object(capture, "observe", side_effect=AssertionError("unsupervised public entry")), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(capture.main(["observe", "--target-ssid", SSID]), 0)
        supervised.assert_called_once()


if __name__ == "__main__":
    unittest.main()

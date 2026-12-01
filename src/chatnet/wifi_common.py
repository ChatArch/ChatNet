"""Shared bounded system-tool execution for Wi-Fi management adapters."""
from __future__ import annotations

import os
from pathlib import Path
import selectors
import signal
import subprocess
import threading
import time


class WifiError(RuntimeError):
    """A stable code and safe explanation, without native output or secrets."""

    def __init__(self, code: str, message: str, *, returncode: int | None = None):
        self.code = code
        self.returncode = returncode
        super().__init__(message)


def _stop_group(process: subprocess.Popen) -> None:
    previous = {}
    if threading.current_thread() is threading.main_thread():
        for number in (signal.SIGTERM, signal.SIGINT):
            previous[number] = signal.signal(number, signal.SIG_IGN)
    try:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(process.pid, sig)
            except ProcessLookupError:
                pass
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                continue
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            return
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)


def run_command(argv: list[str], *, input_text: str | None = None,
                timeout: float = 30, env: dict[str, str] | None = None,
                pass_fds: tuple[int, ...] = ()) -> str:
    """Run a fixed argv vector; child input and native errors are never logged.

    The timeout starts process-group termination, followed by up to six seconds
    of cleanup. This does not cancel operations already accepted by an OS daemon.
    """
    if not 0 < timeout <= 180 or not argv or not all(isinstance(x, str) for x in argv):
        raise WifiError("invalid_command", "Invalid system-tool invocation or timeout")
    if os.name != "posix":
        raise WifiError("unsupported_platform", "Wi-Fi system adapters require a supported POSIX platform")
    child_env = os.environ.copy()
    if env:
        child_env.update(env)
    child_env["LC_ALL"] = "C"
    data = input_text.encode("utf-8") if input_text is not None else None
    if data is not None and len(data) > 65536:
        raise WifiError("input_limit", "Wi-Fi system tool input exceeded its limit")
    started = time.monotonic()
    try:
        process = subprocess.Popen(
            argv, stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=child_env,
            start_new_session=True, pass_fds=pass_fds,
        )
    except FileNotFoundError:
        raise WifiError("backend_unavailable", "Required system tool is unavailable: " + Path(argv[0]).name) from None
    except PermissionError:
        raise WifiError("permission_denied", "The operating system denied execution of the Wi-Fi tool") from None
    stdout = bytearray()
    received, sent = 0, 0
    try:
        with selectors.DefaultSelector() as selector:
            for stream in (process.stdout, process.stderr):
                os.set_blocking(stream.fileno(), False)
                selector.register(stream, selectors.EVENT_READ)
            if process.stdin is not None:
                if not data:
                    process.stdin.close()
                else:
                    os.set_blocking(process.stdin.fileno(), False)
                    selector.register(process.stdin, selectors.EVENT_WRITE)
            while selector.get_map():
                remaining = timeout - (time.monotonic() - started)
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(argv, timeout)
                for key, _event in selector.select(min(remaining, 0.2)):
                    stream = key.fileobj
                    if stream is process.stdin:
                        try:
                            sent += os.write(stream.fileno(), data[sent:sent + 4096])
                        except BrokenPipeError:
                            sent = len(data)
                        except BlockingIOError:
                            continue
                        if sent >= len(data):
                            selector.unregister(stream)
                            stream.close()
                        continue
                    try:
                        chunk = os.read(stream.fileno(), 65536)
                    except BlockingIOError:
                        continue
                    if not chunk:
                        selector.unregister(stream)
                        continue
                    received += len(chunk)
                    if received > 2 * 1024 * 1024:
                        raise WifiError("output_limit", "Wi-Fi system tool exceeded its output limit")
                    if stream is process.stdout:
                        stdout.extend(chunk)
            process.wait(timeout=max(0.001, timeout - (time.monotonic() - started)))
    except subprocess.TimeoutExpired:
        _stop_group(process)
        raise WifiError("command_timeout", "The Wi-Fi system operation exceeded its time budget; recheck the interface state") from None
    except BaseException:
        _stop_group(process)
        raise
    finally:
        if process.poll() is not None:
            _stop_group(process)
        for stream in (process.stdin, process.stdout, process.stderr):
            if stream is not None:
                stream.close()
    if process.returncode:
        raise WifiError("command_failed", "Wi-Fi system tool failed (exit %s); check system permissions and network configuration" % process.returncode,
                        returncode=process.returncode)
    try:
        return stdout.decode("utf-8")
    except UnicodeError:
        raise WifiError("invalid_output", "Wi-Fi system tool returned invalid text") from None

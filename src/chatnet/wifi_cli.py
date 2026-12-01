"""Thin Click entrypoints for scoped Wi-Fi observation and offline work."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import signal
import threading

import click
from chatstyle import CommandField, CommandSchema, add_interactive_option, resolve_command_inputs

from chatnet.wifi_audit import build_candidates, verify_candidates
from chatnet.wifi_common import WifiError
from chatnet import wifi_manage


@click.group(name="wifi")
@click.pass_context
def wifi(context: click.Context) -> None:
    """Manage system Wi-Fi, observe scoped traffic and verify offline candidates."""
    # Scope signal handling to the CLI context, never to imported Python APIs.
    if threading.current_thread() is threading.main_thread():
        previous = signal.getsignal(signal.SIGTERM)

        def terminate(signum, _frame):
            raise SystemExit(128 + signum)

        signal.signal(signal.SIGTERM, terminate)
        context.call_on_close(lambda: signal.signal(signal.SIGTERM, previous))


def _management_error(error: WifiError) -> click.ClickException:
    message = "%s: %s" % (error.code, error)
    if getattr(error, "created_profile_cleanup_failed", False):
        import uuid
        try:
            identifier = str(uuid.UUID(str(getattr(error, "created_profile_uuid", ""))))
        except ValueError:
            identifier = "unknown"
        message += "; temporary profile cleanup is incomplete; inspect profile UUID " + identifier
    return click.ClickException(message)


def _management_call(operation, *args, **kwargs):
    try:
        result = operation(*args, **kwargs)
    except WifiError as error:
        raise _management_error(error) from None
    click.echo(json.dumps(result, ensure_ascii=False))
    return result


@wifi.command(name="capabilities")
def capabilities() -> None:
    """Describe OS backends and requirements; no downloads or network changes."""
    _management_call(wifi_manage.wifi_capabilities)


@wifi.command(name="interfaces")
def interfaces() -> None:
    """List wireless interfaces without reading credentials."""
    _management_call(wifi_manage.list_wifi_interfaces)


@wifi.command(name="status")
@click.option("--interface", default=None, help="Wireless interface; auto-select only when exactly one exists.")
def status(interface: str | None) -> None:
    """Read association status; does not test Internet access."""
    _management_call(wifi_manage.wifi_status, interface)


@wifi.command(name="scan")
@click.option("--interface", default=None)
@click.option("--ssid", default=None, help="Optional exact SSID filter.")
def scan(interface: str | None, ssid: str | None) -> None:
    """Request a system Wi-Fi scan; may transmit probe requests."""
    _management_call(wifi_manage.scan_wifi, interface, ssid=ssid)


@wifi.command(name="profiles")
@click.option("--interface", default=None)
def profiles(interface: str | None) -> None:
    """List saved network metadata, never saved passwords."""
    _management_call(wifi_manage.list_wifi_profiles, interface)


@wifi.command(name="connect")
@click.option("--interface", default=None)
@click.option("--ssid", default=None, help="Exact network name; exclusive with --profile.")
@click.option("--profile", default=None, help="System-saved profile name or UUID; uses existing credentials.")
@click.option("--bssid", default=None, help="Optional exact AP MAC for an SSID connection.")
@click.option("--password-stdin", is_flag=True, help="Read one passphrase line from stdin; never put a password in argv.")
@click.option("--open", "open_network", is_flag=True, help="Explicitly select an unencrypted network.")
@click.option("--timeout", default=30, show_default=True, type=click.IntRange(1,120))
@add_interactive_option
def connect(interface: str | None, ssid: str | None, profile: str | None,
            bssid: str | None, password_stdin: bool, open_network: bool,
            timeout: int, interactive: bool | None) -> None:
    """Connect one network; may interrupt Wi-Fi and uses the OS credential path."""
    if (ssid is None) == (profile is None):
        raise click.UsageError("Provide exactly one --ssid or --profile")
    password = None
    if password_stdin:
        if profile is not None or open_network:
            raise click.UsageError("--password-stdin requires an SSID and cannot be combined with --profile or --open")
        if sys.stdin.isatty():
            raise click.UsageError("--password-stdin expects redirected input; use interactive connection for a hidden prompt")
        password = sys.stdin.readline(1030)
        if len(password) >= 1030:
            raise click.UsageError("Passphrase input exceeds its size limit")
        password = password.removesuffix("\n").removesuffix("\r")
    arguments = dict(ssid=ssid, profile=profile, password=password, bssid=bssid,
                     timeout=timeout, open_network=open_network)
    try:
        try:
            result = wifi_manage.connect_wifi(interface, **arguments)
        except WifiError as error:
            if error.code != "credentials_required" or profile is not None or password_stdin or open_network:
                raise
            schema = CommandSchema(name="chatnet wifi connect", fields=(
                CommandField("password", "Wi-Fi passphrase", required=True, sensitive=True,
                             missing_message="A passphrase is required; use an interactive terminal or --password-stdin"),))
            values = resolve_command_inputs(schema=schema, provided={}, interactive=interactive,
                                             usage="chatnet wifi connect --ssid NAME [--password-stdin]")
            arguments["password"] = values["password"]
            result = wifi_manage.connect_wifi(interface, **arguments)
    except WifiError as error:
        raise _management_error(error) from None
    click.echo(json.dumps(result, ensure_ascii=False))
    if result.get("status") not in {"connected", "already_connected"}:
        raise click.exceptions.Exit(2)


@wifi.command(name="disconnect")
@click.option("--interface", required=True, help="Explicit wireless interface to disconnect.")
@click.option("--timeout", default=15, show_default=True, type=click.IntRange(1,120))
def disconnect(interface: str, timeout: int) -> None:
    """Disconnect this Wi-Fi interface while retaining its saved profiles."""
    result = _management_call(wifi_manage.disconnect_wifi, interface, timeout=timeout)
    if result.get("status") not in {"disconnected", "already_disconnected"}:
        raise click.exceptions.Exit(2)


@wifi.command(name="candidates")
@click.option("--ssid", "ssids", multiple=True, required=True, help="Authorized SSID; repeat for up to 16 targets.")
@click.option("--wordlist", required=True, type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--output-dir", type=click.Path(file_okay=False, path_type=Path), default=None, help="Private output directory; defaults to ChatArch Wi-Fi state.")
@click.option("--limit", default=5000, show_default=True, type=click.IntRange(1,10000), help="Maximum candidates per SSID.")
def candidates(ssids: tuple[str,...], wordlist: Path, output_dir: Path | None, limit: int) -> None:
    """Prepare bounded guesses from SSID variants and a local wordlist."""
    try:
        result = build_candidates(ssids, wordlist, output_dir, limit)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(result, ensure_ascii=False))

@wifi.command(name="verify")
@click.option("--hashcat", required=True, type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--hashes", required=True, type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--candidates", "candidate_file", required=True, type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--ssid", required=True, help="Exact authorized SSID in the supplied records.")
@click.option("--bssid", required=True, help="Exact AP MAC address in the supplied records.")
@click.option("--runtime", default=30, show_default=True, type=click.IntRange(1,120), help="Hashcat session limit; outer wall limit adds 30 seconds.")
@click.option("--state-dir", type=click.Path(file_okay=False, path_type=Path), default=None, help="Private state root; defaults to ChatArch Wi-Fi state.")
@click.option("--device", default=1, show_default=True, type=click.IntRange(1,128), help="Single Hashcat backend device ID.")
@click.option("--backend", default="auto", show_default=True, type=click.Choice(["auto","cuda","opencl"]))
def verify(hashcat: Path, hashes: Path, candidate_file: Path, ssid: str, bssid: str,
           runtime: int, state_dir: Path | None, device: int, backend: str) -> None:
    """Verify scoped existing hc22000 records; never authenticate online."""
    try:
        result = verify_candidates(hashcat, hashes, candidate_file, ssid, bssid,
                                   runtime, state_dir, device, backend)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(result))
    if result["status"] not in {"matched","exhausted"}:
        raise click.exceptions.Exit(2)


@wifi.command(name="observe")
@click.option("--interface", required=True, help="Explicit wireless interface to observe.")
@click.option("--target-ssid", "target_ssids", multiple=True, required=True, help="Authorized SSID; repeat to set the observation scope.")
@click.option("--duration", default=120, show_default=True, type=click.IntRange(1,180),
              help="Observation budget; parent watchdog adds 15 seconds before terminating the worker.")
@click.option("--monitor", is_flag=True, help="Request monitor capture; this may interrupt this interface.")
@click.option("--output-dir", type=click.Path(file_okay=False, path_type=Path), default=None)
@click.option("--max-packets", default=100000, show_default=True, type=click.IntRange(1,100000))
@click.option("--max-bytes", default=16777216, show_default=True, type=click.IntRange(24,16777216),
              help="Maximum capture file size, including the 24-byte pcap header.")
def observe(interface: str, target_ssids: tuple[str,...], duration: int, monitor: bool,
            output_dir: Path | None, max_packets: int, max_bytes: int) -> None:
    """Observe bounded scoped traffic without active disconnection."""
    from chatnet.wifi_capture import observe_supervised as capture_observe

    try:
        result = capture_observe(interface, target_ssids, duration=duration,
                                 output_dir=output_dir, monitor=monitor,
                                 max_packets=max_packets, max_bytes=max_bytes)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(result, ensure_ascii=False))
    if result.get("exit_code", 0):
        raise click.exceptions.Exit(int(result["exit_code"]))


@wifi.group(name="radio")
def radio() -> None:
    """Inspect or explicitly retune a supported local wireless radio."""


@radio.command(name="status")
@click.option("--interface", default="en1", show_default=True)
@click.option("--state-dir", type=click.Path(file_okay=False, path_type=Path), default=None)
def radio_status(interface: str, state_dir: Path | None) -> None:
    """Read the current radio status without changing association."""
    from chatnet.wifi_radio import radio_operation
    try:
        result = radio_operation("status", interface=interface, state_dir=state_dir)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(result, ensure_ascii=False))


@radio.command(name="channel")
@click.option("--interface", default="en1", show_default=True)
@click.option("--channel", required=True, type=click.IntRange(1,233))
@click.option("--allow-disassociate", is_flag=True, required=True,
              help="Allow interruption of this radio's association; automatic restoration is not guaranteed.")
@click.option("--state-dir", type=click.Path(file_okay=False, path_type=Path), default=None)
def radio_channel(interface: str, channel: int, allow_disassociate: bool, state_dir: Path | None) -> None:
    """Retune a radio, interrupting association without guaranteed restoration."""
    from chatnet.wifi_radio import radio_operation
    try:
        result = radio_operation("channel", interface=interface, channel=channel,
                                 allow_disassociate=allow_disassociate, state_dir=state_dir)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(result, ensure_ascii=False))

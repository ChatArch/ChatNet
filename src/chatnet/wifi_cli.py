"""Thin Click entrypoints for scoped Wi-Fi observation and offline work."""
from __future__ import annotations

import json
from pathlib import Path

import click

from chatnet.wifi_audit import build_candidates, verify_candidates


@click.group(name="wifi")
def wifi() -> None:
    """Scoped wireless observation and offline candidate verification."""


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

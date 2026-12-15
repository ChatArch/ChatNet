"""TP-Link router status and virtual server management."""

from __future__ import annotations

import json
import re
from collections import Counter
from functools import wraps
from pathlib import Path
from typing import NamedTuple

import click
from chatstyle import CommandField, CommandSchema, add_interactive_option, resolve_command_inputs

from chatnet.tplogin import TPLogin, TPLoginError, check_conflicts, validate_mapping

_BACKUP_FORMAT = "chattool.tplogin.ufw.v1"
_PROTO = click.Choice(["all", "tcp", "udp"])
_RULE_SPEC = CommandField("rule_spec", "Rule spec (OUT_PORT:LOCAL_IP:IN_PORT)", required=True)
_NAME = CommandField("name", "Rule name", required=True, missing_message="Missing --name.")
_PASSWORD = CommandField(
    "password", "Router password", required=True, sensitive=True,
    missing_message="Set TPLOGIN_AUTH_PASSWORD or enter the router password interactively.",
)


def _router_command(*fields: CommandField):
    """Prompt only for missing inputs and translate the client's safe errors for Click."""

    def decorate(callback):
        @add_interactive_option
        @wraps(callback)
        def invoke(interactive, **kwargs):
            ctx = click.get_current_context()
            try:
                client = TPLogin()
                inputs = resolve_command_inputs(
                    schema=CommandSchema(name=ctx.command_path, fields=(*fields, _PASSWORD)),
                    provided={**kwargs, "password": client.password},
                    interactive=interactive,
                    usage=ctx.get_usage(),
                )
                client.password = inputs.pop("password")
                kwargs.update(inputs)
                return callback(client, **kwargs)
            except (TPLoginError, ValueError) as exc:
                raise click.ClickException(str(exc)) from None

        return invoke

    return decorate


@click.group(name="tplogin")
def tplogin():
    """Read TP-Link router status and manage port forwarding."""


@tplogin.command()
@_router_command()
def info(client: TPLogin):
    """Show router device information as JSON."""
    click.echo(json.dumps(client.get_device_info(), indent=2, ensure_ascii=False))


@tplogin.command()
@click.option("--json", "as_json", is_flag=True, help="Include available WAN status fields.")
@_router_command()
def wan(client: TPLogin, as_json: bool):
    """Print the router's WAN IPv4 address."""
    status = client.get_wan_status()
    click.echo(json.dumps(status, ensure_ascii=False) if as_json else status["ipaddr"])


def _external_port(rule: dict) -> str:
    start = str(rule["src_dport_start"])
    end = str(rule.get("src_dport_end") or start)
    return start if start == end else f"{start}-{end}"


def _to_rule_spec(rule: dict) -> str:
    return f"{_external_port(rule)}:{rule['dest_ip']}:{rule['dest_port']}"


def _render_ufw_table(rules: list[dict]):
    if not rules:
        click.echo("No virtual server rules.")
        return
    rows = [("ID", "NAME", "PROTO", "EXT_PORT", "INT_PORT", "IP")]
    for idx, rule in enumerate(rules, start=1):
        rows.append((
            str(idx), rule["name"], rule["proto"].upper(), _external_port(rule),
            str(rule["dest_port"]), rule["dest_ip"],
        ))
    widths = [max(map(len, column)) for column in zip(*rows)]
    for row in rows:
        click.echo("  ".join(value.ljust(width) for value, width in zip(row, widths)).rstrip())


class _Mapping(NamedTuple):
    start: int
    end: int | None
    ip: str
    port: int
    proto: str | None

    def as_rule(self) -> dict:
        return {
            "src_dport_start": str(self.start), "src_dport_end": str(self.end or self.start),
            "dest_ip": self.ip, "dest_port": str(self.port), "proto": self.proto,
        }


def _parse_rule_spec(spec: str, proto: str | None) -> _Mapping:
    match = re.fullmatch(r"([0-9]{1,5})(?:-([0-9]{1,5}))?:([^:]+):([0-9]{1,5})", spec)
    if not match:
        raise click.BadParameter("Expected OUT_PORT:LOCAL_IP:IN_PORT or START-END:LOCAL_IP:IN_PORT.")
    first, last, ip, target = match.groups()
    start, end, port = int(first), int(last) if last else None, int(target)
    try:
        validate_mapping(start, end, ip, port, proto)
    except ValueError as exc:
        raise click.BadParameter(str(exc)) from None
    return _Mapping(start, None if end == start else end, ip, port, proto)


@tplogin.group(name="ufw", invoke_without_command=True)
@click.pass_context
def ufw(ctx):
    """Manage the router's virtual server rules."""
    if ctx.invoked_subcommand is None:
        ctx.invoke(ufw_status)


@ufw.command(name="status")
@_router_command()
def ufw_status(client: TPLogin):
    """List virtual server rules."""
    _render_ufw_table(client.list_virtual_servers())


@ufw.command(name="list", hidden=True)
@add_interactive_option
@click.pass_context
def ufw_list(ctx, interactive):
    ctx.invoke(ufw_status, interactive=interactive)


def _add(client: TPLogin, mapping: _Mapping):
    if not client.add_virtual_server(*mapping):
        raise click.ClickException("Failed to add a virtual server rule.")


@ufw.command(name="add")
@click.argument("rule_spec", required=False)
@click.option("--proto", type=_PROTO, default="all", show_default=True, help="Forwarding protocol.")
@_router_command(_RULE_SPEC)
def ufw_add(client: TPLogin, rule_spec: str, proto: str):
    """Add a rule in OUT_PORT:LOCAL_IP:IN_PORT format. Port ranges use START-END."""
    _add(client, _parse_rule_spec(rule_spec, proto))
    _render_ufw_table(client.list_virtual_servers())


@ufw.command(name="update")
@click.argument("rule_spec", required=False)
@click.option("--name", help="Rule name to update, e.g. redirect_1.")
@click.option("--proto", type=_PROTO, help="Forwarding protocol. Omit to keep the current protocol.")
@click.option("--dry-run", is_flag=True, help="Preview the change without writing to the router.")
@_router_command(_RULE_SPEC, _NAME)
def ufw_update(client: TPLogin, rule_spec: str, name: str, proto: str | None, dry_run: bool):
    """Update one named rule in OUT_PORT:LOCAL_IP:IN_PORT format."""
    mapping = _parse_rule_spec(rule_spec, proto)
    result = client.update_virtual_server(name, *mapping, dry_run=dry_run)
    before, after = result["before"], result["after"]
    action = "updated" if result["changed"] else "unchanged"
    if dry_run:
        action = "dry-run" if result["changed"] else "dry-run, unchanged"
    click.echo(
        f"{name} ({action})  {_to_rule_spec(before)} {before['proto']} -> "
        f"{_to_rule_spec(after)} {after['proto']}"
    )


def _delete(client: TPLogin, name: str):
    if not client.delete_virtual_server(name):
        raise click.ClickException("Failed to delete a virtual server rule.")


@ufw.command(name="delete")
@click.option("--name", help="Rule name, e.g. redirect_3.")
@click.option("--id", "rule_id", type=click.IntRange(min=1), help="Row number shown by status.")
@_router_command()
def ufw_delete(client: TPLogin, name: str | None, rule_id: int | None):
    """Delete one rule by name or row number."""
    if bool(name) == (rule_id is not None):
        raise click.UsageError("Provide exactly one of --name or --id.")
    if rule_id is not None:
        rules = client.list_virtual_servers()
        if rule_id > len(rules):
            raise click.BadParameter("Rule ID is out of range.", param_hint="--id")
        name = rules[rule_id - 1]["name"]
    _delete(client, name)
    _render_ufw_table(client.list_virtual_servers())


@ufw.command(name="dump")
@click.argument("path", default="tplogin_ufw_rules.json", type=click.Path(dir_okay=False, path_type=Path))
@_router_command()
def ufw_dump(client: TPLogin, path: Path):
    """Export forwarding rules as a portable JSON backup."""
    entries = [
        {"spec": _to_rule_spec(rule), "proto": rule["proto"].lower()}
        for rule in client.list_virtual_servers()
    ]
    try:
        with click.open_file(str(path), "w", encoding="utf-8", atomic=True) as stream:
            json.dump({"format": _BACKUP_FORMAT, "rules": entries}, stream, indent=2)
    except OSError:
        raise click.ClickException("Could not write the backup file.") from None
    click.echo(f"Exported {len(entries)} rules to {path}")


def _read_backup(path: Path) -> list[_Mapping]:
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise click.ClickException("Cannot read the backup as UTF-8 JSON.") from None
    if isinstance(entries, dict):
        if entries.get("format", _BACKUP_FORMAT) != _BACKUP_FORMAT:
            raise click.ClickException("Unsupported backup format.")
        entries = entries.get("rules")
    if not isinstance(entries, list):
        raise click.ClickException("Expected a list of rules in the backup.")

    mappings = []
    for index, entry in enumerate(entries, start=1):
        if isinstance(entry, str):
            entry = {"spec": entry}
        if not isinstance(entry, dict) or not isinstance(entry.get("spec"), str):
            raise click.ClickException(f"Missing spec for backup rule {index}.")
        proto = entry.get("proto", "all")
        if not isinstance(proto, str) or proto.lower() not in _PROTO.choices:
            raise click.ClickException(f"Invalid protocol for backup rule {index}.")
        mappings.append(_parse_rule_spec(entry["spec"], proto.lower()))
    return mappings


@ufw.command(name="load")
@click.argument("path", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--merge", is_flag=True, help="Add only missing rules (default).")
@click.option("--delete", is_flag=True, help="Remove extra rules and add missing rules.")
@click.option("--replace", is_flag=True, help="Remove all existing rules and import the backup.")
@_router_command()
def ufw_load(client: TPLogin, path: Path, merge: bool, delete: bool, replace: bool):
    """Load a JSON backup. Validate the full plan before writing to the router."""
    if sum((merge, delete, replace)) > 1:
        raise click.UsageError("Choose only one of --merge, --delete or --replace.")
    mappings = _read_backup(path)
    if not mappings and (delete or replace):
        raise click.ClickException("Refusing to clear router rules from an empty backup.")

    desired = set(mappings)
    planned, removals, additions = [], [], []
    known = set()
    for rule in client.list_virtual_servers():
        current = _parse_rule_spec(_to_rule_spec(rule), rule["proto"].lower())
        if replace or (delete and current not in desired):
            removals.append(rule["name"])
        else:
            planned.append(rule)
            known.add(current)

    # Check both retained rules and earlier additions before any destructive operation.
    for mapping in mappings:
        if mapping in known:
            continue
        check_conflicts(planned, mapping.start, mapping.end, mapping.proto)
        additions.append(mapping)
        planned.append(mapping.as_rule())
        known.add(mapping)

    for name in removals:
        _delete(client, name)
    for mapping in additions:
        _add(client, mapping)
    final = client.list_virtual_servers()
    expected = Counter((_to_rule_spec(r), r["proto"]) for r in planned)
    if expected != Counter((_to_rule_spec(r), r["proto"]) for r in final):
        raise click.ClickException("Import could not be verified. Check the router before retrying.")
    click.echo(f"added={len(additions)}, deleted={len(removals)}, skipped={len(mappings) - len(additions)}")
    _render_ufw_table(final)

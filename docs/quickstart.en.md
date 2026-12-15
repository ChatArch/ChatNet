# Quickstart

Choose a task before running commands. Normal connections and offline passphrase verification are separate workflows.

<div class="grid cards" markdown>

- **Inspect the environment**

    [Check capabilities, interfaces and status](#inspect-the-environment) without changing association.

- **Use a saved profile**

    [Reuse system configuration](#use-a-saved-profile) without reading its saved password.

- **Connect a new network**

    [Supply one known passphrase](#connect-a-known-network), never a password list.

- **Run generic diagnostics**

    [Check links or recovery state](#generic-network-tools) with independent tools.

</div>

## Inspect the environment

```sh
python -m pip install ChatNet
chatnet wifi capabilities
chatnet wifi interfaces
chatnet wifi status
chatnet wifi profiles
```

Omit `--interface` only when exactly one wireless interface exists. Multiple interfaces require an explicit selection. `available=false` describes missing backend/device conditions, not necessarily a failed package installation. Scanning is a separate action and may transmit probes:

```sh
chatnet wifi scan
```

## Use a saved profile

Select an identifier from the actual `profiles` result. Replace the example profile name below; use a UUID on Linux when names are ambiguous.

```sh
chatnet wifi connect --profile 'Office WiFi' --timeout 30 -I
chatnet wifi status
```

`--profile` reuses system credentials and cannot be combined with a new passphrase, `--bssid` or `--open`. Connecting may replace the current Wi-Fi association. Confirm an independent management path before remote changes.

## Connect a known network

Replace the example SSID with an authorized target. In a terminal, `-i` uses a hidden ChatStyle prompt. Do not place passphrases in command arguments, example files or shell history.

```sh
chatnet wifi connect --ssid 'Office WiFi' --timeout 30 -i
```

Automation uses `--password-stdin -I` with one passphrase line from a controlled credential provider. This flag requires redirected input rather than visible terminal entry. Open networks require explicit `--open`. If an existing profile conflicts with the new-secret policy, reuse its credentials or update it through the system manager; ChatNet does not overwrite saved secrets.

Only `connected` and `already_connected` are normal connection success states. Unverified target identity exits with code 2. An existing connection does not mean the supplied password was revalidated. Test Internet access separately.

Disconnect requires an explicit real wireless interface and retains saved profiles. For a Linux machine whose wireless interface has been confirmed as `wlan0`:

```sh
chatnet wifi disconnect --interface wlan0 --timeout 15
```

## Check the router’s upstream address

With an existing ChatEnv `TPLink` configuration, run these read-only commands directly. For a new installation, [configure the router](tplogin.md) first.

```sh
chatnet tplogin wan -I
chatnet tplogin wan --json -I
chatnet tplogin ufw status
```

`wan` prints the router’s upstream IPv4 address, which may be private. `ufw status` lists port forwarding rules on this router.

## Generic network tools

```sh
chatnet links --url https://example.com
chatnet proxy autostart print --help
chatnet recovery check --json-output
chatnet recovery logs --json-output --limit 5
```

`recovery check` needs an existing [recovery configuration](recovery.md). Recovery without `--execute` does not perform network changes. Proxy serving, port scans and recovery are independent tools; see the [CLI tree](cli-tree.md) for parameters. [Observation and offline verification](wifi.md) have their own input and system requirements and are not prerequisites for joining Wi-Fi.

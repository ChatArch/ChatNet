# CLI Tree

ChatNet uses shared `chatstyle.add_tree_option()` to render the real Click registry. `chatnet --tree` includes signatures; `chatnet --tree-brief` retains the same nodes and descriptions without signatures.

## Top-level commands

```console
chatnet
├── --help  # Show this message and exit.
├── --version  # Show the version and exit.
├── --tree  # Print the registered CLI tree and exit.
├── --tree-brief  # Print the registered CLI tree without parameter signatures and exit.
├── links  # Check URLs; reads local paths and sends HTTP requests.
├── ping  # Scan hosts with ICMP; sends network traffic and may write --output.
├── proxy  # Run explicit proxy helpers; credentials stay masked.
├── recovery  # Diagnose and recover locally; settings come from ChatEnv.
├── services  # Check browser services; sends requests and redacts Chromium tokens.
├── ssh  # Scan TCP ports; sends network traffic and may write --output.
├── tplogin  # Read TP-Link router status and manage port forwarding.
└── wifi  # Manage system Wi-Fi, observe scoped traffic and verify offline candidates.
```

| Task | Guide |
| --- | --- |
| Connect and inspect Wi-Fi | [Wi-Fi management](wifi-management.md) |
| Check WAN status and manage port forwarding | [TP-Link routers](tplogin.md) |
| Capture and offline records | [Observation and verification](wifi.md) |
| Recovery and retained events | [Offline recovery](recovery.md) |
| Python calls and requirements | [APIs](api.md), [capabilities](capabilities.md) |

## Full tree

```text
chatnet
├── --help  # Show this message and exit.
├── --version  # Show the version and exit.
├── --tree  # Print the registered CLI tree and exit.
├── --tree-brief  # Print the registered CLI tree without parameter signatures and exit.
├── links [--path PATH-VALUE] [--glob GLOBS] [--url URLS] [--filter FILTER-REGEX] [--timeout TIMEOUT]  # Check URLs; reads local paths and sends HTTP requests.
├── ping [--network NETWORK] [--concurrency CONCURRENCY] [--output OUTPUT]  # Scan hosts with ICMP; sends network traffic and may write --output.
├── proxy  # Run explicit proxy helpers; credentials stay masked.
│   ├── autostart  # Create non-sudo user systemd autostart artifacts.
│   │   ├── install [--service-name SERVICE-NAME] [--bind BIND] [--port PORT] [--allow-cidr ALLOW-CIDR] [--user USERNAME] [--env-file ENV-FILE] [--python PYTHON-BIN] [--enable] [--interactive]  # Write a user systemd unit and optionally enable it.
│   │   └── print [--service-name SERVICE-NAME] [--bind BIND] [--port PORT] [--allow-cidr ALLOW-CIDR] [--user USERNAME] [--env-file ENV-FILE] [--python PYTHON-BIN] [--interactive]  # Render a user systemd unit; read-only text output.
│   ├── check [--proxy-url PROXY-URL] [--url TARGET-URL] [--user USERNAME] [--password PASSWORD] [--expect-status EXPECT-STATUS] [--timeout TIMEOUT] [--show-body] [--interactive]  # Check a URL via proxy; sends a request and redacts the proxy URL.
│   └── serve [--bind BIND] [--port PORT] [--allow-cidr ALLOW-CIDR] [--user USERNAME] [--password PASSWORD] [--timeout TIMEOUT] [--interactive]  # Serve a forward proxy; long-running listener with no secret output.
├── recovery  # Diagnose and recover locally; settings come from ChatEnv.
│   ├── check [--json-output]  # Check the configured link; never change network state.
│   ├── logs [--limit LIMIT] [--status STATUS] [--incident-id INCIDENT-ID] [--json-output]  # Read retained private recovery events; never inspect hardware.
│   └── run [--execute] [--json-output]  # Plan a recovery, or execute it with safety and budget checks.
├── services [--chromium-url CHROMIUM-URL] [--chromium-token CHROMIUM-TOKEN] [--chromedriver-url CHROMEDRIVER-URL] [--playwright-url PLAYWRIGHT-URL] [--timeout TIMEOUT]  # Check browser services; sends requests and redacts Chromium tokens.
├── ssh [--input INPUT-FILE] [--network NETWORK] [--port PORT] [--concurrency CONCURRENCY] [--output OUTPUT]  # Scan TCP ports; sends network traffic and may write --output.
├── tplogin  # Read TP-Link router status and manage port forwarding.
│   ├── info [--interactive]  # Show router device information as JSON.
│   ├── ufw  # Manage the router's virtual server rules.
│   │   ├── add [RULE-SPEC] [--proto PROTO] [--interactive]  # Add a rule in OUT_PORT:LOCAL_IP:IN_PORT format. Port ranges use START-END.
│   │   ├── delete [--name NAME] [--id RULE-ID] [--interactive]  # Delete one rule by name or row number.
│   │   ├── dump [PATH] [--interactive]  # Export forwarding rules as a portable JSON backup.
│   │   ├── load <PATH> [--merge] [--delete] [--replace] [--interactive]  # Load a JSON backup. Validate the full plan before writing to the router.
│   │   ├── status [--interactive]  # List virtual server rules.
│   │   └── update [RULE-SPEC] [--name NAME] [--proto PROTO] [--dry-run] [--interactive]  # Update one named rule in OUT_PORT:LOCAL_IP:IN_PORT format.
│   └── wan [--json] [--interactive]  # Print the router's WAN IPv4 address.
└── wifi  # Manage system Wi-Fi, observe scoped traffic and verify offline candidates.
    ├── candidates [--ssid SSIDS] [--wordlist WORDLIST] [--output-dir OUTPUT-DIR] [--limit LIMIT]  # Prepare bounded guesses from SSID variants and a local wordlist.
    ├── capabilities  # Describe OS backends and requirements; no downloads or network changes.
    ├── connect [--interface INTERFACE] [--ssid SSID] [--profile PROFILE] [--bssid BSSID] [--password-stdin] [--open] [--timeout TIMEOUT] [--interactive]  # Connect one network; may interrupt Wi-Fi and uses the OS credential path.
    ├── disconnect [--interface INTERFACE] [--timeout TIMEOUT]  # Disconnect this Wi-Fi interface while retaining its saved profiles.
    ├── interfaces  # List wireless interfaces without reading credentials.
    ├── observe [--interface INTERFACE] [--target-ssid TARGET-SSIDS] [--duration DURATION] [--monitor] [--output-dir OUTPUT-DIR] [--max-packets MAX-PACKETS] [--max-bytes MAX-BYTES]  # Observe bounded scoped traffic without active disconnection.
    ├── profiles [--interface INTERFACE]  # List saved network metadata, never saved passwords.
    ├── radio  # Inspect or explicitly retune a supported local wireless radio.
    │   ├── channel [--interface INTERFACE] [--channel CHANNEL] [--allow-disassociate] [--state-dir STATE-DIR]  # Retune a radio, interrupting association without guaranteed restoration.
    │   └── status [--interface INTERFACE] [--state-dir STATE-DIR]  # Read the current radio status without changing association.
    ├── scan [--interface INTERFACE] [--ssid SSID]  # Request a system Wi-Fi scan; may transmit probe requests.
    ├── status [--interface INTERFACE]  # Read association status; does not test Internet access.
    └── verify [--hashcat HASHCAT] [--hashes HASHES] [--candidates CANDIDATE-FILE] [--ssid SSID] [--bssid BSSID] [--runtime RUNTIME] [--state-dir STATE-DIR] [--device DEVICE] [--backend BACKEND]  # Verify scoped existing hc22000 records; never authenticate online.
```

## Brief tree

```text
chatnet
├── --help  # Show this message and exit.
├── --version  # Show the version and exit.
├── --tree  # Print the registered CLI tree and exit.
├── --tree-brief  # Print the registered CLI tree without parameter signatures and exit.
├── links  # Check URLs; reads local paths and sends HTTP requests.
├── ping  # Scan hosts with ICMP; sends network traffic and may write --output.
├── proxy  # Run explicit proxy helpers; credentials stay masked.
│   ├── autostart  # Create non-sudo user systemd autostart artifacts.
│   │   ├── install  # Write a user systemd unit and optionally enable it.
│   │   └── print  # Render a user systemd unit; read-only text output.
│   ├── check  # Check a URL via proxy; sends a request and redacts the proxy URL.
│   └── serve  # Serve a forward proxy; long-running listener with no secret output.
├── recovery  # Diagnose and recover locally; settings come from ChatEnv.
│   ├── check  # Check the configured link; never change network state.
│   ├── logs  # Read retained private recovery events; never inspect hardware.
│   └── run  # Plan a recovery, or execute it with safety and budget checks.
├── services  # Check browser services; sends requests and redacts Chromium tokens.
├── ssh  # Scan TCP ports; sends network traffic and may write --output.
├── tplogin  # Read TP-Link router status and manage port forwarding.
│   ├── info  # Show router device information as JSON.
│   ├── ufw  # Manage the router's virtual server rules.
│   │   ├── add  # Add a rule in OUT_PORT:LOCAL_IP:IN_PORT format. Port ranges use START-END.
│   │   ├── delete  # Delete one rule by name or row number.
│   │   ├── dump  # Export forwarding rules as a portable JSON backup.
│   │   ├── load  # Load a JSON backup. Validate the full plan before writing to the router.
│   │   ├── status  # List virtual server rules.
│   │   └── update  # Update one named rule in OUT_PORT:LOCAL_IP:IN_PORT format.
│   └── wan  # Print the router's WAN IPv4 address.
└── wifi  # Manage system Wi-Fi, observe scoped traffic and verify offline candidates.
    ├── candidates  # Prepare bounded guesses from SSID variants and a local wordlist.
    ├── capabilities  # Describe OS backends and requirements; no downloads or network changes.
    ├── connect  # Connect one network; may interrupt Wi-Fi and uses the OS credential path.
    ├── disconnect  # Disconnect this Wi-Fi interface while retaining its saved profiles.
    ├── interfaces  # List wireless interfaces without reading credentials.
    ├── observe  # Observe bounded scoped traffic without active disconnection.
    ├── profiles  # List saved network metadata, never saved passwords.
    ├── radio  # Inspect or explicitly retune a supported local wireless radio.
    │   ├── channel  # Retune a radio, interrupting association without guaranteed restoration.
    │   └── status  # Read the current radio status without changing association.
    ├── scan  # Request a system Wi-Fi scan; may transmit probe requests.
    ├── status  # Read association status; does not test Internet access.
    └── verify  # Verify scoped existing hc22000 records; never authenticate online.
```

## Wireless management and separate audit tools

```console
chatnet wifi
├── candidates  # Prepare bounded guesses from SSID variants and a local wordlist.
├── capabilities  # Describe OS backends and requirements; no downloads or network changes.
├── connect  # Connect one network; may interrupt Wi-Fi and uses the OS credential path.
├── disconnect  # Disconnect this Wi-Fi interface while retaining its saved profiles.
├── interfaces  # List wireless interfaces without reading credentials.
├── observe  # Observe bounded scoped traffic without active disconnection.
├── profiles  # List saved network metadata, never saved passwords.
├── radio  # Inspect or explicitly retune a supported local wireless radio.
│   ├── channel  # Retune a radio, interrupting association without guaranteed restoration.
│   └── status  # Read the current radio status without changing association.
├── scan  # Request a system Wi-Fi scan; may transmit probe requests.
├── status  # Read association status; does not test Internet access.
└── verify  # Verify scoped existing hc22000 records; never authenticate online.
```

Management uses OS connection paths. Scanning may transmit probes; connect/disconnect affect association. Observation, candidates and verification are explicit independent operations, never started by `connect`.

## Explicit proxies

```console
chatnet proxy
├── autostart  # Create non-sudo user systemd autostart artifacts.
│   ├── install  # Write a user systemd unit and optionally enable it.
│   └── print  # Render a user systemd unit; read-only text output.
├── check  # Check a URL via proxy; sends a request and redacts the proxy URL.
└── serve  # Serve a forward proxy; long-running listener with no secret output.
```

The server is an explicit proxy. `print` renders configuration while `install` writes an autostart entry. Proxy credentials remain masked in ordinary output.

## One-shot recovery

```console
chatnet recovery
├── check  # Check the configured link; never change network state.
├── logs  # Read retained private recovery events; never inspect hardware.
└── run  # Plan a recovery, or execute it with safety and budget checks.
```

`check` diagnoses, `logs` reads private events and `run --execute` performs guarded recovery. No new background watchdog is enabled.

## Updates and acceptance

The full and brief trees must match the actual command registry. Update help, both languages, Python APIs and installed-artifact checks when commands change. Sensitive option names may appear in trees, never values. Unimplemented commands or platforms must not appear available.

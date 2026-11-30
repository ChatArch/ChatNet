# CLI Tree

ChatNet uses the shared `chatstyle.add_tree_option()` runtime to render its real Click registry. `chatnet --tree` includes parameter signatures; `chatnet --tree-brief` keeps the same nodes and summaries without signatures.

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
└── wifi  # Scoped wireless observation and offline candidate verification.
    ├── candidates [--ssid SSIDS] [--wordlist WORDLIST] [--output-dir OUTPUT-DIR] [--limit LIMIT]  # Prepare bounded guesses from SSID variants and a local wordlist.
    ├── observe [--interface INTERFACE] [--target-ssid TARGET-SSIDS] [--duration DURATION] [--monitor] [--output-dir OUTPUT-DIR] [--max-packets MAX-PACKETS] [--max-bytes MAX-BYTES]  # Observe bounded scoped traffic without active disconnection.
    ├── radio  # Inspect or explicitly retune a supported local wireless radio.
    │   ├── channel [--interface INTERFACE] [--channel CHANNEL] [--allow-disassociate] [--state-dir STATE-DIR]  # Retune a radio, interrupting association without guaranteed restoration.
    │   └── status [--interface INTERFACE] [--state-dir STATE-DIR]  # Read the current radio status without changing association.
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
└── wifi  # Scoped wireless observation and offline candidate verification.
    ├── candidates  # Prepare bounded guesses from SSID variants and a local wordlist.
    ├── observe  # Observe bounded scoped traffic without active disconnection.
    ├── radio  # Inspect or explicitly retune a supported local wireless radio.
    │   ├── channel  # Retune a radio, interrupting association without guaranteed restoration.
    │   └── status  # Read the current radio status without changing association.
    └── verify  # Verify scoped existing hc22000 records; never authenticate online.
```

## Acceptance checklist

- `chatnet --help` must expose `--tree` and `--tree-brief`.
- `chatnet --tree` must list `ping`, `ssh`, `links`, `services`, nested `proxy serve/check/autostart print/install`, `recovery check/logs/run`, and `wifi candidates/verify/observe/radio`.
- `chatnet --tree-brief` must retain the same commands and purpose summaries while omitting signatures.
- The output must not contain the migrated `ecnu` application commands or the scaffold `hello` command.
- Passwords and tokens may appear only as option names; values must never enter tree output or runtime summaries.
- When commands are added or removed, update registry tests, this page, and README together.

# ChatNet

Manage Wi-Fi, diagnose connections, check links and services, or reuse networking APIs from Python. ChatNet provides a common interface while the operating system performs wireless connections.

<div class="grid cards" markdown>

- **Manage Wi-Fi connections**

    Inspect capabilities, interfaces, scans and saved profiles, then connect with known credentials.

    [Management guide](wifi-management.md)

- **Check environment requirements**

    Separate Python dependencies, OS backends, permissions, hardware and optional compute tools.

    [Capabilities and interfaces](capabilities.md)

- **Choose an operation**

    Start with status, a saved connection, link checks or recovery diagnostics.

    [Quickstart](quickstart.md)

- **Observe and verify offline**

    Receive scoped traffic within a budget or verify existing hc22000 records.

    [Separate workflow guide](wifi.md)

</div>

## Documentation map

| Entry | Contents |
| --- | --- |
| [TP-Link routers](tplogin.md) | Check WAN IPv4, preview and update port forwarding, and reuse earlier backups |
| [CLI tree](cli-tree.md) | Registered full and brief trees, command groups and side effects |
| [Python APIs](api.md) | Reusable functions, results and errors |
| [Offline network recovery](recovery.md) | Guarded one-shot Linux recovery, budgets and private events |

```sh
chatnet --help
chatnet --tree
chatnet --tree-brief
chatnet wifi capabilities
```

Normal Wi-Fi management needs neither Hashcat nor monitor mode. Scans may transmit probes and a connection may replace the current wireless association. Association does not prove Internet access. Missing hardware, backends or permissions are capability failures, not evidence of an incorrect passphrase.

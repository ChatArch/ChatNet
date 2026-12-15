# ChatNet

ChatNet is the generic ChatArch networking package for Wi-Fi and TP-Link router management, network diagnostics, link checks, explicit proxies and reusable portal-session helpers.

[Documentation](https://arch.gh.wzhecnu.cn/ChatNet/en/) · [Chinese](README.md) · [Quickstart](docs/quickstart.en.md) · [CLI tree](docs/cli-tree.en.md)

## Choose a task

| Task | Guide | Boundary |
| --- | --- | --- |
| Inspect Wi-Fi, scan and connect | [Wi-Fi management](docs/wifi-management.en.md) | macOS CoreWLAN or Linux NetworkManager; use system credentials or controlled input |
| Check the WAN IPv4 address or edit port forwarding | [TP-Link routers](docs/tplogin.en.md) | Requires a compatible router and its administrator password. Preview updates with `--dry-run` |
| Check platform and permission requirements | [Capabilities and interfaces](docs/capabilities.en.md) | A Python installation does not provide wireless hardware or OS authorization |
| Observe scoped traffic or verify existing offline records | [Observation and offline verification](docs/wifi.en.md) | Optional features, separate from normal connection management |
| Diagnose and recover a Linux connection | [Offline network recovery](docs/recovery.en.md) | Explicit one-shot recovery with identity, management-path and budget guards |
| Check links, ports and services or use a proxy | [Quickstart](docs/quickstart.en.md) | Generic helpers; application-specific portal logic belongs in higher-level packages |

## Install and inspect

```sh
python -m pip install ChatNet
chatnet --help
chatnet --tree
chatnet --tree-brief
chatnet wifi capabilities
chatnet wifi interfaces
```

`chatnet --tree` includes parameter signatures; `chatnet --tree-brief` retains the same commands and descriptions without signatures. Both are generated from the registered CLI through ChatStyle. Capability checks neither download components nor change network state. Inspect `available` and the reported limitations when a supported backend is absent.

Normal Wi-Fi management needs neither Hashcat nor a monitor-mode adapter. macOS uses system CoreWLAN and requires a Swift toolchain for the first helper build. Linux requires a running NetworkManager service and `nmcli`. Location authorization, system policy, hardware and drivers may limit results. ChatNet does not install drivers, replace the networking stack or enable a new daemon.

## Connections and credentials

Use `wifi profiles` to select a saved configuration, then `wifi connect --profile` to reuse its system-managed credentials. Supply a new passphrase through a hidden prompt or `--password-stdin`; there is no plaintext password argument. Connecting or disconnecting affects the selected wireless interface. Association status does not prove Internet access. New Linux profiles are session-only, do not autoconnect and do not save passphrases.

ChatNet-owned runtime state uses `$CHATARCH_HOME`, falling back to `~/.chatarch`. Existing profiles and keychain entries remain OS-managed. Proxy configuration continues to use the ChatEnv `ChatNet` schema. Normal JSON and documentation never contain passwords or tokens.

## Moving TP-Link management from ChatTool

Starting with 0.2.7, change `chattool tplogin` to `chatnet tplogin` and import the Python client with `from chatnet import TPLogin`. You can reuse your ChatEnv `TPLink` configuration and rule backups. For a new installation, [configure the router address and password](docs/tplogin.en.md) first.

```sh
chatnet tplogin wan -I
chatnet tplogin ufw status
```

## Development and APIs

```sh
python -m pip install -e ".[dev,docs]"
python -m pytest -q
mkdocs build --strict
```

[Python APIs](docs/api.en.md) expose reusable operations without shelling out to the CLI. Application-specific campus portal logic belongs in higher-level packages such as `ChatECNU`; ChatNet stays application-neutral.

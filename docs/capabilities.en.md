# Capabilities and interfaces

ChatNet offers a common CLI and Python API over platform networking stacks. An implemented feature, an available environment and a successful connection are separate facts.

## Responsibilities

| Capability | Interface | Extra requirements | Boundary |
| --- | --- | --- | --- |
| Normal Wi-Fi management | `wifi capabilities/interfaces/status/scan/profiles/connect/disconnect` | macOS CoreWLAN or Linux NetworkManager | No Hashcat or monitor-mode requirement |
| Local channel control | `wifi radio status/channel` | macOS CoreWLAN and supported channels | Retuning requires `--allow-disassociate`; restoration is not guaranteed |
| Bounded reception | `wifi observe` | System libpcap, capture permission and adapter capability | Explicit target/time/packet/byte scope; no active disconnection of other clients |
| Candidate preparation | `wifi candidates` | Existing local wordlist | No built-in downloads or online authentication |
| Offline verification | `wifi verify` | Valid hc22000, candidates, Hashcat and compute backend | Exact SSID/BSSID scope; recovered secrets stay in private files |
| Network recovery | `recovery check/logs/run` | Linux, recovery configuration, identity and management-path guards | One-shot operation; no background monitoring |
| [TP-Link routers](tplogin.md) | `tplogin info/wan/ufw` | Reachable, compatible management interface and router administrator credentials | `ufw` manages port forwarding on the router. Update previews read rules without writing them |
| Generic checks and proxy | `links/ping/ssh/services/proxy` | Appropriate reachability and explicit proxy configuration | Independent of wireless authentication |

`observe` produces PCAP and `verify` accepts existing hc22000. No automatic PCAP-to-hc22000 conversion entrypoint is implemented; this is not a fully automatic password-recovery pipeline. Normal management never invokes it implicitly.

## Platforms and dependencies

| Layer | macOS | Linux |
| --- | --- | --- |
| Management backend | System CoreWLAN | Running NetworkManager and `nmcli` |
| Initial preparation | Installed Swift compiler and Apple developer tools | System-configured driver, service and managed wireless device |
| Permissions | Location authorization and administrator rights are separate | System policy governs scanning and activation |
| Profiles and secrets | Existing OS profiles/keychain; no bulk secret reads | Existing profiles/secret agent; new profiles are session-only |
| Device limits | Country code, bands and interface support; identity may be hidden | Device must be available and managed by NetworkManager |
| Other systems | No claim of Windows or other unimplemented management backends | No automatic takeover of standalone iwd, wpa_supplicant or other managers |

Python runtime dependencies are Python >=3.10, ChatEnv, ChatStyle, Click and Requests with bounds in package metadata. pip does not supply wireless drivers, macOS location authorization, NetworkManager, capture permissions or a GPU. Missing components are reported rather than installed automatically. Normal connections require no Hashcat or wordlist download.

ChatNet-owned state defaults to `$CHATARCH_HOME/state/chatnet/`, with `~/.chatarch` used when `CHATARCH_HOME` is unset. OS profiles remain system-managed and are not copied into project secret files.

## Interpreting state

| Observation | What it establishes | What it does not establish |
| --- | --- | --- |
| AP discovered | The interface saw that scan/announcement result | A known password or successful association |
| Associated to target | The OS completed target association | Working Internet access |
| Null SSID/BSSID | Identity is unconfirmed; inspect state and permissions | A definite disconnection or incorrect password |
| Monitor capability query succeeds | Capture activation may be attempted | Valid target authentication material will be received |
| Synthetic offline sample matches | The compute path handles that sample | A real network password was verified |

Switching networks or channels on one adapter may interrupt its previous association. Multiple BSSIDs do not imply multiple wireless adapters. Hardware, drivers and the OS determine concurrency and channel support. Remote recovery depends on an independently verified wired or other management path.

## Official references

- [NetworkManager and D-Bus](https://networkmanager.dev/docs/api/latest/NetworkManager.html) describe system management; the [nmcli manual](https://networkmanager.pages.freedesktop.org/NetworkManager/NetworkManager/nmcli.html) defines scan, profile, permission and wait behavior.
- [CoreWLAN](https://developer.apple.com/documentation/corewlan/cwinterface) exposes state, scanning and association; [Apple's location-authorization guidance](https://developer.apple.com/forums/thread/732431) explains SSID access requirements.
- [CoreWLAN channel changes](https://developer.apple.com/documentation/corewlan/cwinterface/setwlanchannel%28_%3A%29) require disassociation; [libpcap monitor queries](https://www.tcpdump.org/manpages/pcap_can_set_rfmon.3pcap.html) distinguish unsupported modes from permission errors.

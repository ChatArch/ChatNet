# Python APIs

The CLI is a thin adapter over reusable functions. Direct callers receive structured results without parsing terminal prose or placing passphrases in subprocess arguments.

## Normal Wi-Fi management

The following functions live in `chatnet.wifi_manage` and are also exported from `chatnet`:

| Function | Main arguments | Behavior |
| --- | --- | --- |
| `wifi_capabilities()` | None | Describe backend, dependencies and limitations without changing networking |
| `list_wifi_interfaces()` | None | Return an `interfaces` list |
| `wifi_status(interface=None)` | Optional interface | Read association state |
| `scan_wifi(interface=None, *, ssid=None)` | Optional exact name | Request a system scan and return `networks` |
| `list_wifi_profiles(interface=None)` | Optional interface | Return `profiles` metadata without passwords |
| `connect_wifi(interface=None, *, ssid=None, profile=None, password=None, bssid=None, timeout=30, open_network=False)` | One target and optional controlled credentials | Connect and recheck; never try a candidate list |
| `disconnect_wifi(interface, *, timeout=15)` | Required wireless interface | Disconnect while retaining saved profiles |

```python
from chatnet.wifi_manage import wifi_capabilities, list_wifi_interfaces, wifi_status
from chatnet.wifi_common import WifiError

capabilities = wifi_capabilities()
if capabilities["available"]:
    try:
        interfaces = list_wifi_interfaces()["interfaces"]
        if len(interfaces) == 1:
            state = wifi_status(interfaces[0]["interface"])
    except WifiError as error:
        print(error.code)
```

Functions return dictionaries with backend-specific state fields. Do not assume macOS always exposes network identity. Classify failures using `WifiError.code`. Python callers must inspect connection `status`: a returned `association_unverified` is not automatically a Python exception, while the CLI maps it to exit 2. An existing association does not revalidate `password`.

The `password` parameter accepts a known credential held in controlled caller memory. Never log arguments or raw system-command output. A saved `profile` cannot be combined with a new passphrase, BSSID or open-network flag. See [platform behavior](wifi-management.md) for persistence semantics.

The CLI includes bounded interruption cleanup. Library calls do not replace host signal handlers; Python callers own their host lifecycle.

## Separate observation and offline APIs

| Module and function | Purpose |
| --- | --- |
| `chatnet.wifi_audit.build_candidates` | Prepare bounded candidates from local words and SSID rules |
| `chatnet.wifi_audit.verify_candidates` | Verify existing hc22000 within limits; secrets remain in private files |
| `chatnet.wifi_capture.observe_supervised` | Public reception API with parent-process supervision |
| `chatnet.wifi_radio.radio_operation` | macOS status and channel operations with explicit disassociation consent |

`observe` is the low-level cooperative receiver. Use `observe_supervised` for native-blocking supervision and cleanup. These APIs do not automatically convert PCAP or restore association. See [observation and offline verification](wifi.md) for limits.

## Existing generic APIs

`chatnet.scanner`, `chatnet.link_check`, `chatnet.service_urls`, `chatnet.portal` and the proxy modules retain scan, link/service, URL, session and proxy helpers. `chatnet.recovery` and `chatnet.recovery_state` provide guarded recovery and persistent events; see [offline network recovery](recovery.md).

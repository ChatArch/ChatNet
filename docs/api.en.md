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

## TP-Link routers { #tplogin }

`TPLogin()` reads the [ChatEnv TPLink configuration](tplogin.md). This example reads WAN status and previews a mapping. Replace the sample rule name and address before running it.

```python
from chatnet import TPLogin

router = TPLogin()
wan_ip = router.get_wan_status()["ipaddr"]
preview = router.update_virtual_server(
    name="redirect_1",
    src_port_start=8443,
    src_port_end=None,
    dest_ip="192.0.2.30",
    dest_port=443,
    dry_run=True,
)
if preview["changed"]:
    print(preview["before"], preview["after"])
```

| Method | Behavior |
| --- | --- |
| `get_device_info()` | Read selected device information |
| `get_wan_status()` | Return a dictionary with `ipaddr` and the same selected fields as `wan --json` |
| `list_virtual_servers()` | List normalized rules and their `name` values |
| `add_virtual_server(src_port_start, src_port_end, dest_ip, dest_port, proto="all")` | Add a mapping |
| `delete_virtual_server(name)` | Delete the specified mapping |
| `update_virtual_server(name, src_port_start, src_port_end, dest_ip, dest_port, proto=None, *, dry_run=False)` | Preview or update one mapping in place |

For one port, pass `src_port_end=None`. On update, `proto=None` preserves the existing protocol. The result dictionary contains the original rule in `before` and the proposed rule in `after`. The `changed` flag indicates a difference and `dry_run` identifies a preview. Only a difference with `dry_run=False` triggers a write and verification.

Invalid arguments and mapping conflicts raise `ValueError`. Catch `chatnet.TPLoginError` for router communication errors, missing WAN addresses or failed verification. If the outcome of a write is unclear, read the rules again.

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

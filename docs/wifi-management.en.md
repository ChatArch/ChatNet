# Wi-Fi management

Manage one known network through the operating system. Normal management neither downloads wordlists nor tries password lists, starts captures or invokes Hashcat.

| Task | Command | Result and side effects |
| --- | --- | --- |
| Inspect the backend | `wifi capabilities` | Tools, devices and limitations; no network changes |
| List wireless interfaces | `wifi interfaces` | Wired interfaces are not treated as Wi-Fi |
| Read association state | `wifi status` | OS state, not an Internet test |
| Discover networks | `wifi scan` | Requests a system scan; may transmit probes |
| List saved profiles | `wifi profiles` | Metadata only, never saved passwords |
| Connect one target | `wifi connect` | May replace association, then checks the target |
| Disconnect an interface | `wifi disconnect` | Explicit interface required; saved profiles retained |

## Parameters and defaults

| Parameter | Commands | Contract |
| --- | --- | --- |
| `--interface` | status / scan / profiles / connect | Auto-selection only when exactly one wireless interface exists |
| `--interface` | disconnect | Required; wired interfaces are not changed |
| `--ssid` | scan | Optional exact-name filter |
| `--ssid` / `--profile` | connect | Exactly one target; SSIDs are limited to 32 UTF-8 bytes without control characters |
| `--bssid` | connect | Optional exact AP for an SSID connection, not profile activation |
| `--password-stdin` | connect | One passphrase line; incompatible with profile or open |
| `--open` | connect | Explicit unencrypted network, without a passphrase |
| `--timeout` | connect / disconnect | Defaults 30 / 15 seconds; range 1–120 seconds |
| `-i` / `-I` | connect | Force / disable interaction; passphrases use hidden input |

Automatic prompting follows ChatStyle and `CHATARCH_AUTO_PROMPT`. Machine callers should use `-I` so missing credentials fail instead of waiting for input. The backend applies protocol-specific validation; a valid passphrase format alone does not prove protocol compatibility.

Management accepts a known password of 1–1024 UTF-8 bytes without control characters, then lets the backend validate the authentication type. WPA2-PSK requires an 8–63-byte passphrase or a 64-digit hexadecimal PSK; SAE can use shorter passwords. These rules differ from the WPA2 length limits for [offline candidates](wifi.md).

## Platform behavior

### macOS

The backend uses system CoreWLAN. Its first helper build requires an installed Swift compiler and stores the cache under private ChatArch state. Missing tools produce a dependency error rather than an automatic download.

`--profile` selects a saved SSID name and asks the normal system connection path to reuse credentials. It does not extract keychain secrets. Existing enterprise activation depends on system configuration and permissions; ChatNet creates no enterprise authentication or certificate policy. New SSID connections support a known Personal passphrase or an explicitly open network.

Location authorization may hide SSID/BSSID. If CoreWLAN completes a request but the target identity cannot be confirmed, the result is `association_unverified` with `target_identity_verified=false` and actual null fields. The CLI exits 2 rather than claiming a verified connection. ChatNet does not explicitly write keychain entries; it cannot guarantee the operating system's own persistence behavior.

A disconnect can likewise return `disassociation_unverified` and CLI exit 2; this is not a confirmed disconnection. The macOS operation deadline marks the start of termination, with additional process-cleanup grace. Requests already accepted by the OS may not be cancelled, so recheck state after a timeout.

### Linux

Requires a running NetworkManager, `nmcli` and an available managed wireless interface. Saved profiles accept names or UUIDs; ambiguous names require a unique UUID. New networks must be visible in a scan and support explicit open, WPA2-PSK or SAE. Enterprise connections only activate an existing profile without changing certificate validation.

New profiles use `save no`, `autoconnect no` and a `not-saved` secret policy and exist only in the current system session. Passphrases reach `nmcli` through an anonymous memory file descriptor, requiring Linux memfd and `/proc/self/fd`. They do not enter argv, environment variables or disk files. Existing profiles are never edited or deleted. Conflicting new-secret policy reports `secret_policy_conflict`.

Activation is followed by interface-state and target profile/SSID/BSSID checks. A mismatch raises `verification_failed`. An existing target connection may return `already_connected`, with `password_verification_performed=false`; this does not validate a newly supplied passphrase. OS activation may continue after a tool timeout, so recheck status rather than automatically restarting NetworkManager.

On Linux, `--timeout` is the activation budget. Metadata operations share a timeout-plus-15-second total budget; failure cleanup removes only the temporary profile created by this operation, with up to 10 additional seconds of grace. The option is not a strict wall-clock limit for every path and cannot cancel all work already delegated to the system service.

## Success, uncertainty and errors

| Result | Meaning |
| --- | --- |
| `connected` | Backend completion and target association confirmed; Internet access remains separate |
| `already_connected` | Already on the target; no proof of reauthentication with the supplied passphrase |
| `association_unverified` | Target identity remains unconfirmed after the system request; CLI exits 2 |
| Backend, permission or timeout error | Nonzero exit; these are not all incorrect-password errors |
| `capabilities.available=false` | Capability reporting succeeded, but the environment cannot perform the operations |

Restore an earlier connection using a confirmed saved profile. Returning to a channel, closing a capture or ending a process does not replace association readback. See [capabilities](capabilities.md) for dependencies and [Python APIs](api.md) for reusable calls.

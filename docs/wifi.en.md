# Wi-Fi observation and offline verification

Use [Wi-Fi management](wifi-management.md) for normal inspection, scanning and connections. These optional operations run independently and are never invoked implicitly by a connection.

| Task | Entry | Required inputs |
| --- | --- | --- |
| Prepare bounded candidates | `wifi candidates` | Authorized names and an existing local wordlist |
| Receive scoped traffic | `wifi observe` | Wireless interface, target names and a finite budget |
| Inspect or retune the local radio | `wifi radio` | macOS interface; retuning needs explicit disassociation consent |
| Verify existing records | `wifi verify` | Valid hc22000, candidates, exact SSID/BSSID and Hashcat |

`observe` produces PCAP, while `verify` accepts existing hc22000; no automatic conversion entrypoint is implemented. Announcements, target discovery and structural checks do not establish usable authentication material. Renaming a PCAP file does not make it suitable for verification.

## Candidates and material

`chatnet wifi candidates --ssid LAB-EXAMPLE --wordlist words.txt --limit 5000`
combines name variants with a local wordlist, deduplicates and retains 8–63 UTF-8 byte
passphrases. Repeat `--ssid` for up to 16 targets; each target is capped at 10,000 candidates.
No wordlist downloading or online authentication is performed.

`chatnet wifi verify` requires an executable Hashcat, existing hashes, candidates and
an exact `--ssid`/`--bssid` scope. It accepts nine-field `WPA*01` PMKID and `WPA*02`
EAPOL records only; mixed targets and unsupported types are rejected before launch.
Files are capped at 2 MiB, hash records at 1024, and unique verification candidates at 10,000.
Structural validation does not establish provenance or recoverability.

## Compute limits and results

`--runtime` defaults to 30 seconds and is capped at 120. `wall_limit_seconds` reports
the runtime-plus-30 deadline for starting termination of a still-running process.
TERM/KILL and reaping have additional cleanup grace. Timeout termination targets
only the new process group.
`--device` defaults to one backend device, ID 1. `--backend auto|cuda|opencl` selects
the API. Potfiles, restore and internal logfiles are disabled; force, benchmarks and
obsolete manual tuning are not used. Hashcat exit 1 is reported as `exhausted`, not
as a backend failure; partial matches remain in the private output file. ChatNet exits 0
for normal `matched` and `exhausted` results, so CLI exit status alone does not prove a match.

Default state is `$CHATARCH_HOME/state/chatnet/wifi/`, falling back to
`~/.chatarch/state/chatnet/wifi/`. Directories are 0700 and files 0600. Verification
uses a unique run directory containing private input copies, logs and matches.
JSON contains status, counts and paths, never passwords. Explicit output/state
directories receive the same permission restrictions.

## Observation and restoration boundaries

`wifi observe` is independent of offline verification and does not actively
disconnect clients. Its duration is 1–180 seconds and its file bound is
24–16,777,216 bytes, including the pcap header. Duration defaults to 120 seconds;
packet count defaults to and is capped at 100,000, and the default byte limit is 16,777,216.
The public entrypoint calls
`observe_supervised`, whose parent waits for duration plus 15 seconds before
terminating its own worker process group. This covers native activation/close
blocking. `--monitor` may interrupt the local interface. Normal completion, timeout and interruption of `observe` never
automatically reconnect the original network or restore radio association.
`wifi radio status` reads the
local radio. `wifi radio channel --channel 6 --allow-disassociate` permits breaking
this interface's existing association, selects an OS-supported channel and does
not promise automatic restoration or join any network. Check `cleanup_complete` and
read wireless status separately. See [Python APIs](api.md) for reusable entrypoints.

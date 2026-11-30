# Wi-Fi offline candidates and verification

`chatnet wifi candidates --ssid LAB-EXAMPLE --wordlist words.txt --limit 5000`
combines name variants with a local wordlist, deduplicates and retains 8–63 UTF-8 byte
passphrases. Repeat `--ssid` for up to 16 targets; each target is capped at 10,000 candidates.
No wordlist downloading or online authentication is performed.

`chatnet wifi verify` requires an executable Hashcat, existing hashes, candidates and
an exact `--ssid`/`--bssid` scope. It accepts nine-field `WPA*01` PMKID and `WPA*02`
EAPOL records only; mixed targets and unsupported types are rejected before launch.
Files are capped at 2 MiB, hash records at 1024, and unique verification candidates at 10,000.
Structural validation does not establish provenance or recoverability.

`--runtime` defaults to 30 seconds and is capped at 120. `wall_limit_seconds` reports
the runtime-plus-30 deadline for starting termination of a still-running process.
TERM/KILL and reaping have additional cleanup grace. Timeout termination targets
only the new process group.
`--device` defaults to one backend device, ID 1. `--backend auto|cuda|opencl` selects
the API. Potfiles, restore and internal logfiles are disabled; force, benchmarks and
obsolete manual tuning are not used. Hashcat exit 1 is reported as `exhausted`, not
as a backend failure; partial matches remain in the private output file.

Default state is `$CHATARCH_HOME/state/chatnet/wifi/`, falling back to
`~/.chatarch/state/chatnet/wifi/`. Directories are 0700 and files 0600. Verification
uses a unique run directory containing private input copies, logs and matches.
JSON contains status, counts and paths, never passwords. Explicit output/state
directories receive the same permission restrictions.

`wifi observe` is independent of offline verification and does not actively
disconnect clients. Its duration is 1–180 seconds and its file bound is
24–16,777,216 bytes, including the pcap header. The public entrypoint calls
`observe_supervised`, whose parent waits for duration plus 15 seconds before
terminating its own worker process group. This covers native activation/close
blocking; the low-level `observe` only supplies a cooperative budget for internal
use and stub tests. Normal completion, timeout and interruption of `observe` never
automatically reconnect the original network or restore radio association.
`wifi radio status` reads the
local radio. `wifi radio channel --channel 6 --allow-disassociate` permits breaking
this interface's existing association, selects an OS-supported channel and does
not promise automatic restoration or join any network.

# Technical design

The stdlib curses UI and argparse CLI share a strict byte decoder, SQLite store,
tracker and simulation engine. Heavy web/GIS frameworks are omitted.

## Receive flow

Independent asyncio tasks supervise Wi-Fi and BLE with exponential reconnect
backoff (1–30 s), feeding a 256-entry queue. Overload increments a drop counter.
Wi-Fi uses receive-only AF_PACKET on an existing monitor, or an automatic
lease on an idle USB radio. The lease refuses wlan0, associated radios and
global-address radios, temporarily releases NetworkManager ownership, creates
rridmon, sets its configured channel, then removes/restores it on exit. USB
disappearance is distinguished from a restoration failure on existing hardware.
Discovery repeats on receiver failure/replug. Setup runs in a worker, with
cancellation shielded until setup finishes so cleanup cannot race the worker. NAN service descriptors are
parsed from received public action frames; native Wi-Fi Aware participation is
not required for this monitor-based method.

BLE uses Linux raw HCI events and a strict command whitelist implemented by its
only callers: LE Read Local Supported Features, Set [Extended] Scan Parameters,
Set [Extended] Scan Enable. All scan_type fields are zero (passive). No code
exists to advertise RID, establish connections or send Wi-Fi packets. BlueZ
D-Bus supplies controller Powered/Discovering state; a busy controller is refused.
The app restores Powered only when it changed it and disables its own scan on
exit. A selected Bluetooth software rfkill block is temporarily lifted on scan start
and restored on stop; hardware blocks are refused. Wi-Fi blocks are untouched. SIGINT/SIGTERM end the session and drain the
bounded queue; sockets close and Bluetooth scan state is restored. SIGKILL and
power failure cannot execute cleanup; state restoration after those events is
not guaranteed.

## Decoder and trust

25-byte common ASTM F3411 / EN 4709-002 layout: Basic ID, Location, Auth pages,
Self ID, System and Operator ID. Packs are strictly bounded to 1–9 messages and
must contain complete 25-byte entries and a supported uniform protocol version.
Coordinates, length boundaries, unsupported types and structural auth lengths
are checked. Reserved fields and every normative requirement have not been
certified; passing the decoder is not proof of standards compliance.

Telemetry is claimed broadcast content, always `position_verified=false` and
`authentication=unverified` or `present-unverified`. Unknown speed/height/time
sentinels are preserved as null. Auth page presence is not signature verification.
Synthetic events carry `synthetic=true` through every normalized save/replay path.
Raw external captures inherently lack trustworthy origin metadata; external
files and the normalized flag itself cannot establish authenticity.

## Tracking and history

Tracks are keyed by synthetic/observed domain + transport + radio address.
Cross-radio deduplication by serial is deliberately avoided: serial IDs are
untrusted and merging them would hide collisions. The configured cap is 512
radio tracks, not a confirmed count of aircraft. A single physical aircraft
using several radios can occupy several tracks. Duplicate-ID results are
candidates requiring analysis, not an automatic attack verdict.

Blake2s payload dedup uses a 2-second window, source namespace and bounded LRU
cache (12 × track cap). Duplicate packets refresh last-seen. Tracks expire after
60 seconds by a monotonic clock. Histories use wall-clock reception timestamps
and a session ID. Offline replay uses a separate tracker and logical timeline.
History stores decoded message JSON, original bytes and source evidence; SQLite
WAL and 64-event commits bound write amplification, with an idle flush.

Identification rules index kind/value. Serial-prefix lookup enumerates prefixes;
ranges require equal-length ASCII alphanumeric IDs and compatible numeric forms.
All candidates remain present. Manufacturer/model filters use correlated JSON
candidate queries, preventing an ambiguous event from silently becoming a
single identified model. OUI matching rejects multicast/local addresses and
never returns a model. Historical FAA declaration acceptance is not present-day
regulatory verification. 24-bit OUI only; /28 and /36 allocations are not
silently truncated and are not supported by this schema.

## Laboratory

Finite deterministic synthetic scenarios never touch radio transports. The
simulator provides static, random-walk, speed-limited waypoint and FXZC keyboard
manual movement, multi-aircraft labels and normalized four-transport events.
Fuzzing and capacity benchmarks invoke the local decoder only. Protocol,
format-only identity and telemetry-jump checks are separate from trust decisions.
CPBS imports only upstream memory-only session/encoding/framing, with retained
MIT notices. Native BBS04 authority code is neither substituted nor simulated
as secure authentication.

## Package and data boundaries

Application source, seeded rule data, licenses, tests, documentation and launcher
entries are packaged. Cloned upstream repositories and SSH keys are excluded.
Program data stays in the running user's state directory or ROOT_RID_HOME.
No network access occurs during ordinary startup, lookup, scanning, replay or
simulation. Only an explicit database update downloads a bounded HTTPS snapshot.

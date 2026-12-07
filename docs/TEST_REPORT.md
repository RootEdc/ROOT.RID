# Test report

Date: 2026-12-07. Exact physical results are retained in `evidence/`.

## Automated checks

- Baseline 1.0.0: 46 unittest cases pass on macOS Python 3.13.15 and physical Cardputer Debian
  ARM64 Python 3.13.5. Coverage: decoder kinds/strict pack boundaries/sentinels,
  malformed/random input, NAN optional attributes, radiotap alignment, BLE HCI
  report parsing, passive scan parameter invariant, SQLite candidates/backups/
  coherent filters/retention/export, provenance, source-aware dedup/TTL/caps,
  deterministic scenario modes, metadata validation, interface protection and
  failure restoration, staged installation/update/uninstallation and .deb
  directory structure.
- Independent C check: 500 randomized Basic+Location packs agree for latitude,
  longitude, horizontal speed, height and heading with pinned OpenDroneID C.
  This covers selected fields, not every normative message/transport rule.
- Offline seeded mutation run: 20,000 payload mutations, no uncaught exceptions;
  12,101 structural rejections and 7,899 decodable mutations. Acceptance does
  not mean semantic validity or authenticity.
- PTY TUI checks navigate modules and exit cleanly at 40x10, 53x14, 20x6, 10x3.
  These validate actual curses startup and clipping; user subsequently confirmed the physical green menu and keyboard navigation.
  Navigation was then updated to F/X/Z/C as requested, with conflicting actions
  remapped and horizontal scrolling added.

## Physical performance

- Decoder benchmark: 50,000 two-message packs (100,000 messages) in 3.341 s,
  14,967 packs/s, 3.306 CPU seconds, peak process RSS 26,552 KiB (about 25.9 MiB).
  Includes Python application imports; does not measure RF receiver capacity.
- 60.37 s synthetic queue/history stress: 34,560 offered receptions, 23,040
  accepted (46,080 decoded messages), 11,520 intentionally dropped on bounded
  overload, 22,912 track evictions. Track cap held at 128 and cache at 600.
  RSS grew from 24.1 to 27.5 MiB. SQLite integrity_check returned ok. This
  deliberately saturated roughly one CPU core (59.73 CPU s); normal idle
  scanner usage is measured separately.

## Physical radio checks

- BLE initial rfkill block surfaced a power error. After temporary unblock,
  Bleak passive mode required BlueZ experimental API. Replaced the default
  path with direct passive HCI; no service configuration was changed.
- 12 s direct HCI check: 62 BLE meta reports, no RID payloads. Controller
  explicitly reports no Extended Advertising or LE Coded PHY.
- First 30 s USB Host smoke: monitor creation/up/deletion succeeds; Wi-Fi and
  BLE sockets start concurrently; 15 BLE reports, no RID messages. Channel
  setting failed EBUSY because the managed USB interface remained owned by
  NetworkManager. Added reversible idle-USB ownership lease, with independent
  cleanup/protected-interface tests, before the final integration run.
- Bluetooth's initial soft block was restored after the hardware tests.

## Packaging defects found and corrected

1. Initial .deb omitted explicit parent directory entries. Native dpkg rejected
   extraction; builder now writes deterministic directory entries. Regression
   checks verify directory order/type.
2. Installed test suite needed packaging resources used by source-install tests.
   Those resources are now included, and installed tests pass.
3. Reproducible mtime=0 combined with same-size edits allowed Python to load old
   timestamp bytecode. Package postinst now forcibly compiles checked-hash
   bytecode; source installer clears generated caches before update.
4. Non-root SSH PATH omitted iw even though /usr/sbin/iw existed. Diagnostics
   resolve system sbin paths and global wrapper exports them explicitly.

## Remaining validation

Real Remote ID broadcast interoperability, a live extended-BLE controller,
multi-hour endurance and broad channel coverage remain unverified. These are not reported as completed tests.

Final automatic USB receive test: 935 Wi-Fi frames and 166 BLE reports over
61.18 seconds, with 1.42 CPU seconds. USB was physically switched back before
final cleanup, causing device-disappearance errors; this motivated explicit
unplug status and repeated USB discovery. Late-arrival and setup-cancellation
lifecycle regression tests now pass. No genuine RID payload was received.

Additional independent boundary review found and fixed wire sentinel handling:
unknown direction is EW=1/direction=181 (361 degrees decoded), vertical speed
unknown is raw 126 (63 m/s decoded), and raw horizontal 255 is valid 63.75 m/s
when the multiplier bit is zero. The simulator now writes the correct unknown
vertical speed and preserves the 63.75 boundary. Reference-generated C sentinel
fixtures and explicit boundary regressions supplement the randomized checks.
Native dpkg remove/reinstall preserved the root history checksum and all other
launcher entry checksums; dpkg -V returned clean. Explicit HTTPS FAA update on
the target imported 4359 unique records (4366 input rows, duplicates collapsed)
and created a backup. macOS testing needed SSL_CERT_FILE=/etc/ssl/cert.pem for
its Python trust store; TLS validation was never disabled.

## Five-minute physical BLE stability test

`evidence/root-rid-ble-endurance.json`: completed in 300.98 seconds; 840 real
BLE advertising reports, zero queue drops, no RID payloads. RSS stabilized at
31.7 MiB (28.9 MiB before lazy imports/controller initialization). Total CPU time
2.46 seconds, about 0.82% of one core over the interval. SQLite integrity_check
returned ok. Initial Bluetooth soft block restored; wlan0 remains managed on its
original SSID/channel/IP. This is a finite stability check, not an overnight
endurance or actual Remote ID interoperability certification.

## 1.0.1 simulator and scanner follow-up

The prior general menu smoke test did not cover meaningful simulator operation
on a tiny viewport. New tests render a 40x10 screen and verify that status,
position and height/speed are visible before help; ticks preserve scroll;
interval/step limits, save, preview and error recovery work. A separate script
runs the actual curses input loop and checks F/X/Z/C movement, start/pause/resume,
JSON save, PCAP preview without advancing time, help scrolling and decoded
synthetic-only SQLite history. This complete workflow passed on the Cardputer.

New Bluetooth tests verify selected-index-only unblock/restore, unchanged
already-unblocked controllers, hardware-block refusal, protection against a
reused rfkill index belonging to Wi-Fi, transient BlueZ transition handling and
non-retry of permission errors. Total automated case count: 60.

On-device 1.0.1 results: complete 40x10 simulator workflow passed, generating
8 decoded synthetic history records. Scanner started from a software-blocked
Bluetooth controller without external unblock commands, received 66 LE reports
in 12 seconds and restored rfkill to a byte-identical before/after listing.
Wi-Fi correctly reported `ADB mode: USB-SW right for Wi-Fi`; USB-A is physically
disconnected in that mode. New evidence is in `root-rid-101-*` files.

## 1/5/10/20 simulator presets

The N chooser fits a 40x10 terminal and uses F/X/Z/C, Enter apply and Esc cancel.
It preserves current configurations, creates unique IDs for added aircraft and
starts a paused scenario after applying. Cancel restores the prior running state.
The real Cardputer curses workflow selected and ran all four presets, saved a
scenario, checked all manual directions, paused/resumed, and persisted 152
decoded synthetic-only history records. New evidence: `root-rid-101-counts.json`.
Three further regression cases bring the suite to 63 passing cases on Mac and
the target. The last package integrity verification was clean.

## 1.0.2 scanner readability

Eight new tests bring the suite to 71 passing cases on Mac and Cardputer. They
cover two visible 40x10 cards before diagnostics, stable selection across packet
LRU reordering, paging/full identifier details, expired selected observations,
stopping without discarding results, fresh restart, ADB empty-state help,
non-ambiguous model hints alongside OUI evidence and narrow-card RSSI/age fields.

`scripts/scanner_smoke.py` drove the real curses event loop on the target using
20 explicitly synthetic signals in a temporary state directory. It verified
two result cards, F/X selection, Enter/C details, scroll/pan, return, paging and
the separate receiver status page. No live receiver was started. This is a
presentation/navigation check, not new real-RID RF interoperability evidence.
Output: `evidence/root-rid-102-scanner-ui.json`. dpkg integrity was clean.

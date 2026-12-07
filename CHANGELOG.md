# Changelog

## 1.0.2 — 2026-12-07

- Replaced verbose scanner output with selected two-line signal cards, stable
  paging, model/RSSI/radio/age summaries and a separate full-details view.
- F/X select, Enter/C details, S start/stop, V status and Esc return; stopped
  results stay visible until the next scan. Technical counters no longer push
  detections off the screen.
- Explicit unknown/ambiguous model labels and manufacturer-only OUI scope;
  expired details never silently switch to another signal.

## 1.0.1 — 2026-12-07

- Added an N selector for exactly 1, 5, 10 or 20 simulated drones, with
  FXZC navigation, Enter apply and Esc cancel; settings and unique IDs preserved.
- Fixed simulator display on 40x10 terminals: state/position appear before help,
  with visible RUN/PAUSED/DONE, tick and packet counters. Scrolling survives ticks.
- Fixed S save shortcut collision, preview advancing the flight, ignored step/
  interval limits and unhandled simulator-step errors. Added direct manual-mode
  selection with 4 and a separate ? help page.
- Starting BLE reception temporarily unblocks only its selected controller and
  restores the prior software block on stop; never changes Wi-Fi rfkill.
- Scanner explains USB ADB mode and shows Wi-Fi/BLE frame counts first.
- Added real curses simulator workflow and Bluetooth restoration regression tests.
- Closed SQLite backup/import handles explicitly.

## 1.0.0 — 2026-12-07

- Initial ROOT.RID offline research toolkit and passive Linux receive paths.
- Strict common OpenDroneID message decoder and independent C cross-check.
- SQLite candidates, provenance, backups, history filters, exports and retention.
- Four-transport normalized lab scenarios, manual TUI control and PCAP replay.
- Protocol/anomaly analysis, local fuzzing/benchmark and CPBS session experiments.
- Adaptive green/black curses TUI, Cardputer launcher entry and .deb packaging.
- Fixed Debian tar directory entries, installed regression-test resources and
  stale Python bytecode after equal-size updates with reproducible timestamps.
- Replaced experimental BlueZ passive monitor dependency with direct passive HCI.
- Hardware-specific limitations and unverified RF paths documented explicitly.

- Updated navigation to F/X/Z/C on request; moved conflicting module actions
  and added horizontal scrolling. Physical original TUI confirmed by user.
- Corrected wire unknown direction/vertical-speed and 63.75 m/s speed boundary
  against C-generated fixtures. Added USB late-arrival/cancellation lifecycle
  tests, automatic idle-USB monitor lease, and bounded metadata validation.

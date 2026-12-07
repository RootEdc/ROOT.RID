# ROOT.RID status — 1.0.2

Author: root.edc. Public source snapshot: 2026-12-07.

Implemented: passive Wi-Fi/BLE receive paths, common OpenDroneID decoder,
SQLite identification/history, offline simulator with 1/5/10/20 presets,
security lab, PCAP tools, adaptive curses TUI and .deb packaging.

Validation: 71 passing regression cases on macOS and CardputerZero; real curses
workflows at 40x10; 500 randomized location packs plus sentinel/boundary fixtures
cross-checked with the pinned OpenDroneID C reference; finite queue/database
stress and a five-minute passive BLE check. See docs/TEST_REPORT.md.

Known limits: no genuine RID transmitter received during validation; built-in
BLE lacks Extended Advertising/Coded PHY; fixed-channel Wi-Fi only; full CPBS
BBS04 enrollment/authority verification absent; no standards certification.

Raw host diagnostics, private connection details, access keys and earlier local
builds are excluded from this public snapshot. The package is rebuilt from
this public source. Attribution and upstream licenses are retained.

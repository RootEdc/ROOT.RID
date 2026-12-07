# ROOT.RID 1.0.2

First public source release of root.edc's CardputerZero Remote ID research toolkit.

- Passive Wi-Fi/BLE receive backends with bounded queues and SQLite history.
- Compact scanner cards, stable selection, full details and receiver status.
- Offline 1/5/10/20-drone simulator with FXZC controls and JSON scenarios.
- Protocol lab, decoder fuzzing/benchmarks, duplicate-ID and telemetry checks.
- Local PCAP/PCAPNG replay, filtering and JSON/CSV exports.
- 4,359 FAA-derived serial rules and 19 selected IEEE radio-vendor OUIs.
- CPBS Ed25519 session experiments, retained third-party notices and MIT license.
- English README, synthetic rendered UI previews and technical docs.

71 regression cases and physical Cardputer finite/backend tests are documented.
A real RID transmitter has not yet been received during validation. Built-in
BLE Extended/Coded is unavailable, Wi-Fi channel hopping is absent and full
BBS04/authority CPBS verification is not implemented. No RF transmit path exists.

The package was rebuilt from the public source snapshot, excluding private keys,
raw host diagnostic dumps and local connection details. Verify it with SHA256SUMS.

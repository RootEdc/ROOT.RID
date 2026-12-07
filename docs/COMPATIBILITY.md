# Hardware and feature compatibility

Validated on this physical CardputerZero on 2026-12-07. Non-identifying test
summaries are in `evidence/`. Raw host, process and network dumps are excluded
from this public source release. A command missing from non-root PATH was
fixed by resolving `/usr/sbin` and `/sbin` without changing the user shell.

## Device

| Component | Evidence and result |
|---|---|
| OS | Debian GNU/Linux 13 trixie, reported DEBIAN_VERSION_FULL 13.7 |
| Kernel | 6.18.39+rpt-rpi-v8 aarch64; left unchanged |
| CPU | Raspberry Pi CM0 platform; ARM64 userland; Python 3.13.5 |
| RAM | 352 MiB visible to Linux, about 140 MiB available at initial inspection |
| Disk | 29 GiB root filesystem, 22 GiB available initially |
| Display | `/sys/class/graphics/fb0/virtual_size`: 320,170 |
| Keyboard | tca8418c, /dev/input/event3, keyboard handler |
| Launcher | `/usr/share/APPLaunch/bin/M5CardputerZero-APPLaunch`; desktop entry directory discovered and integrated |
| Wi-Fi internal | brcmfmac BCM43439, wlan0; managed/P2P/AP, no monitor advertised; left unchanged |
| Wi-Fi USB | TP-Link Archer T2U Nano, 2357:011e, Realtek RTL8811AU; wlan1 with rtw88_8821au/rtw88_8821a/rtw88_usb |
| USB monitor | Supported by installed driver; temporary rridmon creation/up/deletion succeeded |
| Bluetooth | hci0 UART, BCM4343A2 firmware; initial soft rfkill blocked and powered down |
| BLE features | LE feature bytes ff40010c00000000; extended advertising=false, LE Coded PHY=false |
| Access | SSH through local ADB forwarding verified; configure your own account/key and network access |

## Functional matrix

| Feature | Implementation | Test status / limitation |
|---|---|---|
| Wi-Fi Beacon Remote ID | Passive AF_PACKET + vendor IE decoder | Synthetic raw beacon tests pass; monitor socket starts on physical dongle; real RID signal not received |
| Wi-Fi NAN Remote ID | Passive NAN service attribute parser | Valid, optional-field and truncated fixtures pass; real NAN RID transmitter needed |
| BLE Legacy | Direct passive HCI scanning; temporary selected-controller soft unblock/restoration | Physical controller receives advertising reports; no RID advertisement encountered |
| BLE Extended / Coded | HCI feature gating and extended report parser | Offline fixtures pass; this built-in controller lacks both features, requires another controller |
| Concurrent Wi-Fi/BLE | Independent tasks and bounded queue | Both receivers started on device during first USB test; final auto-setup test: 935 Wi-Fi frames, 166 BLE reports |
| USB automatic monitor | Idle USB-only lease, NetworkManager/link state restoration | Safety and failure-cleanup tests pass; physical receive test: 935 Wi-Fi frames; unplug status/recovery checks added |
| Channel selection | Configurable fixed channel, default 6 | First manual coexistence attempt returned EBUSY; corrected with idle-USB ownership lease and physical frame reception; no channel hopping |
| Basic/Location/Auth/Self/System/Operator/Pack | Common ASTM F3411 / EN 4709-002 layout | Fixed, malformed, randomized and OpenDroneID-C cross-checks; no certification of full standards compliance |
| Identification | 4359 FAA exact/range rules + 19 selected IEEE OUIs | Indexed SQLite tests; prefix/custom rules supported; FAA dataset historical, all matches unverified |
| Multiple candidates | Keep source/confidence and all candidates | Ambiguous models not promoted to a single confirmed model; filters match a coherent candidate |
| Duplicate handling / expiry | Source-aware LRU, monotonic TTL, cap | Tested dedup, eviction, stale cleanup, synthetic separation and collision candidates |
| Offline simulation | Static/random/waypoint/manual, WASD, multiple IDs, JSON | 1/5/10/20 presets and full curses keyboard workflow verified on target; deterministic fixtures; no RF emission; model is a label, not a manufacturer signature |
| Security laboratory | Protocol, format validation, telemetry anomalies, collisions, fuzz/benchmark | Local tests pass; no takeover, jamming or RF flood/injection |
| CPBS | Upstream Ed25519 session/framing tests + heartbeat inspection | Correct-key/wrong-key/tamper/session-binding tests pass; full BBS04 authority/group verification absent |
| PCAP/PCAPNG | Streaming 105/127/147/187/201, EPB, HCI legacy/extended | Round trips, truncation/bounds, raw frames and independent HCI fixtures pass; fragmented extended reports skipped |
| PCAP live capture | Receive-only Wi-Fi frames | Requires monitor interface; no live raw HCI PCAP writer; normalized filtering available |
| History/export/retention | Sessions, candidate filters, JSON/CSV, delete guard | SQLite integrity, exports, filters, retention and deletion tests pass |
| TUI | Curses, English, selected scanner cards and separate details/status, adaptive clipping/scroll | PTY tests at 40x10, 53x14, 20x6 and 10x3 on both platforms; complete simulator keyboard workflow verified at 40x10; user confirmed readable green menu and physical keyboard; FXZC mapping updated |
| Install / update | Source manifest and architecture-independent .deb | Native dpkg install/update; staged install/uninstall and collision tests; native remove/reinstall verified history and other launcher entries unchanged |

## Constraints requiring explicit future work

- A genuine known Remote ID transmitter/recording is needed for end-to-end
  Beacon, NAN and BLE RID reception verification, RSSI/channel comparison and
  real multi-aircraft dedup validation. No real aircraft position is confirmed.
- BLE Extended cannot be enabled in software on this controller. A compatible
  Bluetooth controller is required for live extended advertising reception.
- Wi-Fi scanning currently stays on one channel. Channel-hopping performance
  and broad-band coverage have not been implemented or measured.
- Full CPBS group enrollment, BBS04 verification, trusted authority opening,
  HSM integration and revocation need the native stack and trusted keys.
- CPBS Ed25519 sessions do not authenticate a real-world aircraft by themselves.
- Remote ID authentication pages are parsed, not cryptographically verified by
  a standards-complete trust store. Model confidence is heuristic, not a probability.
- Scenario synthesis currently produces Basic ID and Location; other message
  types are decoded and fuzzed but not all generated by the scenario engine.
- A five-minute BLE check passed (840 reports, zero drops, stable 31.7 MiB RSS).
  No overnight soak, prolonged hardware unplug/replug campaign or controlled
  RF interoperability campaign has been run. A 60-second synthetic queue/SQLite
  test is a load smoke test, not long-term endurance certification.
- Physical USB Host and ADB modes are mutually exclusive on this hardware.
- Kernel and wlan0 configuration were not changed; existing apps were retained.

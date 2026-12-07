<p align="center"><img src="docs/assets/hero.png" alt="ROOT.RID — CardputerZero Remote ID research toolkit" width="100%"></p>

# ROOT.RID

**A pocket-sized Drone Remote ID research toolkit for the Linux-based M5Stack CardputerZero.**

Passive Wi-Fi/BLE reception, readable signal cards, an offline drone simulator, protocol testing and local SQLite history — in a keyboard-only terminal interface.

**v1.0.2 · Python 3.9+ · MIT · 71 regression tests · Offline-first**

[Download .deb](https://github.com/RootEdc/ROOT.RID/releases/tag/v1.0.2) · [Installation](docs/INSTALL.md) · [Hardware compatibility](docs/COMPATIBILITY.md) · [Test report](docs/TEST_REPORT.md)

## What it can do

| Module | Capabilities |
|---|---|
| **SCANNER** | Receive Wi-Fi Beacon/NAN and BLE RID payloads; compact signal cards; RSSI, radio/channel, identification candidates and last-seen age; full details; deduplication, expiry and bounded queues. |
| **SIMULATOR** | Select **1, 5, 10 or 20 drones** in the TUI; static, random, waypoint or manual movement; configurable height/speed; JSON scenarios; local message and PCAP previews. |
| **SECURITY LAB** | Offline malformed-message fuzzing, decoder benchmarks, protocol/auth-page analysis, format-only identity checks, duplicate-ID candidates and telemetry-jump detection. CPBS session-signature experiments. |
| **PCAP TOOLS** | Read PCAP/PCAPNG; decode and replay locally; filter RID data; JSON/CSV export; passive raw Wi-Fi capture on a monitor interface. |
| **DRONE DATABASE** | **4,359 FAA-derived exact/range rules + 19 selected IEEE OUI records**; prefix/custom rules; all matching candidates, source dates and confidence; backup before explicit updates. |
| **HISTORY / SETTINGS** | Local SQLite sessions and detections, manufacturer/model/radio filters, retention, exports, interface selection and read-only hardware diagnostics. |

**Trust model:** broadcast telemetry and database matches remain **unverified**. A matching serial, MAC allocation or syntactically valid packet does not authenticate a physical aircraft. Signal count is a count of radio observations, not confirmed aircraft.

## Interface

<table>
<tr><td width="50%"><img src="docs/assets/scanner.png" alt="Scanner cards using synthetic LAB data"></td><td width="50%"><img src="docs/assets/simulator.png" alt="Offline simulator with 20 local aircraft"></td></tr>
<tr><td><strong>Readable scanner cards</strong><br>Two results per 40×10 page, stable selection and separate details/status screens.</td><td><strong>Local simulation</strong><br>1/5/10/20 presets, visible state and progress, manual movement and saved scenarios.</td></tr>
</table>

These are **rendered previews from the actual TUI code using synthetic data on a development host**. They are not device photographs or live RID captures. The displayed RAM value belongs to the artwork-rendering process; device measurements are in the test report.

### Keyboard controls

| Context | Keys |
|---|---|
| Navigation | **F** up · **X** down · **Z** left · **C** right · **Enter** select · **Esc** back · **Q** exit |
| Scanner | **F/X** select a signal · **Enter/C** details · **S** start/stop · **V** receiver status · **?** help |
| Simulator | **Enter** run/pause · **N** choose count · **M** cycle mode · **4** manual mode · **F/X/Z/C** move north/south/west/east |
| Scenario tools | **S** save JSON · **L** load · **P** save local preview PCAP · **+/-** height · **[ / ]** speed |
| Security lab | **U** fuzz · **B** benchmark · **I** protocol analysis · **D** duplicate IDs · **T** telemetry analysis · **K** CPBS sessions |

Stopping the scanner keeps its last results visible. Starting a new scan opens a fresh session. The simulator stays local: it does not transmit Remote ID or feed synthetic aircraft into the live radio scanner.

## Install on Debian / CardputerZero

Download `root-rid_1.0.2_all.deb` and `SHA256SUMS` from [the release](https://github.com/RootEdc/ROOT.RID/releases/tag/v1.0.2), then:

```sh
sha256sum --check SHA256SUMS
sudo apt-get install --no-install-recommends python3-dbus-fast python3-nacl bluez iw usbutils
sudo dpkg -i root-rid_1.0.2_all.deb
root-rid --version
root-rid
```

The M5Stack launcher entry opens ROOT.RID in its terminal. Raw HCI/AF_PACKET reception needs root or suitable Linux permissions; the Cardputer launcher entry uses the device's existing passwordless sudo facility. No sudoers policy is installed by this project.

Run the offline tools directly from source:

```sh
git clone https://github.com/RootEdc/ROOT.RID.git
cd ROOT.RID
python3 main.py
```

Source installation, removal, updates and state-directory behavior: [INSTALL.md](docs/INSTALL.md).

### A few CLI examples

```sh
root-rid scenario --output scenario.json
root-rid simulate --scenario scenario.json --output lab.pcap
root-rid pcap replay --input lab.pcap
root-rid pcap export --input lab.pcap --format csv --output telemetry.csv
root-rid lab fuzz --iterations 20000
root-rid lab benchmark --iterations 50000
root-rid lab cpbs
root-rid database lookup 1788520001
root-rid database update
root-rid history export --format json --output history.json
sudo root-rid scan --seconds 30
```

Lookups, replay, simulation and analysis work offline. `database update` is an explicit HTTPS download of the upstream published snapshot, with a backup and transactional import; it is not live FAA revalidation.

## Hardware and verified scope

| Component | Validated setup |
|---|---|
| Target | M5Stack CardputerZero / Raspberry Pi CM0; Debian 13 ARM64; Python 3.13.5 |
| Display / input | 320×170 display; physical keyboard; adaptive curses layout |
| USB Wi-Fi | TP-Link Archer T2U Nano, RTL8811AU (`2357:011e`), existing `rtw88_8821au` driver; temporary monitor reception verified |
| Built-in Bluetooth | Passive legacy advertising reports received; controller reports no Extended Advertising or LE Coded PHY |
| Memory / CPU | Five-minute BLE check: 31.7 MiB stable RSS, 2.46 CPU seconds across 300.98 seconds; see report for scope |

**USB-SW matters:** left = ADB on the right-side USB-C port and the internal USB hub disconnected. Right = Host mode, enabling the USB-A dongle and disconnecting ADB. Run locally or use reachable network SSH when the dongle is active. [M5Stack USB documentation](https://docs.m5stack.com/en/CardputerZero).

The scanner protects `wlan0` and refuses connected/global-address USB radios. Its idle-USB monitor lease saves/restores NetworkManager ownership and link state. BLE startup temporarily lifts only the selected controller's software block and restores it on stop. Kernel configuration is not changed.

## Validation and current limits

- **71 regression cases** passed on macOS and the physical CardputerZero. Real curses workflows exercise the scanner and simulator at 40×10; additional terminal sizes are tested.
- **500 randomized location packs** plus C-generated sentinel/boundary fixtures were checked against pinned OpenDroneID C. This does not certify every standard requirement.
- A physical concurrent check received **935 Wi-Fi frames and 166 BLE reports**. A five-minute BLE check received **840 reports**. These were radio/backend checks — **no genuine Remote ID transmitter was received during validation**.
- Wi-Fi currently uses a **fixed channel**; channel hopping is not implemented. Beacon/NAN RID interoperability still needs a known real transmitter/capture.
- Built-in BLE **Extended Advertising/Coded PHY is unavailable**. Extended capture parsing has offline tests; live reception needs suitable hardware.
- CPBS includes real upstream **Ed25519 session/framing tests**, not full BBS04 enrollment, trusted-Core verification, authority opening or revocation.
- The scenario engine currently synthesizes **Basic ID and Location**. Other message types are decoded/analyzed but are not all generated by the scenario engine.
- FAA rule data is a **historical 2025 snapshot**. Dataset age, evidence source and uncertainty are retained; current declaration acceptance is not established.
- Extended HCI fragments are skipped; obsolete/simple PCAPNG blocks and timestamp offsets are unsupported. No raw live HCI-to-PCAP writer or overnight endurance certification is provided.

Full evidence and limitations: [TEST_REPORT.md](docs/TEST_REPORT.md), [COMPATIBILITY.md](docs/COMPATIBILITY.md).

## Architecture

![ROOT.RID local processing flow](docs/assets/architecture.svg)

Both radio reception and local lab inputs use the same decoder/tracker. Simulation and replay have no radio-transmit path. SQLite stores candidate evidence, session history and exports. [Technical design](docs/ARCHITECTURE.md).

## Development

```sh
python3 -m pip install 'PyNaCl>=1.5,<2'
python3 -m unittest discover -s tests -v
python3 scripts/scanner_smoke.py
python3 scripts/simulator_smoke.py
python3 scripts/tui_smoke.py
python3 scripts/build_deb.py
```

Preview artwork can be regenerated with `python3 -m pip install Pillow` and `python3 scripts/render_gallery.py`. Pillow is a development-only graphics dependency; the application does not load it.

## Credits and license

Created by **root.edc**. Original ROOT.RID code is **MIT licensed**.

The project retains attribution for reused MIT NAN parsing, MIT FAA lookup data and the MIT CPBS session/framing subset. OpenDroneID C was used as an Apache-2.0 reference check. Proprietary `droneid-go` binaries, unlicensed i-infra data, upstream radio spoofing/attack tools and DRONEmapper code/data are not included.

[LICENSE](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md) · [Pinned upstream audit](docs/UPSTREAM.md) · [Changelog](CHANGELOG.md)

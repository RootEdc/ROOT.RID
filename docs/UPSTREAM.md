# Upstream audit

Reviewed 2026-12-07. Git clones are analysis inputs, excluded from the package.

| Repository | Pinned commit | Last commit (UTC offset retained) | License / dependencies |
|---|---|---|---|
| [RemoteIDReceiver](https://github.com/cyber-defence-campus/RemoteIDReceiver.git) | `8389e23ead5080a886883a3faae0d36fc20b7d5f` | 2026-10-04T21:36:37+02:00 | MIT; FastAPI/scapy/numpy/scipy + web frontend |
| [drone-rid](https://github.com/i-infra/drone-rid.git) | `4cf8aa50a84ddd3b065512fb066e3eaf2141180b` | 2026-10-12T16:27:39-04:00 | No root license found; Python build tools and public dataset |
| [droneRemoteIDSpoofer](https://github.com/cyber-defence-campus/droneRemoteIDSpoofer.git) | `61fa6348e3a276cde313060e51ae57fad85b3405` | 2026-11-15T21:42:31+01:00 | MIT; scapy for radio; CPBS native groupsig + PyNaCl |
| [droneid-go](https://github.com/alphafox02/droneid-go.git) | `4804168e7e06c793ebd8aeffa9eeda03ac8a9e5a` | 2026-11-21T23:14:20-05:00 | Proprietary noncommercial binaries; source unavailable, redistribution prohibited |
| [dump3411](https://github.com/ifnull/dump3411.git) | `c558b33de5da4566256b12c57122e2f2fa69d1c5` | 2026-10-12T22:32:17-05:00 | MIT; Python >=3.10, Bleak; optional MQTT |
| [faa-rid-lookup](https://github.com/jlrjr/faa-rid-lookup.git) | `5d641f30b75550872ffa2162dcb09ab5a6d2469d` | 2026-09-04T08:30:57-04:00 | MIT; Python requests for API fallback; SQLite offline |
| [opendroneid-core-c](https://github.com/opendroneid/opendroneid-core-c.git) | `9af94af4f55e90636ddf6499ee20db629622e6f3` | 2026-11-28T16:41:45+02:00 | Apache-2.0; C compiler/CMake |

## DRONEmapper

The requested Gitea URL is available in the browser. Git clone failed twice
with truncated HTTP responses (HTTP/2 and HTTP/1.1). Web review covered the
[project](https://git.churchofmalware.org/ek0mssavi0r/DRONEmapper),
[license](https://git.churchofmalware.org/ek0mssavi0r/DRONEmapper/src/branch/main/LICENSE)
and [data reuse/schema notes](https://git.churchofmalware.org/ek0mssavi0r/DRONEmapper/src/branch/main/public/downloads/data/README.md).
Main page showed commit `079d176c1c`, 2026-11-29. Website code is AGPL-3.0-or-later;
Android GPL-2.0-only; third-party data keeps separate terms. The site references
Python 3.10+ and a Node/worker/frontend stack. Full code/dependency audit could
not be completed from a failed clone, and no files were redistributed.

The data schema correctly distinguishes bounded full CTA serial rules from
loose prefixes, and preserves /28 and /36 MAC allocations. ROOT.RID does not
silently import those into its simpler 24-bit OUI table. IEEE MA-L factual
allocations are sourced separately, and no DRONEmapper derived compilation is
bundled. The project is broader than a RID serial database.

## Reuse decisions

- Use MIT NAN parsing adaptation and MIT FAA accepted RID rule snapshot.
- Reuse the MIT CPBS in-memory Ed25519/framing subset with original notices.
- Use Apache-2.0 OpenDroneID C as independent decoder comparison; keep license.
- Avoid importing radio transmitters or executing upstream attack/evaluation scripts.
- Do not package unavailable Go source or restricted proprietary binaries.
- Do not redistribute i-infra data until reuse terms are established.
- Repository recency is not evidence that a protocol implementation is correct,
  a binary supports this CPU, or a dataset is fresh. FAA sync metadata is from
  November 2025 despite the repository commit occurring in September 2026.

## Spoofer feature mapping

| Upstream feature group | ROOT.RID equivalent / status |
|---|---|
| Single/multi aircraft; static/random/path/manual; WASD; model/serial/configurable kinematics | Deterministic local Engine + JSON scenarios + manual curses control |
| Wi-Fi beacon/BLE legacy/BLE extended/NAN injection; Android NAN bridge | Normalized synthetic transport records only; no RF transmit or bridge |
| Live message construction/preview; counters | 25-byte Basic/Location generation, bounded packs, raw preview and decoder tests; other message types decode but are not all synthesized by the scenario engine |
| Scenario JSON / timing | Finite steps/interval/seed and load/save; upstream JSON schema is not accepted without conversion |
| Capture/replay and NAN restart/service-change scenarios | Local PCAP/PCAPNG replay; explicit namespace and collision analysis; no on-air replay |
| Multi-transport swarm stress/capacity | Local queue churn/eviction and decoder benchmark; no receiver/network flooding |
| Protocol mutation fuzzer | Seeded bounded in-memory fuzzing |
| Identity/checksum solver | Format validation only; no intercepted-identity brute force |
| Session takeover/predictive trajectory spoofing/CTS suppression/jamming | Synthetic duplicate-ID and position-jump detection; no interference counterpart |
| CPBS sessions/auth/pages | Real upstream Ed25519 session/framing lab and heartbeat inspection |
| CPBS group manager/enrollment/opening/HSM/authority service | Not implemented: native BBS04 stack/trusted keys absent; no claim of equivalent group security |
| ESP32 firmware / Nordic sniffers / RF airtime evaluation | Not bundled; Linux receive paths and local measurements only |

Source code inspected: primary README, CONFIG, package metadata, attacks README,
CPBS framing/session/groupsig/verifier, message layouts; dump3411 NAN/beacon/BLE
parsers; OpenDroneID packed structs and encode/decode functions; FAA SQLite
schema and lookup logic. Dependencies were read, not installed wholesale.

# Third-party notices

ROOT.RID original code: root.edc, MIT, 2026.

- `scanner/nan.py` adapts passive attribute parsing from Daniel Smith / ifnull,
  dump3411 (MIT), pinned in `upstream/manifest.json`. License retained in licenses/.
- `vendor/cpbs/` contains the unmodified upstream CPBS session, ODID encoding and
  framing subset, except import namespace changed from `cpbs` to `vendor.cpbs`.
  Cyber-Defence Campus, MIT, 2023; pinned droneRemoteIDSpoofer commit in manifest.
  No upstream radio transmitters, takeover, brute force, jamming or RF fuzzers shipped.
- `data/identification.json` derives accepted Remote ID records from
  John Roberts / jlrjr/faa-rid-lookup `drone_serials.db`, MIT, 2025.
  4,359 exact/range rules; source database synchronized in November 2025 and
  contains older FAA declarations. Repository modification date is not data freshness.
  Each rule retains source, declaration update date and confidence. These are
  model candidates, never proof of authenticity or current FAA acceptance.
- OpenDroneID C (Intel Corporation and contributors), Apache-2.0, used as an
  independent development cross-check. Source is not included in the .deb.
  Wire-layout references also informed `decoder/astm.py`. License retained.
- i-infra/drone-rid inspected but not redistributed: no root license found.
- droneid-go inspected but excluded: proprietary binaries, redistribution prohibited.
- DRONEmapper reviewed on its Gitea website: AGPL-3.0-or-later code, third-party
  data keeps separate terms. No code/data from this project bundled.

Full upstream URLs, commits and review date: `upstream/manifest.json` and docs/UPSTREAM.md.
Optional runtime dependencies (Debian packages) retain their own licenses.

`data/oui.json`: 19 selected manufacturer allocation facts from the public IEEE
Registration Authority MA-L registry, fetched 2026-12-07 from
https://standards-oui.ieee.org/oui/oui.csv, SHA-256 of source CSV:
`2ee1d3208432f662d69a083d741ddfbb8f3cdc88d557870bd8fca13d114c7486`.
OUI matches identify radio registrants only, not aircraft models. Locally
administered and multicast addresses are excluded. This is a selected factual
subset, not a complete IEEE registry or a certification of IEEE endorsement.

# Changelog

## Unreleased

- Add offline Cisco OSPFv2 Router-LSA import with per-area process selection,
  reciprocal adjacency and directional metric validation, cut-link/router
  audit, and Drawbridge DOT / draw.io map generation.
- Export JSON/CSV findings and generate resilience input and HTML results only
  when the snapshot has no known model blockers. Mark absent MPLS observations
  as not assessed.

- Add self-contained interactive HTML Failure Lab and offline topology visualisation.
- Add branded README, rendered CLI result images and fictional demo report.
- Test HTML payload integrity and safe embedding of router identifiers.

## 0.1.0 — 2026-12-22

- Initial offline, vendor-neutral CLI for logical point-to-point IGP topologies.
- Local link- and node-protecting LFA feasibility with ECMP case counting.
- Post-convergence link and node failure reachability, route simulation,
  per-endpoint LDP-IGP sync and BFD review, CSV and JSON reports.
- Synthetic example, automated tests, limits and contribution documentation.

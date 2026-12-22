<p align="center">
  <img src="banner.jpg" alt="MPLS Resilience Toolkit — Built in Zambia, open source. Cyberpunk cat network engineer." width="100%">
</p>

# MPLS Resilience Toolkit

<p>
  <a href="LICENSE"><img alt="MIT licensed" src="https://img.shields.io/badge/license-MIT-52e0b6?style=flat-square"></a>
  <img alt="Python 3.9+" src="https://img.shields.io/badge/Python-3.9%2B-79b8ff?style=flat-square">
  <img alt="Runtime dependencies: zero" src="https://img.shields.io/badge/runtime%20dependencies-0-52e0b6?style=flat-square">
  <a href="https://github.com/neoian1277/mpls-resilience-toolkit/releases"><img alt="Alpha releases" src="https://img.shields.io/badge/status-alpha-ffc56e?style=flat-square"></a>
</p>

[Quick start](#quick-start) · [Failure Lab](#failure-lab) · [Input format](#input-format) · [Contributing](#contributing)

**Understand where your IGP fast-reroute protection ends — before an outage reveals it.**

A small, vendor-neutral, offline Python tool for ISP and enterprise network
engineers. Model single-area point-to-point IGP adjacencies, identify candidate
local loop-free alternate (LFA) next hops, distinguish link from node protection,
simulate convergence after a link or router failure, and review supplied MPLS
endpoint LDP-IGP synchronization and BFD state.

Built from scratch with synthetic examples. No production network data,
credentials, proprietary code or device connections are required.

## Quick start

Requires Python 3.9+; no third-party runtime dependencies.

```sh
git clone https://github.com/neoian1277/mpls-resilience-toolkit.git
cd mpls-resilience-toolkit
python3 mpls_resilience.py audit example_topology.json
```

### Example audit

![Rendered CLI output showing 73.33% link protection, 50% node protection and 10 endpoint findings in a fictional six-router network](cli-audit.png)

*Visual rendering of the actual CLI output from the bundled synthetic topology, not live network metrics.*

Export detailed results:

```sh
python3 mpls_resilience.py audit example_topology.json --format json --output report.json
python3 mpls_resilience.py audit example_topology.json --format csv --output cases.csv
```

Simulate a single failure and display one deterministic shortest path:

```sh
python3 mpls_resilience.py path example_topology.json --source CORE-A --destination PE-EAST --fail-link CORE-A CORE-B
python3 mpls_resilience.py path example_topology.json --source CORE-A --destination PE-EAST --fail-node CORE-B
```

The path command exits 2 when the destination is unreachable, 1 for invalid input,
and 0 otherwise. Audit exits 1 for invalid input/output errors and 0 on success;
it does not use protection coverage as a pass/fail threshold.

### Failure simulation

![Rendered actual path command output: CORE-A reaches PE-EAST through PE-SOUTH after the CORE-A to CORE-B link fails, metric 25](cli-failure.png)

*Actual post-convergence path command output, rendered for readability.*

## Failure Lab

Turn your audit into a self-contained interactive HTML dashboard. No web server,
installation of frontend libraries, or internet access is needed.

```sh
python3 mpls_resilience.py audit example_topology.json --format html --output resilience-report.html
```

Open `resilience-report.html` in Chrome, Firefox, Safari or another modern browser.
You can also download [the generated fictional example report](failure-lab.html)
and open it locally. GitHub displays HTML source rather than running the dashboard.

- See link and node LFA coverage, active adjacencies, and endpoint observations.
- Pick a source, destination and primary next hop; switch between link and
  node failure to see eligible local alternates directly on the topology.
- Compare pre-failure metric with modelled post-convergence reachability.
- Inspect the endpoint findings table without uploading topology data anywhere.

The dashboard uses the same Python analysis results as the CLI. Topology layouts
are simplified; on large graphs router labels are omitted to reduce clutter.
The output embeds the supplied topology, so do not share real-network reports
without sanitisation and authorisation.

## Input format

Supply a JSON document with a unique list of router identifiers and a list of
point-to-point **logical** links. Example (fictional):

```json
{
  "routers": ["CORE-A", "CORE-B", "PE-1"],
  "links": [
    {
      "a": "CORE-A", "b": "CORE-B", "cost": 10, "mpls": true,
      "a_status": {"ldp_sync": "enabled", "bfd": "up"},
      "b_status": {"ldp_sync": "unknown", "bfd": "disabled"}
    },
    {"a": "CORE-A", "b": "PE-1", "cost_ab": 15, "cost_ba": 25, "mpls": true},
    {"a": "CORE-B", "b": "PE-1", "cost": 10, "up": false}
  ]
}
```

| Field | Meaning |
|---|---|
| `routers` | Unique router IDs; 2–500 entries. |
| `a`, `b` | Endpoints of one bidirectional point-to-point logical adjacency. |
| `cost` | Positive integer IGP cost in both directions, or supply both `cost_ab` and `cost_ba` instead. |
| `up` | Include the adjacency in the active SPF graph; defaults to true. |
| `mpls` | Mark adjacency as an MPLS transit candidate for endpoint checks; defaults to false. |
| `a_status`, `b_status` | Optional per-endpoint LDP-sync status (`enabled`, `disabled`, `unknown`) and BFD state (`up`, `down`, `disabled`, `unknown`). Missing observations remain unknown. |

At most 2,000 logical links are accepted. Parallel links between the same routers
are rejected rather than silently collapsing independent failure domains.
Topology input is intentionally offline: collect and sanitise the required
observations with tools and permissions appropriate to your environment.

## Reading the results

A case is a **reachable ordered source/destination pair and one primary next
hop**. An ECMP route therefore has one case per primary next hop. The failed
link is the bidirectional adjacency from that source to that primary neighbor.
For the link-protection calculation, another eligible neighbor is tested
against the strict RFC 5286 loop-free condition using pre-failure distances.
For node protection, an alternate must also pass the strict node-protection
condition. Cases where the primary neighbor is the destination are excluded
from node-failure coverage because that destination itself cannot survive.

A successful post-failure SPF calculation means the destination is still
reachable **after convergence**. It does not prove that a local alternate
exists, that an MPLS label stack is installed, or that the platform has FRR
enabled. Null metrics in JSON denote unreachable/not applicable; the
`node_failure_eligible` flag distinguishes those node cases.

The endpoint audit is separate from the topology calculation. It reports
missing/unknown observations separately from observed nonpreferred states.
A configured-down link may legitimately report BFD down; findings are prompts
for review, not automatic faults or configuration changes. IP/IGP reachability
includes all active logical links regardless of their MPLS audit flag.

## Scope and limitations

- Models one link-state domain with positive metrics and point-to-point links.
  Does not model broadcast pseudonodes, multi-area OSPF, inter-level IS-IS,
  policy routing, SRLGs, ECMP hashing, capacity, convergence timing or label
  propagation. Physical bundle members are not tracked.
- Local LFA estimates do **not** include remote LFA (RFC 7490), TI-LFA, RSVP-TE,
  vendor configuration validation, forwarding-table hardware limitations,
  or LDP label availability. These are planned areas of investigation.
- No router logins, SNMP polling or configuration writes occur. This tool is
  not a replacement for lab validation, vendor documentation, controlled
  production testing or actual operational telemetry.

## Tests

```sh
python3 -m unittest -v
```

The suite uses deterministic fictional fixtures and randomly generated small
topologies; it verifies strict loop-free inequalities, node/link failure
distinctions, ECMP denominators, asymmetric costs, unreachable routes,
input validation and endpoint audit handling.

## Standards and further reading

- [RFC 5286 — Basic Specification for IP Fast Reroute: Loop-Free Alternates](https://www.rfc-editor.org/rfc/rfc5286.html), especially sections 1 and 3.
- [RFC 5443 — LDP IGP Synchronization](https://www.rfc-editor.org/rfc/rfc5443.html).
- [RFC 5880 — Bidirectional Forwarding Detection](https://www.rfc-editor.org/rfc/rfc5880.html).

## Contributing

Engineers working on ISP and enterprise networks are welcome to propose
improvements, particularly topology adapters, realistic synthetic scenarios
and independent verification of coverage algorithms. See [CONTRIBUTING.md](CONTRIBUTING.md).

Developed in Zambia by Ian Finch as an independent, vendor-neutral tool.
MIT licensed. The repository banner is AI-generated original artwork.

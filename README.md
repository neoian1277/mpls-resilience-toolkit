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

[Quick start](#quick-start) · [OSPF discovery](#ospf-discovery) · [Failure Lab](#failure-lab) · [Input format](#input-format) · [Contributing](#contributing)

**Understand where your IGP fast-reroute protection ends — before an outage reveals it.**

A small, vendor-neutral, offline Python tool for ISP and enterprise network
engineers. Model single-area point-to-point IGP adjacencies, identify candidate
local loop-free alternate (LFA) next hops, distinguish link from node protection,
simulate convergence after a link or router failure, and review supplied MPLS
endpoint LDP-IGP synchronization and BFD state.

Built from scratch with synthetic examples. No production network data,
credentials, proprietary code or device connections are required.

## OSPF discovery

Turn an OSPFv2 Router-LSA database into a cost-aware logical topology — then
audit it and open the results in **Drawbridge** or **draw.io**.

![Fictional six-router OSPF example showing directional IGP costs, asymmetric metrics and the cut link and cut router identified by the analysis](ospf-example-map.png)

*Curated map of the actual synthetic import results; this is not an editor
screenshot or a physical network diagram.*

### Try the bundled fictional network

```sh
python3 mpls_resilience.py ospf ospf-example.txt \
  --names ospf-example-names.json \
  --neighbors 192.0.2.1=ospf-example-neighbors.txt \
  --output-dir private/ospf-demo
```

The example includes six routers, seven reciprocal links, asymmetric outbound
metrics, and one cut link and cut router. A neighbor capture adds observed
interface names and adjacency states. Output:

| File | Purpose |
|---|---|
| `ospf-audit.json` | Router IDs, directional advertisements, confirmed adjacencies, findings and optional neighbor evidence |
| `ospf-links.csv` | Both outbound costs, raw link-data fields and observed interface names/states |
| `ospf-findings.csv` | Review items and model blockers |
| `ospf-neighbors.csv` | Neighbor observations, when supplied |
| `ospf-topology.dot` | Drawbridge import: router icons, captions with directional metrics and observed port labels |
| `ospf-topology.drawio` | Editable diagram, compatible with draw.io and intended for Drawbridge |
| `topology.json` / `resilience-report.json` / `resilience-report.html` | Protection calculation and interactive Failure Lab, generated only if the captured graph has no known blockers |

Explore the generated examples: [Drawbridge DOT](ospf-example.dot) ·
[draw.io XML](ospf-example.drawio) · [audit JSON](ospf-example-audit.json) ·
[HTML report (download and open locally)](ospf-example-report.html).

### Collect your own snapshot (read only)

On a router with a converged database in the desired area, capture the entire
unpaginated detailed Router-LSA output. Do not collect configs or credentials.

| Platform | Router-LSA database | Optional neighbor evidence |
|---|---|---|
| Cisco IOS / IOS XE | `show ip ospf database router` | `show ip ospf neighbor` |
| Cisco IOS XR | `show ospf database router` | `show ospf neighbor` |

The database describes the area, not just the collector's immediate neighbors.
Use one complete, consistent snapshot per process/area. Never concatenate
captures from different devices or moments in time. The summary-only database
table does not include per-direction link costs and is not accepted.

Save the output outside source control, e.g. `private/area0-lsdb.txt`. An optional
names JSON object maps router IDs to unique hostnames; without it IDs remain as
labels. Optional neighbor captures must be collected from the specified local
router and encompass **only the selected process/area** in the same time window.
Repeat `--neighbors RID=FILE` for each observed router. The importer does not
infer state for an unobserved neighbor or assume a non-FULL state is a fault.

```sh
python3 mpls_resilience.py ospf private/area0-lsdb.txt \
  --process 100 --area 0 \
  --names private/router-names.json \
  --output-dir private/ospf-output
```

If only one process/area is present, omit the selectors. The command requires
a new output directory and will not overwrite a previous report. Exit 0 means
no known model blockers (review findings may still exist), 1 means input/output
error, and 2 means audit/diagrams written but resilience report withheld.

### Open in Drawbridge or draw.io

- **Drawbridge:** open Import, paste the DOT file contents and inspect the
  importer preview. DOT captions preserve outbound costs; routing/layout arrows
  do not imply one-way OSPF forwarding. The installed editor may also open the
  generated `.drawio` file.
- **draw.io:** open the generated `.drawio` file directly. The layout is
  deterministic and intentionally simple. Rearrange dense maps in the editor;
  links and cost labels stay editable.
- **Drawbridge CLI** (on a supported local desktop installation):

```sh
/Applications/Drawbridge.app/Contents/MacOS/Drawbridge \
  --import private/ospf-output/ospf-topology.dot \
  --export private/ospf-output/drawbridge-map.drawio
```

Use your local editor, not a hosted import service, for confidential topology.
The DOT profile is based on the [Drawbridge DOT reference](https://drawbridge.fortiknight.com/docs/dot-reference/).
Output is standard DOT and uncompressed mxfile XML. Editor round-trip and
visual rendering still require validation in the user's installed editor.

### What the importer audits

- Type-1 Router LSAs, advertised router IDs, point-to-point adjacencies,
  raw link data and the **outbound metric in both directions**.
- Asymmetric cost is flagged for review, not automatically treated as a fault.
- MaxAge, missing reciprocal links, duplicate LSAs, truncated records,
  unsupported transit/virtual links, and parallel adjacencies which cannot be
  safely paired block resilience estimates instead of producing false coverage.
- Isolated/disconnected routers, cut links and cut routers in the captured model.
- Optional observed neighbor state and interface labels; mismatched evidence is
  flagged for review without rewriting the LSDB metrics.

This first adapter models **one OSPFv2 process and one point-to-point area**.
Broadcast/NBMA pseudonodes, multi-area SPF, virtual links, parallel logical
adjacencies, OSPFv3, route/prefix advertisement reachability, link capacity,
actual MPLS transport and forwarding hardware state are not inferred. Stub
prefixes are not router-router edges. A snapshot with no known blockers is
not proof that the capture is exhaustive or current.

The MPLS endpoint checks are **not assessed** from OSPF alone. The next
optional component is an explicitly invoked, read-only jump-server collector
for consistent OSPF, interface, LDP-sync and BFD observations. No live
SSH/SNMP polling or configuration writes are included in this version.

References:
[Cisco IOS XE Router-LSA command reference](https://www.cisco.com/c/en/us/td/docs/switches/lan/catalyst9200/software/release/17-13/command_reference/b_1713_9200_cr/ip_routing_commands.html)
and [Cisco IOS XR OSPF commands](https://www.cisco.com/c/en/us/td/docs/iosxr/ncs5500/routing/b-ncs5500-routing-cli-reference/b-ncs5500-routing-cli-reference_chapter_010.html).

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

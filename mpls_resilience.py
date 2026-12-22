"""Offline analysis of point-to-point IP/MPLS IGP topologies."""
import argparse
import csv
import heapq
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Tuple

VERSION = "0.1.0"
INF = math.inf
MAX_ROUTERS = 500
MAX_LINKS = 2000

class TopologyError(ValueError):
    """Invalid or unsupported topology input."""

@dataclass(frozen=True)
class Endpoint:
    ldp_sync: str = "unknown"
    bfd: str = "unknown"

@dataclass(frozen=True)
class Link:
    a: str
    b: str
    cost_ab: int
    cost_ba: int
    up: bool
    mpls: bool
    a_status: Endpoint
    b_status: Endpoint

    @property
    def key(self):
        return frozenset((self.a, self.b))

def _enum(value, valid, label):
    if not isinstance(value, str) or value not in valid:
        raise TopologyError(f"{label} must be one of {', '.join(sorted(valid))}")
    return value

def _bool(value, label):
    if not isinstance(value, bool):
        raise TopologyError(f"{label} must be true or false")
    return value

def _cost(value, label):
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 16777215:
        raise TopologyError(f"{label} must be an integer between 1 and 16777215")
    return value

def _endpoint(value, label):
    if not isinstance(value, dict):
        raise TopologyError(f"{label} must be an object")
    if set(value) - {"ldp_sync", "bfd"}:
        raise TopologyError(f"{label} has unsupported fields")
    return Endpoint(
        _enum(value.get("ldp_sync", "unknown"), {"enabled", "disabled", "unknown"}, label + ".ldp_sync"),
        _enum(value.get("bfd", "unknown"), {"up", "down", "disabled", "unknown"}, label + ".bfd"),
    )

@dataclass
class Topology:
    routers: Tuple[str, ...]
    links: Tuple[Link, ...]

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict) or set(data) - {"routers", "links"}:
            raise TopologyError("Topology must contain only routers and links")
        raw_routers = data.get("routers")
        raw_links = data.get("links")
        if not isinstance(raw_routers, list) or not 2 <= len(raw_routers) <= MAX_ROUTERS:
            raise TopologyError(f"Provide between 2 and {MAX_ROUTERS} routers")
        if any(not isinstance(r, str) or not r.strip() or len(r) > 128 or any(ord(c) < 32 for c in r) for r in raw_routers):
            raise TopologyError("Router IDs must be non-empty strings of at most 128 characters without control characters")
        if len(raw_routers) != len(set(raw_routers)):
            raise TopologyError("Router IDs must be unique")
        if not isinstance(raw_links, list) or len(raw_links) > MAX_LINKS:
            raise TopologyError(f"links must be an array of at most {MAX_LINKS} entries")
        routers = tuple(sorted(raw_routers))
        router_set = set(routers)
        links = []
        seen = set()
        for i, entry in enumerate(raw_links):
            label = f"links[{i}]"
            allowed = {"a", "b", "cost", "cost_ab", "cost_ba", "up", "mpls", "a_status", "b_status"}
            if not isinstance(entry, dict) or set(entry) - allowed:
                raise TopologyError(f"{label} contains unsupported fields")
            a, b = entry.get("a"), entry.get("b")
            if not isinstance(a, str) or not isinstance(b, str) or a == b or a not in router_set or b not in router_set:
                raise TopologyError(f"{label} must connect two distinct declared routers")
            key = frozenset((a, b))
            if key in seen:
                raise TopologyError(f"{label}: parallel links are not supported; model a single logical adjacency")
            seen.add(key)
            if "cost" in entry:
                if "cost_ab" in entry or "cost_ba" in entry:
                    raise TopologyError(f"{label}: use cost OR cost_ab and cost_ba")
                cost_ab = cost_ba = _cost(entry["cost"], label + ".cost")
            else:
                cost_ab = _cost(entry.get("cost_ab"), label + ".cost_ab")
                cost_ba = _cost(entry.get("cost_ba"), label + ".cost_ba")
            links.append(Link(a, b, cost_ab, cost_ba,
                              _bool(entry.get("up", True), label + ".up"),
                              _bool(entry.get("mpls", False), label + ".mpls"),
                              _endpoint(entry.get("a_status", {}), label + ".a_status"),
                              _endpoint(entry.get("b_status", {}), label + ".b_status")))
        return cls(routers, tuple(links))

    def graph(self, failed_link=None, failed_node=None):
        adjacency = {r: {} for r in self.routers if r != failed_node}
        for link in self.links:
            if not link.up or link.key == failed_link or failed_node in link.key:
                continue
            adjacency[link.a][link.b] = link.cost_ab
            adjacency[link.b][link.a] = link.cost_ba
        return adjacency

def shortest_paths(graph, source):
    """Directed Dijkstra, with deterministic path witnesses."""
    if source not in graph:
        return {}, {}
    d = {r: INF for r in graph}
    d[source] = 0
    prev = {}
    pending = [(0, source)]
    while pending:
        cost, router = heapq.heappop(pending)
        if cost != d[router]:
            continue
        for neighbor, weight in sorted(graph[router].items()):
            candidate = cost + weight
            if candidate < d[neighbor]:
                d[neighbor] = candidate
                prev[neighbor] = router
                heapq.heappush(pending, (candidate, neighbor))
    return d, prev

def path_to(prev, source, destination):
    if destination == source:
        return [source]
    if destination not in prev:
        return []
    path = [destination]
    while path[-1] != source:
        path.append(prev[path[-1]])
    return path[::-1]

def _metric(value):
    return None if value == INF else value

def _lfa(dist, source, destination, alternate):
    """RFC 5286, strict loop-free condition."""
    a = dist[alternate][destination]
    return a != INF and a < dist[alternate][source] + dist[source][destination]

def _node_protects(dist, destination, primary, alternate):
    """RFC 5286 node-protecting inequality, in addition to loop freedom."""
    return (primary != destination and alternate != primary
            and dist[alternate][destination] != INF
            and dist[alternate][destination] < dist[alternate][primary] + dist[primary][destination])

def audit_links(topology):
    findings = []
    for link in topology.links:
        if not link.mpls:
            continue
        for router, peer, endpoint in ((link.a, link.b, link.a_status), (link.b, link.a, link.b_status)):
            for field, state, desired in (("ldp_sync", endpoint.ldp_sync, "enabled"), ("bfd", endpoint.bfd, "up")):
                if state != desired:
                    # A down adjacency may have expected BFD-down state, so do
                    # not interpret the finding as an active service failure.
                    findings.append({"router": router, "peer": peer, "link_up": link.up,
                                     "check": field, "observed": state,
                                     "category": "unknown" if state == "unknown" else "review"})
    return sorted(findings, key=lambda f: (f["router"], f["peer"], f["check"]))

def _pct(protected, eligible):
    return round(100 * protected / eligible, 2) if eligible else None

def analyze(topology):
    graph = topology.graph()
    dist = {r: shortest_paths(graph, r)[0] for r in topology.routers}
    cases = []
    unreachable = []
    failed_link_dist = {}
    failed_node_dist = {}
    for source in topology.routers:
        for destination in topology.routers:
            if source == destination:
                continue
            original = dist[source][destination]
            if original == INF:
                unreachable.append({"source": source, "destination": destination})
                continue
            # One independent case per primary next hop including ECMP.
            primary_hops = [n for n, cost in sorted(graph[source].items())
                            if cost + dist[n][destination] == original]
            for primary in primary_hops:
                candidates = [n for n in sorted(graph[source]) if n != primary
                              and _lfa(dist, source, destination, n)]
                node_candidates = [n for n in candidates if _node_protects(dist, destination, primary, n)]
                downstream = [n for n in candidates if dist[n][destination] < original]
                lk = (source, primary)
                if lk not in failed_link_dist:
                    failed_link_dist[lk] = shortest_paths(topology.graph(failed_link=frozenset(lk)), source)[0]
                link_metric = failed_link_dist[lk][destination]
                node_metric = INF
                node_eligible = primary != destination
                if node_eligible:
                    if lk not in failed_node_dist:
                        failed_node_dist[lk] = shortest_paths(topology.graph(failed_node=primary), source)[0]
                    node_metric = failed_node_dist[lk][destination]
                cases.append({
                    "source": source, "destination": destination, "primary": primary,
                    "primary_metric": original, "ecmp_primary_count": len(primary_hops),
                    "link_lfa": candidates, "node_lfa": node_candidates,
                    "downstream_lfa": downstream, "node_failure_eligible": node_eligible,
                    "post_link_failure_metric": _metric(link_metric),
                    "post_node_failure_metric": _metric(node_metric),
                })
    eligible_node = [c for c in cases if c["node_failure_eligible"]]
    link_covered = sum(bool(c["link_lfa"]) for c in cases)
    node_covered = sum(bool(c["node_lfa"]) for c in eligible_node)
    link_reachable = sum(c["post_link_failure_metric"] is not None for c in cases)
    node_reachable = sum(c["post_node_failure_metric"] is not None for c in eligible_node)
    findings = audit_links(topology)
    return {
        "summary": {
            "routers": len(topology.routers), "links": len(topology.links),
            "active_links": sum(link.up for link in topology.links),
            "unreachable_ordered_pairs": len(unreachable),
            "link_cases": len(cases), "link_lfa_protected": link_covered,
            "link_lfa_percent": _pct(link_covered, len(cases)),
            "node_cases": len(eligible_node), "node_lfa_protected": node_covered,
            "node_lfa_percent": _pct(node_covered, len(eligible_node)),
            "post_link_failure_reachable": link_reachable,
            "post_node_failure_reachable": node_reachable,
            "mpls_endpoint_findings": len(findings),
        },
        "cases": cases, "unreachable_pairs": unreachable, "findings": findings,
    }

def simulate(topology, source, destination, failed_link=None, failed_node=None):
    if source not in topology.routers or destination not in topology.routers:
        raise TopologyError("Source and destination must be declared routers")
    if failed_link and failed_link not in {link.key for link in topology.links}:
        raise TopologyError("Failed link is not in the topology")
    if failed_node and failed_node not in topology.routers:
        raise TopologyError("Failed node is not in the topology")
    graph = topology.graph(failed_link, failed_node)
    dist, prev = shortest_paths(graph, source)
    metric = dist.get(destination, INF)
    return {"source": source, "destination": destination, "reachable": metric != INF,
            "metric": _metric(metric), "path": path_to(prev, source, destination) if metric != INF else []}

def read_topology(path):
    try:
        return Topology.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError) as exc:
        raise TopologyError(f"Unable to read topology: {exc}") from exc

def format_summary(report):
    s = report["summary"]
    def coverage(n, d, p):
        return f"{n}/{d} ({p:.2f}%)" if p is not None else "n/a (no eligible cases)"
    return "\n".join([
        "MPLS RESILIENCE TOOLKIT — OFFLINE ESTIMATE",
        f"Routers: {s['routers']} | Links: {s['active_links']}/{s['links']} active",
        f"Unreachable ordered pairs at baseline: {s['unreachable_ordered_pairs']}",
        f"Link-protecting local LFA: {coverage(s['link_lfa_protected'], s['link_cases'], s['link_lfa_percent'])}",
        f"Node-protecting local LFA: {coverage(s['node_lfa_protected'], s['node_cases'], s['node_lfa_percent'])}",
        f"Post-convergence link-failure reachability: {s['post_link_failure_reachable']}/{s['link_cases']}",
        f"Post-convergence node-failure reachability: {s['post_node_failure_reachable']}/{s['node_cases']}",
        f"MPLS endpoint audit findings (including unknowns): {s['mpls_endpoint_findings']}",
        "Coverage is modelled IGP feasibility, not verified dataplane FRR or SLA."
    ])

def _csvcell(value):
    if isinstance(value, list):
        value = ";".join(value)
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
        return "'" + value
    return value

def write_cases(report, stream):
    fields = ["source", "destination", "primary", "primary_metric", "ecmp_primary_count",
              "link_lfa", "node_lfa", "downstream_lfa", "node_failure_eligible",
              "post_link_failure_metric", "post_node_failure_metric"]
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    for row in report["cases"]:
        writer.writerow({k: _csvcell(v) for k, v in row.items()})

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    commands = parser.add_subparsers(dest="command", required=True)
    audit = commands.add_parser("audit", help="Audit every reachable ordered IGP route and primary next hop")
    audit.add_argument("topology")
    audit.add_argument("--format", choices=["summary", "json", "csv", "html"], default="summary")
    audit.add_argument("--output", help="Create a new output file (never overwrite)")
    ospf = commands.add_parser("ospf", help="Import a saved Cisco OSPFv2 Router-LSA database and export editable diagrams")
    ospf.add_argument("capture", help="Text output of the detailed router-LSA show command")
    ospf.add_argument("--process", help="OSPF process from the selected capture")
    ospf.add_argument("--area", help="Area as decimal or dotted IPv4 ID")
    ospf.add_argument("--names", help="Optional JSON object mapping router IDs to unique hostnames")
    ospf.add_argument("--neighbors", action="append", default=[], metavar="ROUTER-ID=FILE",
                      help="Optional saved neighbor summary from this process/area; repeat per observer")
    ospf.add_argument("--output-dir", required=True, help="Create a new directory for audit and topology exports")
    route = commands.add_parser("path", help="Model one route with an optional link/node failure")
    route.add_argument("topology")
    route.add_argument("--source", required=True)
    route.add_argument("--destination", required=True)
    failures = route.add_mutually_exclusive_group()
    failures.add_argument("--fail-link", nargs=2, metavar=("A", "B"))
    failures.add_argument("--fail-node")
    args = parser.parse_args(argv)
    try:
        if args.command == "ospf":
            from ospf_import import OspfError, run
            try:
                return run(args)
            except (OspfError, OSError, UnicodeError) as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 1
        topology = read_topology(args.topology)
        if args.command == "path":
            result = simulate(topology, args.source, args.destination,
                              frozenset(args.fail_link) if args.fail_link else None, args.fail_node)
            print(json.dumps(result, indent=2, allow_nan=False))
            return 0 if result["reachable"] else 2
        report = analyze(topology)
        def emit(stream):
            if args.format == "csv":
                write_cases(report, stream)
            elif args.format == "json":
                print(json.dumps(report, indent=2, allow_nan=False), file=stream)
            elif args.format == "html":
                from resilience_dashboard import render_dashboard
                stream.write(render_dashboard(topology, report))
            else:
                print(format_summary(report), file=stream)
        if args.output:
            with open(args.output, "x", encoding="utf-8", newline="") as stream:
                emit(stream)
        else:
            emit(sys.stdout)
    except (TopologyError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())

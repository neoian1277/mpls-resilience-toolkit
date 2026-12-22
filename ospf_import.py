"""Conservative offline Cisco OSPFv2 Router-LSA importer and diagram exporter.

One capture, one process, one area. No network connections or device commands.
"""
import argparse
from collections import defaultdict
from dataclasses import dataclass, field
import html
import ipaddress
import json
import math
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET


class OspfError(ValueError):
    """Invalid or ambiguous input."""


def ipv4(value):
    try:
        return str(ipaddress.IPv4Address(value.strip()))
    except (ValueError, AttributeError) as exc:
        raise OspfError(f"Invalid IPv4 identifier: {value!r}") from exc


def area_id(value):
    value = str(value).strip()
    if value.isdecimal():
        try:
            return str(ipaddress.IPv4Address(int(value)))
        except ValueError as exc:
            raise OspfError(f"Invalid area: {value}") from exc
    return ipv4(value)


@dataclass
class Advertisement:
    kind: str
    peer: str = ""
    data: str = ""
    cost: int = None


@dataclass
class RouterLSA:
    process: str
    area: str
    age: int
    rid: str = ""
    link_state_id: str = ""
    expected: int = None
    links: list = field(default_factory=list)
    lsa_type: str = ""


def parse_router_db(text):
    """Parse Cisco IOS/IOS XE/XR detailed OSPFv2 router LSAs.

    Return individual LSA records, without combining process or area domains.
    A known terminal pagination marker or CLI error invalidates the capture.
    """
    if re.search(r"--\s*More\s*--|%\s*(?:Invalid input|Incomplete command|Ambiguous command)|\x1b", text, re.I):
        raise OspfError("CLI error, ANSI escape or pagination detected; save clean, unpaginated output")
    process, area, lsa, link = None, None, None, None
    records = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        match = re.search(r"OSPF Router with\s+ID\s*\(\s*([\d.]+)\s*\)\s*\(Process ID\s+([^()]+)\)", line, re.I)
        if match:
            ipv4(match.group(1))
            process, area, lsa, link = match.group(2).strip(), None, None, None
            continue
        match = re.search(r"Router Link States\s*\(Area\s+([\d.]+)\s*\)", line, re.I)
        if match:
            area, lsa, link = area_id(match.group(1)), None, None
            continue
        # Do not consume other LSA families from a composite capture.
        if re.search(r"\b(?:Net(?:work)?|Summary(?: Net)?|AS(?: External)?|Type-\d|Opaque(?: Area| Link| AS)?) Link States\b", line, re.I):
            area, lsa, link = None, None, None
            continue
        match = re.match(r"LS age\s*:\s*(\d+)\b", line, re.I)
        if match and area is not None and process is not None:
            lsa = RouterLSA(process, area, int(match.group(1)))
            records.append(lsa)
            link = None
            continue
        if lsa is None:
            continue
        match = re.match(r"LS Type\s*:\s*(.+)", line, re.I)
        if match:
            lsa.lsa_type = match.group(1).strip()
            continue
        for pattern, attribute in ((r"Link State ID\s*:\s*([\d.]+)", "link_state_id"),
                                   (r"Advertising Router\s*:\s*([\d.]+)", "rid"),
                                   (r"Number of Links\s*:\s*(\d+)", "expected")):
            match = re.match(pattern, line, re.I)
            if match:
                value = int(match.group(1)) if attribute == "expected" else ipv4(match.group(1))
                if getattr(lsa, attribute) not in ("", None):
                    raise OspfError(f"Duplicate {attribute} in one LSA; capture may be malformed")
                setattr(lsa, attribute, value)
                break
        else:
            match = re.match(r"Link connected to\s*:?\s*(.+)", line, re.I)
            if match:
                kind = match.group(1).lower()
                if "point-to-point" in kind:
                    kind = "p2p"
                elif "stub network" in kind:
                    kind = "stub"
                elif "transit network" in kind:
                    kind = "transit"
                elif "virtual link" in kind:
                    kind = "virtual"
                else:
                    kind = "unsupported"
                link = Advertisement(kind)
                lsa.links.append(link)
                continue
            if link is None:
                continue
            match = re.match(r"\(Link ID\)\s*[^:]+:\s*([\d.]+)", line, re.I)
            if match:
                if link.peer:
                    raise OspfError("Multiple link IDs in one Router-LSA link")
                link.peer = ipv4(match.group(1))
                continue
            match = re.match(r"\(Link Data\)\s*[^:]+:\s*([\d.]+)", line, re.I)
            if match:
                if link.data:
                    raise OspfError("Multiple link-data fields in one Router-LSA link")
                link.data = ipv4(match.group(1))
                continue
            match = re.match(r"TOS\s+0\s+Metrics?\s*:\s*(\d+)\b", line, re.I)
            if match:
                if link.cost is not None:
                    raise OspfError("Multiple TOS-zero metrics in one Router-LSA link")
                link.cost = int(match.group(1))
    if not records:
        raise OspfError("No detailed Router LSAs found. Supply show ip ospf database router (IOS/XE) or show ospf database router (XR), not the summary.")
    return records


def select_domain(records, process=None, area=None):
    if area is not None:
        area = area_id(area)
    domains = sorted({(x.process, x.area) for x in records})
    matches = [x for x in domains if (process is None or x[0] == process)
               and (area is None or x[1] == area)]
    if len(matches) != 1:
        raise OspfError("Select exactly one process/area using --process and --area. Available: "
                        + ", ".join(f"{p}/{a}" for p, a in domains))
    return [x for x in records if (x.process, x.area) == matches[0]]


def audit_lsdb(records):
    """Audit completeness and build reciprocal point-to-point links.

    Deliberately refuse to export a resilience input if the selected snapshot
    contains unresolved, unsupported, ambiguous or truncated link data.
    """
    findings, lsas, dirs, confirmed = [], {}, defaultdict(list), []
    blocked = False
    observed_ids = set()
    def finding(code, router="", peer="", detail="", blocking=False):
        nonlocal blocked
        blocked = blocked or blocking
        findings.append({"severity": "blocker" if blocking else "review",
                         "code": code, "router": router, "peer": peer, "detail": detail})

    for lsa in records:
        rid = lsa.rid
        if rid:
            observed_ids.add(rid)
        if not rid or lsa.link_state_id != rid or lsa.lsa_type.lower() != "router links":
            finding("invalid_router_lsa", rid, detail="Missing or inconsistent Type-1 LSA identity", blocking=True)
            continue
        if rid in lsas:
            finding("duplicate_router_lsa", rid, detail="Multiple advertisements from same RID; do not mix snapshots", blocking=True)
            continue
        lsas[rid] = lsa

    for rid, lsa in sorted(lsas.items()):
        if lsa.age >= 3600:
            finding("maxage_lsa", rid, detail=f"LS age {lsa.age}; excluded from active topology", blocking=True)
            continue
        if lsa.expected is None or lsa.expected != len(lsa.links):
            finding("link_count_mismatch", rid, detail=f"Declared {lsa.expected}; parsed {len(lsa.links)}; capture incomplete or unsupported", blocking=True)
        for ad in lsa.links:
            if ad.kind == "stub":
                # Stub networks are prefixes, not router-router SPF edges.
                if not ad.peer or not ad.data or ad.cost is None or not 0 <= ad.cost <= 65535:
                    finding("incomplete_stub", rid, detail="Missing/invalid stub advertisement fields", blocking=True)
                continue
            if ad.kind != "p2p":
                finding("unsupported_link_type", rid, ad.peer, f"{ad.kind}: requires a different SPF model; not included", True)
                continue
            if ad.peer:
                observed_ids.add(ad.peer)
            if not ad.peer or ad.peer == rid or not ad.data or ad.cost is None or not 1 <= ad.cost <= 65535:
                finding("incomplete_p2p", rid, ad.peer, "Missing/invalid peer, link data or positive 16-bit cost", True)
                continue
            dirs[(rid, ad.peer)].append(ad)

    pairs = sorted({tuple(sorted(pair)) for pair in dirs})
    for a, b in pairs:
        forward, reverse = dirs[(a,b)], dirs[(b,a)]
        if len(forward) > 1 or len(reverse) > 1:
            finding("parallel_or_duplicate_links", a, b,
                    f"{len(forward)} forward and {len(reverse)} reverse advertisements; cannot safely pair physical endpoints", True)
            continue
        if len(forward) != 1 or len(reverse) != 1 or a not in lsas or b not in lsas:
            finding("missing_reverse_link", a, b, "Link not reciprocally advertised by both routers", True)
            continue
        f, r = forward[0], reverse[0]
        confirmed.append({"a": a, "b": b, "cost_ab": f.cost, "cost_ba": r.cost,
                          "link_data_a": f.data, "link_data_b": r.data})
        if f.cost != r.cost:
            finding("asymmetric_cost", a, b, f"{a} to {b}: {f.cost}; reverse: {r.cost}; may be intentional")

    if len(observed_ids) < 2:
        finding("too_few_routers", detail="At least two routers required by resilience engine", blocking=True)
    degree = defaultdict(int)
    for l in confirmed:
        degree[l["a"]] += 1
        degree[l["b"]] += 1
    for rid in sorted(observed_ids):
        if degree[rid] == 0:
            finding("isolated_router", rid, detail="No confirmed reciprocal point-to-point adjacency")
    # Block any graph beyond the resilience engine input limits.
    if len(observed_ids) > 500 or len(confirmed) > 2000:
        finding("engine_limit", detail="Exceeds resilience engine's 500-router/2,000-link limit", blocking=True)
    # These are graph-theoretic audit findings, calculated only when the
    # selected captured model has no known blockers.
    if not blocked:
        graph = {r: set() for r in observed_ids}
        for l in confirmed:
            graph[l["a"]].add(l["b"])
            graph[l["b"]].add(l["a"])

        def components(skip_node=None, skip_link=None):
            seen, groups = set(), []
            for start in sorted(graph):
                if start == skip_node or start in seen:
                    continue
                stack, group = [start], []
                seen.add(start)
                while stack:
                    node = stack.pop()
                    group.append(node)
                    for neighbor in graph[node]:
                        if (neighbor == skip_node or neighbor in seen
                                or frozenset((node, neighbor)) == skip_link):
                            continue
                        seen.add(neighbor)
                        stack.append(neighbor)
                groups.append(group)
            return groups

        baseline = len(components())
        if baseline > 1:
            finding("disconnected_components", detail=f"{baseline} disconnected components in the captured graph")
        for l in confirmed:
            a, b = l["a"], l["b"]
            if len(components(skip_link=frozenset((a,b)))) > baseline:
                finding("cut_link", a, b, "Removing this logical adjacency splits the captured graph")
        for rid in sorted(graph):
            if len(components(skip_node=rid)) > baseline:
                finding("cut_router", rid, detail="Removing this router splits the captured graph")
    return {"process": records[0].process, "area": records[0].area,
            "routers": sorted(observed_ids), "links": confirmed,
            "directed_advertisements": [
                {"source": a, "peer": b, "cost": x.cost, "link_data": x.data}
                for (a,b), ads in sorted(dirs.items()) for x in ads],
            "findings": findings, "resilience_input_ready": not blocked,
            "scope": "Observed single-area logical router-LSA topology; not physical topology or live neighbor state."}


def parse_neighbors(text):
    """Parse Cisco IOS/XE/XR neighbor summary rows, not detailed output."""
    if re.search(r"--\s*More\s*--|%\s*(?:Invalid input|Incomplete command|Ambiguous command)|\x1b", text, re.I):
        raise OspfError("Neighbor capture contains pagination, ANSI or CLI errors")
    header = re.search(r"Neighbor ID\s+Pri\s+State\s+Dead Time\s+Address\s+Interface", text, re.I)
    if not header:
        raise OspfError("No Cisco OSPF neighbor summary header found")
    row = re.compile(r"^([\d.]+)\s+(\d+)\s+([A-Za-z0-9-]+\s*/\s*(?:DROTHER|BDR|DR|-)|[A-Za-z0-9-]+)\s+"
                     r"([\d:]+|-)\s+([\d.]+)\s+(.+?)\s*$", re.I)
    result = []
    for line in text.splitlines():
        match = row.match(line.strip())
        if not match:
            # Rows which look like a router ID must not silently disappear.
            if re.match(r"^\s*(?:\d+\.){3}\d+\s+\d+", line):
                raise OspfError("Unsupported OSPF neighbor row format")
            continue
        peer, priority, state, dead, address, interface = match.groups()
        state = re.sub(r"\s+", "", state).upper()
        if state.split("/")[0] not in {"DOWN","ATTEMPT","INIT","2WAY","2-WAY","EXSTART","EXCHANGE","LOADING","FULL"}:
            raise OspfError(f"Unknown OSPF neighbor state: {state}")
        result.append({"peer":ipv4(peer),"priority":int(priority),"state":state,
                       "dead_time":dead,"address":ipv4(address),"interface":interface})
    total = re.search(r"Total neighbor count:\s*(\d+)", text, re.I)
    if total and int(total.group(1)) != len(result):
        raise OspfError("Neighbor count differs from parsed rows; capture may be incomplete")
    return result


def enrich_neighbors(audit, captures):
    """Attach independently captured neighbor evidence; never change LSDB metrics.

    Caller attests captures apply to the selected area/process and time window.
    """
    known = set(audit["routers"])
    observed = []
    by_pair = defaultdict(list)
    lsdb_pairs = {(a,b) for link in audit["links"] for a,b in
                  ((link["a"],link["b"]),(link["b"],link["a"]))}
    for source, neighbors in sorted(captures.items()):
        if source not in known:
            raise OspfError(f"Neighbor observer {source} does not exist in selected LSDB")
        for neighbor in neighbors:
            entry = {"router":source, **neighbor}
            observed.append(entry)
            by_pair[(source,neighbor["peer"])].append(entry)
            if neighbor["state"].split("/")[0] != "FULL":
                audit["findings"].append({"severity":"review","code":"neighbor_not_full","router":source,
                    "peer":neighbor["peer"],"detail":"Observed "+neighbor["state"]+"; review context and network type on "+neighbor["interface"]})
            if neighbor["state"].split("/")[0] == "FULL" and (source,neighbor["peer"]) not in lsdb_pairs:
                audit["findings"].append({"severity":"review","code":"full_neighbor_not_in_confirmed_lsdb","router":source,
                    "peer":neighbor["peer"],"detail":"Observed FULL neighbor not in the confirmed point-to-point LSDB graph; check scope, timing and network type"})
    for l in audit["links"]:
        for side,other in (("a","b"),("b","a")):
            evidence=by_pair[(l[side],l[other])]
            if len(evidence)==1:
                l["interface_"+side]=evidence[0]["interface"]
                l["neighbor_state_"+side]=evidence[0]["state"]
            elif len(evidence)>1:
                audit["findings"].append({"severity":"review","code":"ambiguous_neighbor_interfaces","router":l[side],
                    "peer":l[other],"detail":"Multiple neighbor rows; not assigning interface names"})
    audit["neighbor_observations"] = observed
    audit["neighbor_capture_routers"] = sorted(captures)


def load_neighbor_captures(specs):
    captures = {}
    for spec in specs:
        rid, sep, path = spec.partition("=")
        if not sep or not path:
            raise OspfError("--neighbors requires ROUTER-ID=path-to-neighbor-output")
        rid = ipv4(rid)
        if rid in captures:
            raise OspfError(f"Only one neighbor capture per observer: {rid}")
        captures[rid] = parse_neighbors(Path(path).read_text(encoding="utf-8"))
    return captures


def read_names(path, routers):
    if path is None:
        return {}
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise OspfError(f"Unable to load router names: {exc}") from exc
    if not isinstance(raw, dict):
        raise OspfError("Names must be a JSON object: router ID -> unique hostname")
    result = {}
    for rid, value in raw.items():
        rid = ipv4(rid)
        if rid not in routers:
            # An inventory may cover routers outside the selected area.
            continue
        if not isinstance(value, str) or not value.strip() or len(value) > 96 or any(ord(c) < 32 for c in value):
            raise OspfError(f"Invalid router name for {rid}")
        result[rid] = value.strip()
    labels = [result.get(rid, rid) for rid in routers]
    if len(set(labels)) != len(labels):
        raise OspfError("Mapped names must be unique in the selected topology")
    return result


def topology_dict(audit, names):
    if not audit["resilience_input_ready"]:
        raise OspfError("Topology has blockers; do not use a partial graph for protection estimates")
    return {"routers": [names.get(r, r) for r in audit["routers"]],
            "links": [{"a": names.get(l["a"], l["a"]), "b": names.get(l["b"], l["b"]),
                       "cost_ab": l["cost_ab"], "cost_ba": l["cost_ba"]}
                      for l in audit["links"]]}


def edge_label(link, names):
    # Show the source of each directed cost rather than a misleading mean.
    a, b = names.get(link["a"],link["a"]), names.get(link["b"],link["b"])
    return f'{a} → {b}: {link["cost_ab"]} | reverse: {link["cost_ba"]}'


def _dot_quote(value):
    # Graphviz quoted strings: escape literal quotes and backslashes.
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def diagram_edges(audit):
    """Confirmed pairs plus a dashed observation for each unresolved pair."""
    cuts = {frozenset((f["router"], f["peer"])) for f in audit["findings"] if f["code"]=="cut_link"}
    edges = [dict(l, status="confirmed", cut=frozenset((l["a"],l["b"])) in cuts) for l in audit["links"]]
    existing = {frozenset((l["a"], l["b"])) for l in edges}
    raw = defaultdict(list)
    for d in audit["directed_advertisements"]:
        key = frozenset((d["source"], d["peer"]))
        if key not in existing:
            raw[key].append(d)
    for key, observations in sorted(raw.items(), key=lambda p: sorted(p[0])):
        a, b = sorted(key)
        f = [x["cost"] for x in observations if x["source"] == a]
        r = [x["cost"] for x in observations if x["source"] == b]
        edges.append({"a":a,"b":b,"status":"unresolved","costs_ab":f,"costs_ba":r})
    return edges


def diagram_label(link, names):
    a, b = names.get(link["a"],link["a"]), names.get(link["b"],link["b"])
    if link["status"] == "confirmed":
        return edge_label(link, names) + (" | CUT LINK" if link.get("cut") else "")
    f = ", ".join(map(str, link["costs_ab"])) or "missing"
    r = ", ".join(map(str, link["costs_ba"])) or "missing"
    return f"UNRESOLVED | {a} → {b}: {f} | reverse: {r}"


def drawbridge_dot(audit, names):
    """Generate Graphviz DOT suitable for Drawbridge's local text importer."""
    routers = audit["routers"]
    ids = {rid: f"r{i+1}" for i,rid in enumerate(routers)}
    edges = diagram_edges(audit)
    lines = ["digraph ospf {", "  // Logical OSPF adjacencies; arrows are layout-only.",
             "  // Directional costs are in captions; no physical media/speed assumed."]
    cut_routers={f["router"] for f in audit["findings"] if f["code"]=="cut_router"}
    for rid in routers:
        label = names.get(rid, rid)
        notes = f"OSPF router ID {rid}; area {audit['area']}; logical LSDB observation"
        accent = ', color="#b53446"' if rid in cut_routers else ""
        if rid in cut_routers:
            notes += "; CUT ROUTER in captured model"
        lines.append(f"  {ids[rid]} [kind=router, label={_dot_quote(label)}, notes={_dot_quote(notes)}{accent}];")
    for l in edges:
        label = _dot_quote(diagram_label(l,names))
        style = ', style=dashed, color="#bf394a"' if l["status"] != "confirmed" else ', color="#bf394a"' if l.get("cut") else ', color="#b47819"' if l["cost_ab"]!=l["cost_ba"] else ""
        if l.get("interface_a"):
            style += ", taillabel=" + _dot_quote(l["interface_a"])
        if l.get("interface_b"):
            style += ", headlabel=" + _dot_quote(l["interface_b"])
        lines.append(f"  {ids[l['a']]} -> {ids[l['b']]} [label={label}{style}];")
    lines.append("}")
    return "\n".join(lines)+"\n"


def drawio_xml(audit, names):
    """Uncompressed mxfile, editable offline. Layout is deterministic.

    For dense networks use Drawbridge's DOT import for automatic placement.
    """
    routers, edges = audit["routers"], diagram_edges(audit)
    count = len(routers)
    cols = max(2, math.ceil(math.sqrt(max(1, count))))
    width = max(1100, cols * 420 + 180)
    rows = math.ceil(count / cols)
    height = max(670, rows * 210 + 260)
    root_file = ET.Element("mxfile", {"host":"drawio", "version":"26.0.0"})
    page = ET.SubElement(root_file,"diagram",{"name":"OSPF area "+audit["area"]})
    model = ET.SubElement(page,"mxGraphModel",{"dx":str(width),"dy":str(height),"grid":"1","gridSize":"10",
        "page":"1","pageWidth":str(width),"pageHeight":str(height),"background":"#ffffff"})
    root = ET.SubElement(model,"root")
    ET.SubElement(root,"mxCell",{"id":"0"})
    ET.SubElement(root,"mxCell",{"id":"1","parent":"0"})
    def vertex(i,value,style,x,y,w,h):
        cell=ET.SubElement(root,"mxCell",{"id":i,"parent":"1","vertex":"1","style":style,"value":html.escape(value).replace("\n","<br>")})
        ET.SubElement(cell,"mxGeometry",{"x":str(x),"y":str(y),"width":str(w),"height":str(h),"as":"geometry"})
    status = "REVIEW REQUIRED — partial / unsupported" if not audit["resilience_input_ready"] else "Reciprocal point-to-point model"
    vertex("2",f"OSPF topology · area {audit['area']} · process {audit['process']}\n{count} observed routers | {len(audit['links'])} confirmed logical links | {status}",
           "text;html=1;align=left;verticalAlign=middle;fontSize=19;fontColor=#17354b;fontStyle=1;",50,20,width-100,70)
    vertex("3","Teal: reciprocal LSA · Amber: asymmetric cost · Solid red: cut link/router · Dashed red: unresolved evidence\nCosts are outbound/return; logical adjacencies, not cables. Stub prefixes and unsupported transit networks excluded.",
           "rounded=1;whiteSpace=wrap;html=1;fillColor=#eef6fa;strokeColor=#9ab5c6;align=left;spacing=12;fontColor=#17354b;fontSize=12;",50,height-110,width-100,65)
    ids={rid:str(i+4) for i,rid in enumerate(routers)}
    cut_routers={f["router"] for f in audit["findings"] if f["code"]=="cut_router"}
    # Small networks use radial spacing; large ones use a nonoverlapping grid.
    for i,rid in enumerate(routers):
        if count <= 12:
            angle=2*math.pi*i/max(1,count)-math.pi/2
            rx=max(330,width/2-220); ry=max(100,(height-305)/2)
            x=round((width/2-80+rx*math.cos(angle))/10)*10
            y=round((120+ry+ry*math.sin(angle))/10)*10
        else:
            x=90+(i%cols)*420; y=125+(i//cols)*210
        label=names.get(rid,rid)
        if label!=rid:
            label+="\n"+rid
        cut=rid in cut_routers
        if cut:
            label += "\nCUT ROUTER"
        style="rounded=1;whiteSpace=wrap;html=1;fillColor=#dae8fc;strokeColor=#6881B3;fontColor=#17354b;strokeWidth=2;fontStyle=1;fontSize=13;"
        if cut:
            style=style.replace("#6881B3","#bf394a")
        vertex(ids[rid],label,style,x,y,160,70)
    for i,l in enumerate(edges):
        unresolved=l["status"]!="confirmed"
        color="#bf394a" if unresolved or l.get("cut") else "#b47819" if l["cost_ab"]!=l["cost_ba"] else "#197c73"
        style=("edgeStyle=orthogonalEdgeStyle;rounded=1;orthogonalLoop=1;jettySize=auto;html=1;"
               f"endArrow=none;startArrow=none;strokeWidth=2;strokeColor={color};fontColor={color};labelBackgroundColor=#ffffff;fontSize=11;")
        if unresolved:
            style+="dashed=1;"
        label=diagram_label(l,names)
        if l.get("interface_a") or l.get("interface_b"):
            label += f'\n{l.get("interface_a", "?")} / {l.get("interface_b", "?")}'
        cell=ET.SubElement(root,"mxCell",{"id":str(len(routers)+4+i),"parent":"1","edge":"1",
                    "source":ids[l["a"]],"target":ids[l["b"]],"value":html.escape(label).replace("\n","<br>"), "style":style})
        ET.SubElement(cell,"mxGeometry",{"relative":"1","as":"geometry"})
    ET.indent(root_file, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n'+ET.tostring(root_file,encoding="unicode")+"\n"


def run(args):
    """CLI adapter, invoked by mpls_resilience.py."""
    from mpls_resilience import Topology, analyze, format_summary
    from resilience_dashboard import render_dashboard
    text=Path(args.capture).read_text(encoding="utf-8")
    audit=audit_lsdb(select_domain(parse_router_db(text),args.process,args.area))
    names=read_names(args.names,audit["routers"])
    enrich_neighbors(audit,load_neighbor_captures(args.neighbors))
    audit["router_names"]=names
    output=Path(args.output_dir)
    # Exclusive directory creation prevents overwriting previously collected data.
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    def write(name, value):
        (output/name).write_text(value,encoding="utf-8")
    write("ospf-audit.json",json.dumps(audit,indent=2,allow_nan=False)+"\n")
    import csv
    with (output/"ospf-findings.csv").open("x", encoding="utf-8", newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=["severity","code","router","peer","detail"])
        writer.writeheader()
        for row in audit["findings"]:
            writer.writerow(row)
    with (output/"ospf-links.csv").open("x", encoding="utf-8", newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=["a","b","cost_ab","cost_ba","link_data_a","link_data_b","interface_a","interface_b","neighbor_state_a","neighbor_state_b"])
        writer.writeheader()
        writer.writerows({k: ("'"+v if isinstance(v,str) and v.startswith(("=","+","-","@","\t","\r","\n")) else v)
                          for k,v in l.items()} for l in audit["links"])
    if audit["neighbor_capture_routers"]:
        with (output/"ospf-neighbors.csv").open("x", encoding="utf-8", newline="") as stream:
            writer=csv.DictWriter(stream,fieldnames=["router","peer","priority","state","dead_time","address","interface"])
            writer.writeheader()
            writer.writerows({k: ("'"+v if isinstance(v,str) and v.startswith(("=","+","-","@","\t","\r","\n")) else v)
                              for k,v in row.items()} for row in audit["neighbor_observations"])
    write("ospf-topology.dot",drawbridge_dot(audit,names))
    write("ospf-topology.drawio",drawio_xml(audit,names))
    if audit["resilience_input_ready"]:
        t=topology_dict(audit,names)
        topology=Topology.from_dict(t)
        report=analyze(topology)
        write("topology.json",json.dumps(t,indent=2)+"\n")
        write("resilience-report.html",render_dashboard(topology,report))
        write("resilience-report.json",json.dumps(report,indent=2,allow_nan=False)+"\n")
        print(format_summary(report))
        print("Note: MPLS transport and endpoint state are not inferred from OSPF LSAs.")
    blockers=sum(f["severity"]=="blocker" for f in audit["findings"])
    print(f"OSPF area {audit['area']} / process {audit['process']}: {len(audit['routers'])} observed routers; {len(audit['links'])} confirmed logical links; {len(audit['findings'])} findings ({blockers} blockers).")
    print(f"Audit and editable diagrams written to {output}")
    if blockers:
        print("Incomplete or unsupported topology; resilience report withheld. Review ospf-audit.json.",file=sys.stderr)
        return 2
    return 0

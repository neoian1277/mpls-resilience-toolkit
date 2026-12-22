import json
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET
from mpls_resilience import Topology, analyze, main
from ospf_import import (
    OspfError, parse_router_db, select_domain, audit_lsdb,
    topology_dict, read_names, drawbridge_dot, drawio_xml, parse_neighbors, enrich_neighbors,
)

HERE = Path(__file__).resolve().parent
EXAMPLE = (HERE / "ospf-example.txt").read_text(encoding="utf-8")


def record(router, links, age=10, declared=None, area="0", process="1"):
    lines = [
        f"OSPF Router with ID ({router}) (Process ID {process})",
        f"Router Link States (Area {area})",
        f"  LS age: {age}", "  LS Type: Router Links",
        f"  Link State ID: {router}", f"  Advertising Router: {router}",
        f"  Number of Links: {len(links) if declared is None else declared}",
    ]
    for kind, peer, cost in links:
        lines.extend([f"  Link connected to: {kind}",
                      f"    (Link ID) Neighboring Router ID: {peer}",
                      "    (Link Data) Router Interface address: 198.51.100.1",
                      f"    TOS 0 Metrics: {cost}"])
    return "\n".join(lines)+"\n"


P2P = "another Router (point-to-point)"
A, B, C = "192.0.2.1", "192.0.2.2", "192.0.2.3"
SIMPLE = record(A, [(P2P, B, 10)]) + record(B, [(P2P, A, 12)])


def audit(text):
    return audit_lsdb(select_domain(parse_router_db(text)))


class ImportTests(unittest.TestCase):
    def test_full_synthetic_capture(self):
        r = audit(EXAMPLE)
        self.assertTrue(r["resilience_input_ready"])
        self.assertEqual(len(r["routers"]), 6)
        self.assertEqual(len(r["links"]), 7)
        self.assertEqual(len(r["directed_advertisements"]), 14)
        self.assertEqual([f["code"] for f in r["findings"]],
                         ["asymmetric_cost", "asymmetric_cost", "cut_link", "cut_router"])
        t = Topology.from_dict(topology_dict(r, {}))
        self.assertEqual(analyze(t)["summary"]["link_lfa_protected"], 21)
        self.assertTrue(all(not l.mpls for l in t.links))

    def test_xr_and_ios_header_variants(self):
        text = SIMPLE.replace("Router Link States (Area 0)", "Displaying Router Link States(Area 0.0.0.0)")
        text = text.replace("with ID (", "with id(").replace("Process ID 1", "Process ID CORE")
        r = audit(text)
        self.assertEqual((r["process"],r["area"]),("CORE","0.0.0.0"))
        self.assertEqual((r["links"][0]["cost_ab"],r["links"][0]["cost_ba"]),(10,12))

    def test_one_sided_blocks_and_is_visible(self):
        r = audit(record(A, [(P2P,B,10)]) + record(B, []))
        self.assertFalse(r["resilience_input_ready"])
        self.assertIn("missing_reverse_link", {f["code"] for f in r["findings"]})
        self.assertIn("UNRESOLVED", drawbridge_dot(r,{}))
        with self.assertRaises(OspfError):
            topology_dict(r, {})

    def test_parallel_not_collapsed(self):
        r = audit(record(A, [(P2P,B,10),(P2P,B,20)])+record(B,[(P2P,A,11),(P2P,A,22)]))
        self.assertFalse(r["resilience_input_ready"])
        self.assertEqual(r["links"], [])
        self.assertIn("parallel_or_duplicate_links", {f["code"] for f in r["findings"]})

    def test_broadcast_and_virtual_are_blocked(self):
        for kind in ("a Transit Network", "a Virtual Link", "a Strange Type"):
            with self.subTest(kind=kind):
                r = audit(SIMPLE+record(C, [(kind,A,10)]))
                self.assertFalse(r["resilience_input_ready"])
                self.assertIn("unsupported_link_type", {f["code"] for f in r["findings"]})

    def test_maxage_and_truncation_block(self):
        for x in (record(A, [(P2P,B,10)], age=3600), record(A,[(P2P,B,10)],declared=2)):
            r=audit(x+record(B, [(P2P,A,10)]))
            self.assertFalse(r["resilience_input_ready"])

    def test_duplicate_lsa_blocks(self):
        r = audit(SIMPLE+record(A,[(P2P,B,20)]))
        self.assertFalse(r["resilience_input_ready"])
        self.assertIn("duplicate_router_lsa", {f["code"] for f in r["findings"]})

    def test_bad_metric_is_not_a_confirmed_link(self):
        r=audit(record(A,[(P2P,B,0)])+record(B,[(P2P,A,10)]))
        self.assertFalse(r["resilience_input_ready"])
        self.assertEqual(r["links"], [])

    def test_select_explicit_domain(self):
        multi = parse_router_db(SIMPLE + record(C, [], area="10"))
        with self.assertRaises(OspfError):
            select_domain(multi)
        self.assertEqual(len(select_domain(multi, area="0.0.0.0")),2)
        self.assertEqual(len(select_domain(multi, area="10")),1)
        with self.assertRaises(OspfError):
            select_domain(multi,area="99")

    def test_reject_summary_pagination_and_cli_errors(self):
        for text in ("Router Link States (Area 0)\nLink ID ADV Router Age Seq#", SIMPLE+"\n--More--",SIMPLE+"\n% Invalid input"):
            with self.subTest(text=text[:30]), self.assertRaises(OspfError):
                parse_router_db(text)

    def test_names_and_link_labels(self):
        r = audit(SIMPLE)
        n = {A:'ALPHA "A"',B:"BETA<&>"}
        dot = drawbridge_dot(r,n)
        self.assertIn('kind=router',dot)
        self.assertIn('reverse: 12',dot)
        self.assertIn(r'ALPHA \"A\"',dot)
        xml=ET.fromstring(drawio_xml(r,n))
        cells=xml.findall("./diagram/mxGraphModel/root/mxCell")
        ids={cell.get("id") for cell in cells}
        self.assertEqual(len(ids),len(cells))
        edge=next(cell for cell in cells if cell.get("edge")=="1")
        self.assertIn(edge.get("source"),ids)
        self.assertIn(edge.get("target"),ids)
        self.assertEqual(edge.find("mxGeometry").get("relative"),"1")
        self.assertIn("reverse: 12",edge.get("value"))
        self.assertIn("&lt;",edge.get("value"))
        self.assertEqual(set(topology_dict(r,n)["routers"]),set(n.values()))

    def test_name_mapping_collision_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"names.json"
            p.write_text(json.dumps({A:B}))
            with self.assertRaises(OspfError):
                read_names(p,[A,B])

    def test_neighbors_are_observations_not_metrics(self):
        r=audit(SIMPLE)
        rows=parse_neighbors("Neighbor ID Pri State Dead Time Address Interface\n"
                             +B+" 0 FULL/ - 00:00:33 198.51.100.3 HundredGigE 0/0/0/1\n"
                             +"Neighbor is up for 01:23:45\nTotal neighbor count: 1")
        self.assertEqual(rows[0]["state"],"FULL/-")
        enrich_neighbors(r,{A:rows})
        link=r["links"][0]
        self.assertEqual(link["interface_a"],"HundredGigE 0/0/0/1")
        self.assertNotIn("interface_b",link)
        self.assertEqual(link["cost_ab"],10)

    def test_nonfull_and_outside_lsdb_are_review_not_graph_changes(self):
        r=audit(SIMPLE)
        rows=parse_neighbors("Neighbor ID Pri State Dead Time Address Interface\n"
                             +B+" 0 EXSTART/- 00:00:25 198.51.100.3 BDI100\n"
                             +C+" 1 FULL/DR 00:00:32 198.51.100.5 Gi0/0/0")
        enrich_neighbors(r,{A:rows})
        self.assertTrue(r["resilience_input_ready"])
        self.assertEqual(len(r["links"]),1)
        self.assertIn("neighbor_not_full",{f["code"] for f in r["findings"]})
        self.assertIn("full_neighbor_not_in_confirmed_lsdb",{f["code"] for f in r["findings"]})

    def test_neighbor_count_and_malformed_rows_rejected(self):
        for tail in (B+" 0 FULL/- 00:00:20 198.51.100.3 Gi0/0/0\nTotal neighbor count: 2",
                     B+" 0 FORMAT ERROR"):
            with self.subTest(tail=tail), self.assertRaises(OspfError):
                parse_neighbors("Neighbor ID Pri State Dead Time Address Interface\n"+tail)

    def test_cli_exports_and_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/"report"
            cmd=["ospf",str(HERE/"ospf-example.txt"),"--output-dir",str(out)]
            self.assertEqual(main(cmd),0)
            expected={"ospf-audit.json","ospf-links.csv","ospf-findings.csv","ospf-topology.dot","ospf-topology.drawio",
                      "topology.json","resilience-report.html","resilience-report.json"}
            self.assertEqual({x.name for x in out.iterdir()},expected)
            self.assertEqual(main(cmd),1)

    def test_cli_withholds_resilience_when_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            capture=Path(td)/"capture.txt"
            capture.write_text(record(A,[(P2P,B,10)]))
            out=Path(td)/"report"
            self.assertEqual(main(["ospf",str(capture),"--output-dir",str(out)]),2)
            self.assertTrue((out/"ospf-audit.json").exists())
            self.assertFalse((out/"topology.json").exists())
            self.assertFalse((out/"resilience-report.html").exists())


if __name__ == "__main__":
    unittest.main()

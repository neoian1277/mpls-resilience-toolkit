import io
import json
import random
import unittest
import re
from resilience_dashboard import render_dashboard
from mpls_resilience import Topology, TopologyError, analyze, audit_links, shortest_paths, simulate, write_cases

def topology(routers, edges):
    return Topology.from_dict({"routers":routers, "links":[{"a":a,"b":b,"cost":c} for a,b,c in edges]})

def case(result, source, dest, primary):
    return next(x for x in result["cases"] if (x["source"],x["destination"],x["primary"]) == (source,dest,primary))

class TopologyTests(unittest.TestCase):
    def test_disconnected_and_zero_denominator(self):
        report = analyze(topology(["A","B"], []))
        self.assertIsNone(report["summary"]["link_lfa_percent"])
        self.assertEqual(report["summary"]["unreachable_ordered_pairs"], 2)

    def test_parallel_rejected(self):
        with self.assertRaises(TopologyError):
            topology(["A","B"], [("A","B",1),("B","A",1)])

    def test_invalid_metrics(self):
        for value in [0,-1,True,1.5,None]:
            with self.subTest(value=value), self.assertRaises(TopologyError):
                topology(["A","B"], [("A","B",value)])

    def test_asymmetric_metrics(self):
        t = Topology.from_dict({"routers":["A","B"],"links":[{"a":"A","b":"B","cost_ab":2,"cost_ba":7}]})
        self.assertEqual(simulate(t,"A","B")["metric"], 2)
        self.assertEqual(simulate(t,"B","A")["metric"], 7)

    def test_down_link_excluded(self):
        t = Topology.from_dict({"routers":["A","B"],"links":[{"a":"A","b":"B","cost":2,"up":False}]})
        self.assertFalse(simulate(t,"A","B")["reachable"])

    def test_failed_destination(self):
        t = topology(["A","B"], [("A","B",1)])
        self.assertFalse(simulate(t,"A","B",failed_node="B")["reachable"])
        self.assertFalse(simulate(t,"A","B",failed_link=frozenset(("A","B")))["reachable"])

class LFATests(unittest.TestCase):
    def test_triangle_link_protection(self):
        t = topology(["S","E","N"], [("S","E",2),("S","N",2),("N","E",2)])
        c = case(analyze(t),"S","E","E")
        self.assertEqual(c["link_lfa"], ["N"])
        self.assertFalse(c["node_failure_eligible"])
        self.assertEqual(c["post_link_failure_metric"], 4)

    def test_strict_equal_cost_via_source_is_not_lfa(self):
        t = topology(["S","E","N"], [("S","E",1),("S","N",1),("N","E",2)])
        c = case(analyze(t),"S","E","E")
        self.assertEqual(c["link_lfa"], [])
        self.assertEqual(c["post_link_failure_metric"],3)

    def test_node_protection(self):
        t = topology(["S","E","N","D"], [("S","E",1),("E","D",1),("S","N",3),("N","D",2)])
        c = case(analyze(t),"S","D","E")
        self.assertEqual(c["node_lfa"], ["N"])
        self.assertEqual(c["post_node_failure_metric"],5)

    def test_link_only_when_alternate_uses_primary_node(self):
        t = topology(["S","E","N","D"], [("S","E",1),("E","D",1),("S","N",2),("N","E",1)])
        c = case(analyze(t),"S","D","E")
        self.assertEqual(c["link_lfa"], ["N"])
        self.assertEqual(c["node_lfa"], [])
        self.assertIsNone(c["post_node_failure_metric"])

    def test_ecmp_counted_per_primary(self):
        t = topology(["S","E","N","D"], [("S","E",1),("E","D",1),("S","N",1),("N","D",1)])
        report = analyze(t)
        c = case(report,"S","D","E")
        self.assertEqual(c["ecmp_primary_count"],2)
        self.assertEqual(c["node_lfa"], ["N"])
        self.assertEqual(case(report,"S","D","N")["node_lfa"],["E"])

    def test_line_disconnected_after_failure(self):
        t = topology(["A","B","C"], [("A","B",1),("B","C",1)])
        r = analyze(t)
        self.assertEqual(r["summary"]["link_lfa_protected"], 0)
        self.assertEqual(r["summary"]["post_link_failure_reachable"], 0)

    def test_random_small_graph_lfa_witnesses(self):
        rng = random.Random(5286)
        for _ in range(30):
            nodes = list("ABCDE")
            edges = [(a,b,rng.randrange(1,8)) for i,a in enumerate(nodes)
                     for b in nodes[i+1:] if rng.random() < .6]
            t = topology(nodes,edges)
            graph = t.graph()
            for c in analyze(t)["cases"]:
                s,d,e = c["source"],c["destination"],c["primary"]
                if c["link_lfa"]:
                    self.assertIsNotNone(c["post_link_failure_metric"])
                if c["node_lfa"]:
                    self.assertIsNotNone(c["post_node_failure_metric"])
                for n in c["link_lfa"]:
                    self.assertNotEqual(e,n)
                    before,_ = shortest_paths(graph,n)
                    after,_ = shortest_paths(t.graph(failed_link=frozenset((s,e))),n)
                    self.assertEqual(before[d],after[d])
                for n in c["node_lfa"]:
                    before,_ = shortest_paths(graph,n)
                    after,_ = shortest_paths(t.graph(failed_node=e),n)
                    self.assertEqual(before[d],after[d])

class AuditTests(unittest.TestCase):
    def test_per_endpoint_distinguishes_unknown(self):
        t = Topology.from_dict({"routers":["A","B"],"links":[{"a":"A","b":"B","cost":1,"mpls":True,
            "a_status":{"ldp_sync":"enabled","bfd":"up"},"b_status":{"bfd":"down"}}]})
        self.assertEqual([(x["check"],x["category"]) for x in audit_links(t)], [("bfd","review"),("ldp_sync","unknown")])

    def test_non_mpls_not_audited(self):
        self.assertEqual(audit_links(topology(["A","B"],[("A","B",1)])),[])

    def test_csv_and_strict_json(self):
        t = topology(["A","B"],[("A","B",1)])
        r = analyze(t)
        json.dumps(r,allow_nan=False)
        output = io.StringIO()
        write_cases(r,output)
        self.assertIn("source,destination,primary",output.getvalue())
        self.assertEqual(len(output.getvalue().splitlines()),3)

class DashboardTests(unittest.TestCase):
    def test_embedded_report_matches_engine(self):
        t = topology(["A", "B", "C"], [("A", "B", 2), ("B", "C", 3)])
        report = analyze(t)
        html = render_dashboard(t, report)
        embedded = re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(embedded)
        payload = json.loads(embedded.group(1))
        self.assertEqual(payload["summary"], report["summary"])
        self.assertEqual(payload["cases"], report["cases"])
        self.assertEqual(payload["routers"], ["A", "B", "C"])
        self.assertEqual(payload["mpls_candidate_links"], 0)
        self.assertIn("default-src 'none'", html)

    def test_router_ids_cannot_close_data_script(self):
        hostile = "</script><img src=x onerror=alert(1)>"
        t = topology(["A", hostile], [("A", hostile, 1)])
        html = render_dashboard(t, analyze(t))
        self.assertNotIn(hostile, html)
        embedded = re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S)
        self.assertIn(hostile, json.loads(embedded.group(1))["routers"])

if __name__ == "__main__":
    unittest.main()

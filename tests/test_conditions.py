"""M51 reader, exact arithmetic, negative controls and release inventory."""
from copy import deepcopy
from hashlib import sha256
from itertools import product
import unittest

from stlocal import batch, condition_costs as costs, condition_fields as fields, m51
from stlocal.edition import spec
from stlocal.evidence import canonical, parse, path_for
from stlocal.m19 import archive
from stlocal.protocol import ROOT
from tools.check_sixth import independent, inventory


class TestSixth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = spec("M51")
        cls.doc = parse(path_for("M51").read_bytes())
        cls.book = cls.doc["result"]["book"]
        cls.audit = archive("M51-conditions.json.gz")

    def test_chain(self):
        self.assertEqual(batch.prerequisites("M51"), {f"M{n}" for n in range(1, 51)})
        self.assertEqual(sum(inventory(self.cfg).values()), 72)
        self.assertEqual(independent(), {"M47_later_gates": 14012, "M49_failures": 295,
                                         "M50_matching_bills": 4050})
        self.assertEqual(self.doc["result"]["coverage"], {
            "inventory": {"experiments": 16, "benchmarks": 14, "independent": 30, "results": 12},
            "checkpoints": 51, "material_cuts": 82944, "joint_cuts": 405656, "gate_tables": 36,
            "short_endpoints": 1519, "prefix_comparisons": 108, "receipts": 4050,
            "priced_conditions": 432, "whole_calls": 1280})
        self.assertEqual(sha256(canonical(self.audit)).hexdigest(),
                         self.doc["raw_sha256"]["M51-conditions.json.gz"])

    def test_offline_document(self):
        path = ROOT/self.cfg["reader"]["path"]
        html = path.read_bytes()
        self.assertEqual(m51.render(self.doc), {path: html})
        marker = b'<script type="application/json" id="data">'
        self.assertEqual(html.count(marker), 1)
        self.assertEqual(parse(html.split(marker)[1].split(b"</script>")[0]), self.book)
        self.assertEqual(len(self.book), 6)
        for panel in self.book:
            self.assertIn(f'href="#{panel}"'.encode(), html)
        self.assertIn(b"default-src 'none'", html)
        for token in (b"@@DATA@@", b"<script src=", b"fetch(", b"XMLHttpRequest"):
            self.assertNotIn(token, html)
        fake = {"result": {"book": "</script><b>"}}
        self.assertNotIn(b"</script><b>", m51.render(fake)[path])

    def test_relation_and_readout(self):
        panel = self.book["matter"]
        g = panel["entries"]["5/6/0"]
        self.assertEqual([s[:4] for s in g["words"]], ["1000", "0010"])
        gamma = g["samples"][panel["modes"].index("z/0/off/none")]
        self.assertEqual([int(gamma[j-1])-2 for j in (1, 4, 8)], [0, 1, 2])
        self.assertEqual([fields.readout(1, 1, 1, j) for j in range(4)], [2, 3, 2, 1])
        self.assertEqual([fields.readout(1, -1, 1, j) for j in range(4)], [2, 1, 2, 3])
        self.assertEqual([fields.readout(2, 1, 1, j, False) for j in range(4)], [2]*4)
        with self.assertRaises(ValueError):
            fields.readout(1, 0, 1, 0)
        with self.assertRaises(ValueError):
            fields.quarters([[1, 3]])

    def test_illegal_positions_and_dirty_records(self):
        row = archive("M45-mixers.json.gz")["cases"]["5/6/0"]["geometry"]
        for key, value in (("a", 0), ("sign", -1)):
            corrupt = deepcopy(row)
            corrupt["frames"][0][key] = value
            with self.assertRaises(ValueError):
                fields.positions(corrupt)
        row["frames"][0]["memory"]["relay"]["clean"] = False
        with self.assertRaises(ValueError):
            fields.positions(row)

    def test_waiting(self):
        panel = self.book["waiting"]
        self.assertEqual(set(map(int, panel["pairs"])), fields.ranks())
        self.assertEqual(len(panel["pairs"]), 30)
        self.assertEqual(sum(panel["pairs"].values()), 405656)
        self.assertTrue({61, 62, 15, 16, 25, 26, 35, 36}.isdisjoint(fields.ranks()))
        self.assertEqual(panel["norms"]["naive"], [2, 0])
        self.assertEqual(panel["norms"]["two_way"], [1, 1])
        self.assertEqual(panel["fringes"]["0"]["off"], [2, 1, 0, 1])
        self.assertEqual(panel["fringes"]["0"]["keep"], [1]*4)

    def test_output_costs(self):
        h = self.book["hardware"]
        self.assertEqual(h["totals"]["reachable"], [18092, 2468, 10352])
        self.assertEqual(h["totals"]["original"], [41244, 2720, 33504])
        for item in h["tables"].values():
            self.assertEqual(len({g-r for g, _, r in item["costs"].values()}), 1)
        source = archive("M47-readout.json.gz")
        rec = next(iter(source["cases"].values()))["hardware"]["reachable"]
        source["programs"][rec["graph"]]["word"].pop()
        with self.assertRaises(ValueError):
            costs.measured(rec, source["programs"])

    def test_endpoints(self):
        panel = self.book["terminal"]
        self.assertEqual(sum(item["novel"] for item in panel["views"].values()), 37)
        self.assertEqual(fields.rational("0000"), [49, 576])
        self.assertEqual(sum(fields.rational("0"*64)), 5**64)
        with self.assertRaises(ValueError):
            fields.rational("21")
        for name, words in self.audit["terminal"].items():
            i = 0
            for length in range(5):
                for bits in product("01", repeat=length):
                    word = "".join(bits)
                    if name == "rational/p":
                        got = fields.rational(word)
                    else:
                        clock, q, marker, port = name.split("/")
                        got = fields.finite(panel["clocks"][clock], q, marker, word, port)
                    self.assertEqual(got, words[i])
                    i += 1
            self.assertEqual(i, len(words))

    def test_prefixes_and_partial_orders(self):
        for engine, count in (("IC-S", 135), ("IC-P", 135), ("reversible", 137)):
            key = "selectors/wrapped/"+engine
            panel = self.book["delivery"][key]
            budget, gained, lost = self.audit["delivery"][key]["service/512"]
            rank, censored = costs.purchase(panel["ports"], 3, budget)
            self.assertFalse(censored)
            self.assertEqual(sum(r[1] >= 0 for r in panel["ports"][:rank]), count)
            self.assertEqual(128+len(gained)-len(lost), count)
            self.assertEqual(len(lost), 50)
            self.assertEqual(costs.purchase(panel["original"], 3, budget), (512, False))
            self.assertEqual(costs.purchase(panel["original"], 3, budget+1), (512, True))
        self.assertEqual(costs.support(0), 0)
        self.assertEqual(costs.support(0xa088), 4)

    def test_reprice_and_lifetime_examples(self):
        grid = self.book["residency"]["grid"]
        summary = self.audit["residency"]["combined/1/trained"]
        self.assertEqual(len(summary), 45)
        for name, rows in grid.items():
            self.assertEqual(costs.compare(rows, 1, True), summary[name])
        self.assertEqual([key for key, v in summary.items() if v["fixed"] >= v["group"]],
                         ["uniform/blocks/62"])
        tr = self.book["residency"]["traces"]["routed/change/124/gap"]
        self.assertEqual(tr[73][:6], [9, 21, 104, 0, 1, [0]])
        self.assertEqual(tr[81][:4], [9, 21, 121, 1])

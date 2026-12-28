"""Cross-check policy decisions, exact offline control and public answers."""
import itertools
import json
from pathlib import Path
import shutil
import subprocess
import unittest

from stlocal.edition import spec
from stlocal.m50 import conditions, options, price
from stlocal.online_billing import Block, Stock, check_layout, offline, stream
from stlocal.online_probe import query, receipts

LAB = Path(__file__).resolve().parents[1]/"independent"/"m50"


def enumerate_cost(stock, tape, cap):
    """Allow arbitrary discards after each invocation, including unrelated keys."""
    best = {frozenset(): 0}
    for k in tape:
        successors = {}
        for live, cost in best.items():
            charge = cost + len(live) + bool(live) + stock.service[k]
            if k not in live:
                charge += stock.build[k]
            candidate = live | {k}
            for n in range(len(candidate)+1):
                for ids in itertools.combinations(candidate, n):
                    if sum(stock.size[i] for i in ids) > cap:
                        continue
                    new = frozenset(ids)
                    value = charge + len(live ^ new)
                    successors[new] = min(successors.get(new, value), value)
        best = successors
    return best[frozenset()]


class TestOffline(unittest.TestCase):
    def test_gap_bound_and_exact_with_arbitrary_drops(self):
        stock = Stock()
        for n in (1, 2, 3):
            stock.add(dict(inputs=0, outputs=1, private=0, word=[["X", 0]]*n))
        for tape in [(), (0,), (1,)*5, *itertools.product(range(3), repeat=5)]:
            for cap in (0, 1, 2, 3, 5, 6):
                result = offline(stock, tape, cap, True)
                self.assertEqual(enumerate_cost(stock, tape, cap), result["exact"])
                self.assertLessEqual(result["noPacking"], result["lower"])
                self.assertLessEqual(result["lower"], result["exact"])
                self.assertLessEqual(result["exact"], result["cold"])

    def test_truth_dirty_target_and_workspace(self):
        stock = Stock()
        stock.truths.append(0xaaaaaaaaaaaaaaaa)
        rec = dict(inputs=1, private=1, outputs=1, word=[["CX", 0, 2]])
        i = stock.add(rec)
        command = [(Block(i, (5,), (6,), "node", None), 0)]
        check_layout(stock, 0, 0, command)
        for word in [[["CX", 0, 2], ["X", 1]], [["CX", 0, 2], ["X", 0]],
                     [["X", 2]], [["CX", 2, 2]], [["CX", 0, 3]]]:
            rec["word"] = word
            with self.assertRaises(ValueError):
                check_layout(stock, 0, 0, command)
        rec["word"] = [["CX", 0, 2]]
        with self.assertRaisesRegex(ValueError, "binding"):
            check_layout(stock, 0, 0, [(Block(i, (5,), (5,), "node", None), 0)])

    def test_orders(self):
        for w in ("change", "blocks", "shuffled", "revisit", "repeat"):
            self.assertEqual(stream(w)[:64], list(range(8))*8)
            self.assertEqual(len(stream(w)), 320)
        self.assertEqual(stream("revisit")[128:192], stream("repeat")[:64])
        self.assertEqual(stream("blocks")[64:72], [8]*8)
        for i in range(64, 320, 8):
            self.assertEqual(sorted(stream("shuffled")[i:i+8]), list(range(8, 16)))
        with self.assertRaises(ValueError):
            stream("surprise")


class TestPolicies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = spec("M50")
        cls.bills = receipts(cls.p)

    def test_cross_language_comparisons_all_prices_and_subgroups(self):
        base = json.loads((LAB/"results.json").read_bytes())["claims"]
        more = json.loads((LAB/"extra-results.json").read_bytes())["results"]
        cfg = self.p["primary"]
        profiles = {(n, r, b) for n in cfg["layouts"] for r, b in options(cfg, n)}
        for case, grid in self.bills.items():
            for cap in cfg["capacities"]:
                k = f"{case}/{cap}"
                rows = [r for r in grid if r["cap"] == cap]
                self.assertEqual(len(rows), len(profiles))
                self.assertEqual({(r["name"], r["rule"], r["ban"]) for r in rows}, profiles)
                for r in rows:
                    self.assertLessEqual(r["high"], cap)
                    self.assertLessEqual(r["peak"], cap+cfg["temporary"])
                    self.assertEqual(r["calls"], r["hits"]+r["loads"])
                    self.assertEqual(r["policy"], sum(r["fees"].values()))
                for rate, paid in itertools.product(cfg["prices"], (True, False)):
                    tag = str(rate)+("paid" if paid else "ready")
                    found = conditions(rows, rate, paid)
                    expected = more[k][tag]
                    for field, ref in [("whole", "wholeAfter"), ("group", "groupedAfter"),
                                       ("node", "bestNodes"), ("best", "after")]:
                        self.assertEqual(found[field][0], expected[ref][0])
                    self.assertEqual(found["primary"], expected["primary"])
                    self.assertCountEqual(found["passes"], expected["winners"])
                    if k in base:
                        selected = [r for r in rows if r["rule"] != "gap"]
                        old = conditions(selected, rate, paid)
                        baseline = base[k][tag]
                        self.assertEqual(old["limit"][0], baseline["limit"])
                        self.assertEqual(old["best"][0], baseline["winner"][0])
                        self.assertEqual(old["primary"], baseline["primaryPass"])
                        self.assertCountEqual(old["passes"], baseline["winners"])

    def test_productive_hits_and_strict_comparison(self):
        rows = [r for r in self.bills["formula/change"] if r["cap"] == 62]
        example = next(r for r in rows if r["name"]=="groups/learned" and
                       r["rule"]=="lease" and not r["ban"])
        limit = conditions(rows, 1, True)["limit"][0]
        toy = dict(example, base=limit, layout=0, policy=0, learning=0,
                   suffix={kind: [0]*8 for kind in ("bundle", "macro")})
        altered = [toy if r is example else r for r in rows]
        toy["suffix"]["bundle"][4] = 1
        toy["suffix"]["macro"][6] = 1
        self.assertEqual(price(toy), limit)
        self.assertFalse(conditions(altered, 1, True)["primary"])
        toy["base"] -= 1
        self.assertTrue(conditions(altered, 1, True)["primary"])
        toy["suffix"]["macro"] = [1, 1, 1, 1, 0, 1, 0, 1]
        self.assertFalse(conditions(altered, 1, True)["primary"])

    def test_fixed_rule_and_real_exception(self):
        r = query("uniform", "blocks", 62)
        self.assertEqual(r["total"], 204675)
        self.assertEqual(r["best_in_hindsight"]["group"][0], 202272)
        self.assertEqual(r["best_in_hindsight"]["whole"], (195748, "shortest:lru"))
        for kwargs in ({"primary": True}, {"ban": "macro"}, {"job": 320}, {"length": 248},
                       {"capacity": 32}, {"rate": True}):
            opts = dict(cohort="routed", workload="change", capacity=124)
            with self.assertRaises(ValueError):
                query(**(opts | kwargs))

    @unittest.skipUnless(shutil.which("node"), "Node.js 18+ required for per-call verification")
    def test_actions_agree_with_gate_runner(self):
        for script, name, rule, ban in [("frontier", "shortest", "gap", ""),
                                       ("runs", "groups/learned", "lru", "macro")]:
            args = ["node", str(LAB/(script+".cjs")), "routed", "change", name, "124"]
            other = json.loads(subprocess.check_output(args+([rule, ban] if script=="runs" else [])))
            report = query("routed", "change", 124, name=name, rule=rule, ban=ban, job=0, length=320)
            for a, b in zip(report["trace"], other["trace"][:-1], strict=True):
                for f in ("t", "job", "id", "role", "back", "hit", "origin", "admit", "sites"):
                    self.assertEqual(a[f], b[f])
                self.assertCountEqual(a["expired"], [k for k, v in b["removed"] if v == b["t"]-1])
                self.assertEqual(a["victims"], [k for k, v in b["removed"] if v == b["t"]])
            self.assertCountEqual(report["close"]["teardown"], [k for k, _ in other["trace"][-1]["teardown"]])
            self.assertEqual(sum(a["rent"] for a in report["trace"]), other["row"]["rent"])
            self.assertEqual(report["close"]["sites"], 0)

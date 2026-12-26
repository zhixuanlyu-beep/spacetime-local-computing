"""M35 syntax ordering, independently checked first discoveries and rollback."""
from copy import deepcopy
import unittest

from stlocal.continuation import check_first, wanted
from stlocal.edition import spec
from stlocal.interaction import D, G
from stlocal.logic import bit_rows
from stlocal.m35 import action_meter, build_order, decision, witnesses
from stlocal.native import NativeIC, reversible
from stlocal.native_search import probe
from stlocal.ranking import candidates, ordering, orders, score
from stlocal.search import alphabet, ordered_gates
from tools.check_cells import alternative
from tools.check_priorities import rebuild


class RankingTests(unittest.TestCase):
    def test_same_grammar_unseen_width(self):
        for mode, m in (("direct", 7), ("wrapped", 6)):
            trees = candidates(4, mode, "IC-S")
            self.assertEqual(len(trees), m+6*m*m+72*m**3)
            self.assertEqual(trees, candidates(4, mode, "IC-P"))
            plans = orders(trees, 4, mode, "IC-S")
            self.assertEqual(len(plans), 12)
            for name in ("shape", "ports", "reverse", "random_35005"):
                self.assertEqual(plans[name], rebuild(trees, name, 4, mode))
            self.assertEqual(len([t for t in trees if score(t, 4, mode, True)[0] == 1]), m**3)

    def test_named_ports_constants_and_order(self):
        primary = (G, 1, 0, (G, 0, 1, 2))
        for replacement in ((D, 1, 0, primary[-1]), (G, 2, 0, primary[-1]),
                            (G, 1, primary[-1], 0), (G, 1, 0, (G, 1, 1, 2))):
            self.assertEqual(score(replacement, 4, "wrapped", True), (2,))
        unit = score(primary, 4, "direct", True)
        self.assertLess(score((G, 1, 4, (G, 0, 5, 6)), 4, "direct", True), unit)
        self.assertLess(unit, score((G, 1, 0, (G, 0, 1, 0)), 4, "direct", True))
        with self.assertRaises(ValueError):
            ordering([0, 1], 4, "wrapped", "oracle")

    def test_identical_selector_different_position(self):
        domain = candidates(4, "wrapped", "IC-S")
        tree = (G, 1, 0, (G, 0, 1, 2))
        idx = domain.index(tree)+1
        self.assertEqual(idx, 2823)
        self.assertEqual(ordering(domain, 4, "wrapped", "ports").index(idx)+1, 7)
        self.assertEqual(ordering(domain, 4, "wrapped", "shape").index(idx)+1, 15)
        lim = spec("M27")["limits"]
        result = probe(4, tree, "IC-S", "wrapped", tuple(bit_rows(5)), lim)
        self.assertEqual(result[0], 0xf0cc)
        report = check_first(4, "wrapped", "IC-S", tree, result[0], spec("M35"), lim)
        self.assertFalse(report["failed"])

    def test_family_order_preserved(self):
        for n in range(1, 5):
            self.assertEqual(alphabet(n), ordered_gates(n))
        with self.assertRaises(ValueError):
            alphabet(5)
        self.assertEqual(len(ordered_gates(5)), 55)
        self.assertEqual(len(candidates(4, "direct", "reversible")), 1024)

    def test_downstream_or_on_last_input(self):
        n = 2
        for engine in ("IC-S", "IC-P"):
            a = NativeIC(n, 0, engine[-1], "wrapped", "or_last")
            b = NativeIC(n, 0, engine[-1], "wrapped", "or_last", True)
            for row in bit_rows(n+2):
                out = wanted(n, 12, row, "or_last")
                self.assertEqual(tuple(alternative(a, row)), out)
                self.assertEqual(tuple(alternative(b, out)), row)
        self.assertEqual(wanted(n, 0, (1, 0, 0, 1), "or_last"), (1, 0, 0, 1))
        self.assertEqual(wanted(n, 0, (0, 1, 0, 1), "or_last"), (0, 1, 0, 0))
        self.assertEqual(reversible(n, (), "direct", "or_last").gates[-1].ports, (1, 2, 3))

    def test_failed_forward_and_inverse_charged(self):
        tree = candidates(2, "direct", "IC-S")[1719]
        row = check_first(2, "direct", "IC-S", tree, 12, spec("M35"), spec("M27")["limits"])
        self.assertNotIn("alone", row["failed"])
        self.assertIn("and", row["failed"])
        for item in row["cases"]["and"]:
            self.assertEqual(len(item["forward_wrong"]), 4)
            self.assertTrue(item["inverse_wrong"])
            self.assertGreater(item["cost"]["inverse"], 0)
            self.assertFalse(item["no_inverse"])

    def test_paid_prefix_never_skips_an_expensive_failure(self):
        rows = [[None, "G", 1, "", "", [work, work, 4], [work, work, 4]] for work in (4, 10, 1)]
        seq = [1, 2, 3]
        self.assertEqual(action_meter(rows, seq), [0, 8, 28, 30])
        result = build_order(rows, seq, {}, {}, {"budgets": [1, 3]}, {"first": 10, "early": 1})
        self.assertEqual(result["work"]["first"]["count"], 1)
        self.assertEqual(result["work"]["first"]["if_one_more"], 28)
        self.assertEqual(result["work"]["early"]["count"], 0)
        rows[1][0] = rows[2][0] = 2
        self.assertEqual(witnesses(rows, seq), {2: (2, 2)})
        self.assertEqual(witnesses(rows, seq[::-1]), {2: (1, 3)})

    def test_maximum_control_and_two_cutoffs(self):
        result = {"fixed": {k: {"found": [1], "served": [1]} for k in ("64", "256")}}
        plans = {name: deepcopy(result) for name in ("original", "reverse", "shape", "ports", "random_35001")}
        self.assertFalse(decision(plans, "fixed")["passes"])
        plans["ports"]["fixed"]["64"] = {"found": [1, 2], "served": [1, 2]}
        self.assertTrue(decision(plans, "fixed")["passes"])
        plans["random_35001"]["fixed"]["256"] = {"found": [1, 3], "served": [1]}
        comparison = decision(plans, "fixed")
        self.assertFalse(comparison["passes"])
        self.assertEqual(comparison["cuts"]["256"]["losses"]["random_35001"]["found"], [3])

import math
from unittest import TestCase
from unittest.mock import patch

from stlocal.baseline import SUMMARY, chain_oracle, decode_a, cost
from stlocal.chains import compile_chain, transforms, width, reference, bit_parallel
from stlocal.components import load_library
from stlocal.evidence import parse, path_for
from stlocal.logic import bit_rows
from stlocal.m4 import compare_rankings, coverage


class PairedTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ic = parse(SUMMARY.read_bytes())
        cls.lib = load_library()

    def test_all_transforms_all_inputs(self):
        for n in (2, 3):
            domain = tuple(bit_rows(width(n)))
            truth = [reference(n, x) for x in domain]
            self.assertEqual(truth, [chain_oracle(x, n) for x in domain])
            expected = self.ic["m7"]["chains"][str(n)]["outputs"]
            self.assertEqual(expected, "".join(map(str, truth)))
            self.assertEqual(len(list(transforms(n))), 1 + math.factorial(n) * 2 ** n)
            with patch("stlocal.chains.reference", side_effect=AssertionError("oracle leak")):
                for order, flags in transforms(n):
                    program, ops = compile_chain(n, order, flags, self.lib)
                    self.assertEqual(bit_parallel(program, "fifo")[0], expected)
                    self.assertEqual(len(program.gates), 2 * (ops[0] + 3 * ops[1]) + 1)

    def test_bad_data(self):
        for f in (lambda: compile_chain(2, (0, 0), (0, 0), self.lib),
                  lambda: compile_chain(2, (0, 1), (0, 2), self.lib),
                  lambda: width(True),
                  lambda: decode_a({"wires": [[["F","OUT"],[0,1]]], "cycles": 0}, "OUT"),
                  lambda: cost({"resources":{"primitive_interactions":0}, "status":"failed"})):
            with self.assertRaises(ValueError):
                f()

    def test_cap_changes_comparison(self):
        x = coverage(self.ic["m4"], self.lib)
        self.assertEqual((x["ic"], x["here"]), (15, 34))
        self.assertEqual(len(x["common"]), 13)
        self.assertEqual(len(x["posthoc_ic_cap"]["covered"]), 21)
        self.assertIn("copy_B", x["posthoc_ic_cap"]["lost_ic_tasks"])

    def test_unit_free_comparison(self):
        s = parse(path_for("M4").read_bytes())["result"]
        self.assertEqual(len(s["reuse_observations"]), 108)
        self.assertEqual(len(s["shared_and"]), 72)
        for row in s["chains"].values():
            pairs = row["paired_transforms"]
            self.assertEqual(compare_rankings(pairs), row["pairwise_ranking"])
            self.assertEqual(sum(row["pairwise_ranking"].values()), math.comb(len(pairs), 2))
            self.assertEqual(row["best_indices"], row["ic_best_indices"])
        self.assertEqual(s["chains"]["3"]["pairwise_ranking"]["one_tie"], 16)

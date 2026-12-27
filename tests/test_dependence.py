"""Targeted diagnostics and rejection tests for M41."""
from copy import deepcopy
from math import gcd
import unittest

from stlocal.dependence import first_relation, fit
from stlocal.edition import spec
from stlocal.evidence import check
from stlocal.m40 import archive as previous
from stlocal.m41 import archive
from stlocal.readout_machine import read
from tools.check_dependence import relation, replay
from tools.sector_model import combined


class Repairs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = "z/02/keep/none/g"
        cls.cfg = spec("M41")
        cls.batch = archive()
        cls.table = combined(cls.key.rsplit("/", 1)[0], "g", {"sector": 8192, "product": 65536})[1]

    def test_first_relation_sign_and_zero_padding(self):
        self.assertIsNone(first_relation([[0, 1], [1, 0]]))
        self.assertEqual(first_relation([[0, 0], [1, 0]]), (1, 0))
        a = [[0, 6], [4, 1], [-2, -2], [1, 10]]
        c = first_relation(a)
        self.assertEqual(c, (1, 2, 4, 0))
        self.assertEqual(gcd(*c), 1)
        for column in zip(*a):
            self.assertEqual(sum(x*y for x, y in zip(column, c)), 0)

    def test_unmodified_policy_and_targeted_change(self):
        old = previous()
        for key, group in self.batch.items():
            self.assertEqual(group["plain64"]["trial"], old[key]["5"])
            for k in (64, 128):
                control = group[f"plain{k}"]
                repair = group[f"repair{k}"]
                if control["trial"].get("limit") != "singular":
                    self.assertEqual(control, repair)
                for item in repair["repairs"]:
                    self.assertGreater(item["next_rank"], item["rank"])
                    self.assertTrue(item["values"][0][0] and item["values"][-1][0])
                    self.assertFalse(any(n for n, _ in item["values"][1:-1]))

    def test_reproduction_with_independent_sensor(self):
        group = self.batch[self.key]
        for policy in self.cfg["policies"]:
            result = fit(lambda w: read(self.table, w), self.cfg, policy)
            check(result, group[policy])
        item, = group["repair64"]["repairs"]
        self.assertEqual((item["rank"], item["next_rank"], item["power"]), (10, 12, 8))
        self.assertEqual(group["plain128"]["trial"]["limit"], "singular")
        self.assertEqual(len(group["repair64"]["trial"]["model"]["probes"]), 13)

    def test_reject_modified_combination(self):
        group = deepcopy(self.batch[self.key]["repair64"])
        limits = {**self.cfg["limits"], "rank": 64}
        replay(group["trial"], self.table, limits, 5, group["repairs"], relation)
        group["repairs"][0]["terms"][1][1] += 2
        with self.assertRaises(ValueError):
            replay(group["trial"], self.table, limits, 5, group["repairs"], relation)

    def test_repeat_limit_preserves_partial_evidence(self):
        cfg = {**self.cfg, "limits": {**self.cfg["limits"], "repeat": 5}}
        partial = fit(lambda w: read(self.table, w), cfg, "repair64")
        self.assertEqual(partial["trial"]["limit"], "repeat")
        item, = partial["repairs"]
        self.assertIsNone(item["power"])
        self.assertEqual(len(item["values"]), 6)


if __name__ == "__main__":
    unittest.main()

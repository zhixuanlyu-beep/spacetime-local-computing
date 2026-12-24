from collections import Counter
from itertools import combinations, product
import unittest

from stlocal.components import load_library
from stlocal.deployment import Shelf, cycle, execute, static_subset, structural_cost
from stlocal.edition import spec
from stlocal.logic import bit_rows
from stlocal.motifs import recipes
from stlocal.retention import turn
from stlocal.synthesis import Term
from stlocal.templates import Plan, Task, challenge_bank, normalize, permute


class DeploymentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = spec("M17")
        cls.cat = recipes(spec("M14"), load_library())

    def test_reindex_before_retention(self):
        tables = challenge_bank()["renamed"]
        self.assertEqual(len(set(tables)), 12)
        self.assertEqual(len({normalize(*entry)[0] for entry in tables}), 1)
        for n, truth in tables:
            (_, canonical), order = normalize(n, truth)
            self.assertEqual(permute(truth, order), canonical)
            self.assertEqual(permute(canonical, tuple(order.index(i) for i in range(n))), truth)

    def test_extension_of_local_permutation(self):
        for key, step in product(range(6), (False, True)):
            for tag in [None, (key, 1), (key, 63), ((key+2) % 6, 4)]:
                self.assertEqual(turn(tag, key, 64, True, step), cycle(tag, key, 64, step))

    def test_packing_against_all_static_subsets(self):
        freq, cold = Counter({0: 8, 1: 11, 2: 7, 3: 1, 4: 10, 5: 2}), 9000
        size = sum(freq.values())
        for limit in (0, 7, 12, 18, 31, 62):
            expected, chosen = static_subset(freq, self.cat, limit, cold)
            prices = [cold]
            for k in range(1, 7):
                for kept in combinations(range(6), k):
                    if sum(len(self.cat[j].program.gates) for j in kept) <= limit:
                        saved = sum((freq[j]-1)*structural_cost(self.cat[j]) for j in kept)
                        prices.append(cold + size*(k+1) - saved)
            self.assertEqual(expected, min(prices))
            self.assertLessEqual(sum(len(self.cat[j].program.gates) for j in chosen), limit)
        with self.assertRaises(ValueError):
            Shelf(self.cat, "parts", self.cfg, 10)

    def test_segmented_execution_for_dirty_targets(self):
        t = Term(5, 2, (0, 1), (2, 0, 3, 1, 4))
        masks = tuple(r.masks for r in self.cat)
        jobs = tuple(Task(Plan(0, t, 0), x, y, y ^ t.bit(x, masks), "parts")
                     for x in bit_rows(5) for y in (0, 1))
        cold, trace = execute(jobs, self.cat, self.cfg)
        for budget in (31, 62, 124):
            local, log = execute(jobs, self.cat, self.cfg, budget, 53)
            self.assertEqual(log["outputs"], trace["outputs"])
            self.assertEqual(local["calls"], 192)
            self.assertEqual(cold["diagnostics"], local["diagnostics"])
            self.assertLessEqual(local["sites"], budget)
            self.assertEqual(local["events"]["controller"], 2*192)

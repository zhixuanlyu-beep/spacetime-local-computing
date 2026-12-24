from itertools import permutations
import unittest

from stlocal.components import load_library
from stlocal.edition import spec
from stlocal.m15 import fuse, manifest, physical
from stlocal.motifs import recipes
from stlocal.synthesis import Term, refine, scalar_domain, search, shapes
from tools.make_observations import generate


class SynthesisTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = load_library()
        cls.catalog = recipes(spec("M14"), cls.lib)
        cls.masks = tuple(p.masks for p in cls.catalog)
        cls.counts = tuple(len(p.program.gates) for p in cls.catalog)

    def test_anonymous_bank_is_reconstructible(self):
        obs, src = generate()
        self.assertEqual(obs, manifest("observations"))
        self.assertEqual(src, manifest("sources"))
        self.assertEqual(len(obs), 60)
        self.assertTrue(all(set(x) == {"width", "hex"} for x in obs.values()))

    def test_no_repeated_socket_but_distinct_nodes_may_share(self):
        self.assertEqual([len(shapes(i)) for i in (1, 2, 3)], [1, 3, 12])
        with self.assertRaises(ValueError):
            Term(6, 0, (0, 1, 2), (0, 1, 2, 3, 4, 4, 5))
        valid = Term(6, 0, (0, 1, 2), (0, 1, 2, 3, 4, 0, 5))
        self.assertEqual(valid.wiring()[-1], (0, 1, 7))
        self.assertEqual(fuse(valid, self.catalog, self.lib).scratch, 6)

    def test_scalar_census_and_refinement(self):
        domain = scalar_domain(self.masks, self.counts)
        self.assertEqual(len(domain), 12960)
        target = domain[-3][1]
        table, answers = search(5, (target, 1), self.masks, self.counts)
        self.assertEqual(table["candidates"], 3*36*len(tuple(permutations(range(5)))))
        expected = [t for t, y in domain if y == target]
        self.assertEqual(len(expected), sum(count for _, count in answers[target]))
        self.assertEqual(refine(domain, target, self.masks)[0], expected[0])
        self.assertIsNone(refine(domain, 1, self.masks)[0])
        self.assertFalse(answers[1])

    def test_false_positive_on_low_word_is_rejected(self):
        n = 7
        # The high word is essential. Flipping the top bit keeps the low 64 rows fixed.
        truth = int(manifest("observations")["q42"]["hex"], 16)
        corrupt = truth ^ (1 << 127)
        table, solutions = search(n, (truth, corrupt), self.masks, self.counts)
        self.assertEqual(table["candidates"], 12*5040*216)
        self.assertGreater(table["high_word_comparisons"], 0)
        self.assertTrue(solutions[truth])
        self.assertFalse(solutions[corrupt])
        best = solutions[truth][0][0]
        with self.assertRaises(ValueError):
            physical(best, corrupt, self.catalog, self.lib)

    def test_bad_observation(self):
        for bad in [(-1,), (0, 0), (1 << 32,), ()]:
            with self.assertRaises(ValueError):
                search(5, bad, self.masks, self.counts)

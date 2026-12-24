from itertools import combinations, product
from random import Random
import unittest

from stlocal.allocation import Layout, allocate, gain


class AllocationTests(unittest.TestCase):
    def test_colliding_keys_are_distinct_from_slot_waste(self):
        sizes = (4, 10, 4, 4)
        counts = {0: 7, 2: 8, 3: 2}
        direct, padded, packed = (Layout(sizes, (100,)*4, 20, 10, rule)
                                  for rule in ("direct", "padded", "packed"))
        self.assertEqual(allocate(direct, counts)["keep"], (2, 3))
        self.assertEqual(allocate(padded, counts)["keep"], (0, 2))
        self.assertEqual(allocate(packed, counts)["keep"], (0, 2, 3))
        with self.assertRaises(ValueError):
            direct.validate((0, 2))
        with self.assertRaises(ValueError):
            padded.validate((0, 2, 3))

    def test_cold_and_tie_cases(self):
        model = Layout((2, 2, 2), (4, 4, 4), 3, 2, "direct")
        self.assertEqual(allocate(model, {0: 2})["keep"], ())  # Exactly offsets two probes and rents.
        self.assertEqual(allocate(model, {0: 2}, 2)["keep"], (0,))
        other = Layout((3, 2, 2), (100, 100, 100), 3, 3, "direct")
        self.assertEqual(allocate(other, {0: 3, 1: 3, 2: 3})["keep"], (1,))
        self.assertEqual(gain(other, {2: 2}, (0,)), -104)

    def test_three_domains_against_independent_small_examples(self):
        rng = Random(310)
        for n, limit in product((2, 3, 5, 6), (6, 12, 19)):
            sizes = tuple(rng.randint(1, 6) for _ in range(n))
            costs = tuple(rng.randint(6, 200) for _ in range(n))
            counts = {i: rng.randint(1, 20) for i in range(n)}
            for rule in ("direct", "padded", "packed"):
                direct = rule == "direct"
                model = Layout(sizes, costs, limit, 6, rule, 7 if direct else None)
                places = list(range(n))
                if direct:
                    Random(7).shuffle(places)
                slots = min(n, limit//6)
                best = (0, 0, ())
                for width in range(1, n+1):
                    for group in combinations(range(n), width):
                        sites = sum(sizes[i] for i in group)
                        if rule == "packed":
                            if sites > limit:
                                continue
                        elif width > slots or direct and len({places[i] % slots for i in group}) < width:
                            continue
                        total = sum(counts.values())*(1+width)
                        total -= sum(costs[i]*(counts[i]-1) for i in group)
                        best = min(best, (total, sites, group))
                actual = allocate(model, counts)
                self.assertEqual((-actual["predicted_saving"], actual["gates"], actual["keep"]), best)

    def test_missing_or_malformed_inputs(self):
        layout = Layout((3,), (2,), 3, 3, "direct")
        for invalid in ({}, {2: 4}, {0: 0}, {False: 2}):
            with self.assertRaises(ValueError):
                allocate(layout, invalid)
        with self.assertRaises(ValueError):
            allocate(layout, {0: 3}, 0)
        with self.assertRaises(ValueError):
            layout.validate((0, 0))
        with self.assertRaises(ValueError):
            Layout((0,), (1,), 2, 1, "direct")

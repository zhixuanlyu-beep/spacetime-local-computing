"""Unit and rational prices vs exhaustive choices of layouts and stored programs."""
from fractions import Fraction
from itertools import combinations
from random import Random
import unittest

from stlocal.store_rent import ratio
from stlocal.store_search import compute, optimum, priced, problem
from tools.check_hindsight import certify


def tiny(seed):
    rng = Random(seed)
    count = 5
    lengths = [rng.randrange(1, 6) for _ in range(count)]
    fees = [rng.randrange(3, 25) for _ in lengths]
    rows = []
    for i in range(count):
        options = []
        for j in range(i+1, min(i+3, count)+1):
            k = i if j == i+1 else rng.randrange(-1, count)
            options.append((j, k, 2 if j == count else 4, rng.randrange(2, 14),
                            fees[k] if k >= 0 else 18))
        rows.append(options)
    return problem(rows, lengths, 6)


def by_enumeration(p, budget, rate):
    # No relaxed prices, dynamic programming or branch elimination.
    def paths(start, keep):
        if start == len(p.paths):
            yield 0
            return
        for end, k, m, work, load in p.paths[start]:
            charge = work+(load if k not in keep else 0)
            if keep:
                charge += 1+rate*len(keep)
            for tail in paths(end, keep):
                yield m*charge+tail

    return min(p.parent+sum(p.installs[k] for k in ids)+min(paths(0, ids))
               for count in range(len(p.sizes)+1) for ids in combinations(range(len(p.sizes)), count)
               if sum(p.sizes[i] for i in ids) <= budget)


def independent_domain(p):
    adj = [(i, j, m, k, call*m, fee*m) for i, row in enumerate(p.paths)
           for j, k, m, call, fee in row]
    return (p.sizes, p.installs, p.parent, p.min_calls, p.uses, [(len(p.paths), adj)])


class StaticTests(unittest.TestCase):
    def test_exact_subsets_and_partitions(self):
        for seed in range(6):
            p = tiny(seed)
            for cap in (0, 3, 7, sum(p.sizes)):
                for rate in (Fraction(0), Fraction(1), Fraction(5, 7), Fraction(9, 2)):
                    q = priced(p, rate)
                    val, keep, proof = optimum(q, cap)
                    self.assertEqual(val, compute(q, keep))
                    self.assertEqual(Fraction(val, rate.denominator), by_enumeration(p, cap, rate))
                    certify(independent_domain(p), cap, val, proof, (rate.numerator, rate.denominator))

    def test_proof_and_malformed_input(self):
        p = tiny(2)
        val, keep, tree = optimum(p, 7)
        for bad in ([], [1000], tree[:-1], tree+[0]):
            with self.assertRaises(ValueError):
                certify(independent_domain(p), 7, val, bad)
        with self.assertRaises(ValueError):
            certify(independent_domain(p), 7, val+1, tree)
        with self.assertRaises(ValueError):
            optimum(p, 0, seed=(0,))
        with self.assertRaises(ValueError):
            priced(p, Fraction(-1))
        with self.assertRaises(ValueError):
            problem([[(1, 0, 2, 4, 5)]], [1, 2], 0)
        with self.assertRaises(ValueError):
            problem([[(0, 0, 2, 4, 5)]], [1], 0)

    def test_ratio_intersection(self):
        self.assertEqual(ratio(72, 87, 24), Fraction(3, 8))
        for exposure in (0, 10):
            with self.assertRaises(ValueError):
                ratio(72, 87, exposure)

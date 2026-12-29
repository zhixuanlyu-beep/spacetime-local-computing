"""M61. Local observation, finite records, and recurrence."""
import gzip
from itertools import product
import unittest

from stlocal.evidence import parse
from stlocal.m19 import archive
from stlocal.m61 import conditional_error
from stlocal.observer_orbit import period, predicted, RAW
from stlocal.observer_permits import Permits, closure
from stlocal.observer_trial import pair, experiment, probability
from stlocal.observer_wave import Apparatus, marker, mix, prepare, record
from tools.check_observer import Counts, reduction
from tools.check_orbits import check_columns


class LocalRead(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctrl = Permits(3, 4, 0)
        cls.instrument = Apparatus(cls.ctrl)
        cls.book = archive("M61-observer.json.gz")

    def test_relative_heights(self):
        report, bounds = Counts(3, 4, 0).closure()
        self.assertEqual(report["states"], closure(self.ctrl)["states"])
        self.assertEqual(self.ctrl.interval(9), (118, 134))
        for j, (a, b) in enumerate(bounds, 1):
            self.assertEqual(self.ctrl.interval(9*j), (a, b))
        for n in (1, 3, 9, 18):
            for high, v in enumerate(self.ctrl.limits(n)):
                path = self.ctrl.witness(v, high)
                self.assertEqual(len(path), sum(v))
                self.assertEqual(path[-1], self.ctrl.reader)

    def test_permission_locality(self):
        c = self.ctrl
        flags = 0
        for x in c.order*20:
            self.assertTrue(c.enabled(flags, x))
            self.assertTrue(c.enabled(flags ^ (((1 << len(c.pairs))-1) ^ c.flip[x]), x))
            flags ^= c.flip[x]
            self.assertTrue(c.enabled(flags, x, True))
        self.assertEqual(flags, 0)
        self.assertRaises(ValueError, Permits, 2, 4, 0)
        self.assertRaises(ValueError, Permits, 3, 4, 1)

    def test_local_buffer_permutation(self):
        for size in range(5):
            for old, d in product(range(1 << size), range(2)):
                new = record(old, d, size)
                self.assertEqual(record(new, d, size, True), old)
                if size:
                    self.assertEqual(new & 1, (old >> (size-1)) ^ d)

    def test_detector_adjoint(self):
        # Includes 00 and 11 blocks that do not carry a Hadamard denominator.
        q = prepare(self.ctrl, "1", "z", 2)
        for bits in ("100", "111"):
            q[self.ctrl.ring.entrance(0, bits), 2, 1, 1] = (3, 2, 1, 4)
        twice = mix(mix(q, 2, False), 2, True)
        self.assertEqual(twice, {k: tuple(2*y for y in z) for k, z in q.items()})

    def test_overlap_and_alias(self):
        rows = [pair(self.instrument, "1", "k1", 1, n, 2, 6) for n in range(4)]
        for n, case in enumerate(rows):
            self.assertEqual(case["fires"], [9, 18, 27, 36, 45, 54])
            self.assertEqual(case["runs"][0]["work"][0], 134)
            self.assertEqual(case["runs"][1]["work"][0], 119)
            self.assertEqual(case["cost"], [12+6*int(n > 0), 6*max(0, n-1)])
            self.assertEqual(probability(case["joint"][0], n)[0], [0, 0, 1])
        self.assertEqual(probability(rows[0]["joint"][3], 0)[0], [0, 0, 1])
        self.assertEqual(probability(rows[3]["joint"][3], 3)[0], [1, 0, 2])
        self.assertEqual(conditional_error(rows[3]["joint"][4], 3), [1, 0, 2])
        self.assertEqual(pair(self.instrument, "1", "k1", 3, 3, 2, 1)["joint"][0],
                         [1, [[9, 1, 0]]])

    def test_marker_start_and_absence(self):
        for i in range(9):
            row = experiment(self.instrument, "1", "k1", 0, 1, i, 3, True)
            self.assertEqual(row["fires"], [1+(i-3) % 9+9*k for k in range(3)])
        absent = pair(self.instrument, "1", "k1", 3, 3, "absent", 54)
        self.assertEqual(absent["active"], [0]*3)
        self.assertFalse(absent["joint"])
        self.assertRaises(ValueError, marker, 4, 9)

    def test_full_signal(self):
        row = pair(self.instrument, "1", "k1", 0, 3, "dense", 18)
        self.assertEqual(row["fires"], list(range(1, 19)))
        self.assertEqual(row["joint"], reduction(dict(row, layout=[3, 4, 0]), row["fires"]))
        self.assertIn([1, 8924, -512], row["joint"][15][1])

    def test_sharp_reordered_stops(self):
        for j, cuts in enumerate(self.book["extremes"], 1):
            cases = [experiment(self.instrument, "1", "k1", 1, 3, 2, j, True, planned=e["order"])
                     for e in cuts]
            self.assertEqual(cases[0]["joint"], cases[1]["joint"])
            self.assertLess(cases[0]["work"][-1], cases[1]["work"][-1])

    def test_forward_period(self):
        raw = parse(gzip.decompress(RAW.read_bytes()))
        for size, d in product(range(5), (0, 1)):
            self.assertEqual(period(size, d)["grid"], raw["matrix"][f"{size}/{d}"]["grid"])
            n = predicted(size, d, 9, 8)
            count, _ = check_columns(d, size, n)
            self.assertEqual(count, 512*(1 << size))
        self.assertEqual([predicted(r, 1, 9, 8) for r in range(7)], [24, 24, 24, 24, 48, 120, 24])
        self.assertEqual(predicted(0, 0, 8, 6), 2)

"""M69. Weak records, line boundaries and precise recovery obligations."""
from fractions import Fraction
import gzip
import unittest

from stlocal.evidence import check, parse
from stlocal.m69 import ARCHIVE
from stlocal.mask_criterion import no_hand, probabilities, rows, witness
from stlocal.mask_trial import build, RAW
from stlocal.protocol import ROOT
from stlocal.record_access import HARD, optimal
from stlocal.record_courier import design, path
from stlocal.tag_probe import inspect_mask, inspect_moments
from stlocal.tag_rail import initial, encounter, move
from stlocal.weak_records import interval
from tools.check_records import audit


class TestRecords(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = parse(gzip.decompress((ROOT/"results"/ARCHIVE).read_bytes()))

    def test_weak_memory_is_finite(self):
        with self.assertRaises(ValueError):
            interval((1, 2, 2))
        self.assertAlmostEqual(inspect_moments(self.data, 2048, "99/101")["gap"], 0.01196411)
        self.assertAlmostEqual(inspect_moments(self.data, 2048, "1/1")["gap"], 0.29272489)
        self.assertEqual(inspect_moments(self.data, 2048, "0/1")["Y2_over_n"], 1)
        self.assertGreater(inspect_moments(self.data, 32, "99/101")["gap"], 0.23)

    def test_blank_budget_and_inverse(self):
        for L in range(5):
            tag, seen = 1, set()
            for _ in range(2*(L+1)):
                seen.add(tag)
                nxt = move(tag, L)
                self.assertEqual(move(nxt, L, True, True), tag)
                tag = nxt
            self.assertEqual((tag, len(seen)), (1, 2*(L+1)))
        for record in (HARD, (3, 4, 5)):
            original = initial(1)
            q = original
            for _ in range(7):
                q = encounter(q, record, 1)
            for _ in range(7):
                q = encounter(q, record, 1, True, True)
            factor = (2*record[2]**2)**7
            self.assertEqual(q, {k: (x*factor, y*factor) for k, (x, y) in original.items()})

    def test_first_and_last_bits(self):
        self.assertEqual(optimal(8, 254)[0], 0)
        self.assertEqual(optimal(8, 3)[0], 1)
        self.assertEqual(optimal(8, 1)[0], Fraction(5, 16))
        self.assertEqual(witness(4, 1), [None, None, (4, 2)])
        self.assertEqual(inspect_mask(6, 9)["xor_indices"], [0, 3, 6])
        self.assertEqual(rows(6, 9), {0: 54, 3: 20, 6: 32})
        self.assertEqual(witness(6, 9), [73, None, None])
        self.assertRaises(ValueError, rows, 5, 4)
        self.assertRaises(ValueError, optimal, 4, 16)

    def test_access_probability_and_missing_hand(self):
        self.assertEqual(list(probabilities(1, 2, 13))[-1], (13, 3012, 2731, 8192))
        for a, b in ((1, 2), (1, 3), (3, 4)):
            _, full, lite, den = list(probabilities(a, b, 1024))[-1]
            self.assertAlmostEqual(full/den, a*a/(b*b-a*(b-a)), places=6)
            self.assertGreaterEqual(full, lite)
        low, high, scale = no_hand(1024)
        self.assertLess(high, scale)
        self.assertAlmostEqual(low/scale, 0.99951136)
        self.assertEqual(no_hand(1)[:2], (0, 0))

    def test_no_control_at_a_distance(self):
        layout = design(7, True)
        steps, sites = layout["program"], layout["sites"]
        self.assertEqual(len(steps), 79)
        self.assertRaises(ArithmeticError, path, 0, 1, steps, sites)
        for cut in range(7):
            y, k, phase, used = path(1 << 12, 0, steps, sites, blocked=cut)
            self.assertEqual(k, cut)
            self.assertEqual(path(y, k, steps[:used], sites, back=True), (1 << 12, 0, phase, used))

    def test_obstructions_and_foreign_path_sums(self):
        summary, data = build()
        check(data, parse(gzip.decompress(RAW.read_bytes())))
        self.assertEqual(summary["checks"]["new"], 8192)
        self.assertEqual(audit(), {"fresh": 456, "return": 288, "channel": 192,
                                   "minimal": 8191, "witnesses": 2107})

"""M68. Coin, pointer, aliasing and analytic checks without asymptotic rounding."""
from fractions import Fraction
import gzip
import unittest

from stlocal.count_chart import draw, DESTINATION
from stlocal.count_device import increment, totals, apply
from stlocal.count_probe import inspect
from stlocal.count_wave import bounds, densities, fold, start, step, reverse, sign
from stlocal.current_formulas import averages, audit_moments, masses, verify_counts
from stlocal.evidence import parse
from stlocal.m68 import ARCHIVE
from stlocal.protocol import ROOT
from tools.check_counts import audit


class CountWave(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = parse(gzip.decompress((ROOT/"results"/ARCHIVE).read_bytes()))

    def test_count_rate_depends_on_preparation(self):
        first = inspect(self.data, 1024, 0)
        second = inspect(self.data, 1024, 2)
        self.assertAlmostEqual(first["unwrapped_mean_per_return"], 7.6462800618)
        self.assertAlmostEqual(second["unwrapped_mean_per_return"], 7.3537199382)
        self.assertGreater(second["unwrapped_sd_per_return"], 0.22)
        self.assertEqual(first["every_visit_tag_sd"], 1/64)
        self.assertEqual(totals([3, 4, 0, "0"]), [8, 8])
        self.assertEqual(totals([6, 8, 21, "01011"]), [11, 10])

    def test_first_alias_changes_the_matter_before_the_distribution(self):
        report = inspect(self.data, 4, 0, size=4, distribution=True)
        self.assertFalse(report["incorrect_to_fold_probabilities_here"])
        self.assertEqual(report["first_B_error_through_64"], 4)
        self.assertEqual(report["first_distribution_error_through_64"], 5)
        self.assertEqual(report["Pr_B1"], "1/2")
        self.assertEqual(report["cyclic_position"][3], "5/8")
        self.assertEqual(self.data["line"]["0"]["B"][3][0], 14)

    def test_pulse_reversal_and_summed_windings(self):
        for k in range(4):
            line = start(3)
            ring = start(3, 3)
            for n in range(1, 18):
                nxt = step(line, line=True)
                end = step(ring, k)
                self.assertEqual(reverse(nxt, line=True), line)
                self.assertEqual(reverse(end, k), ring)
                self.assertEqual(end, fold(nxt, k, 3))
                densities(end, 2 << n)
                line, ring = nxt, end
            self.assertEqual(list(masses(3, 3, k, 17))[-1], densities(end, 2 << 17)[1][0])
        with self.assertRaises(ArithmeticError):
            reverse([(1, 0, 0, 0)])
        with self.assertRaises(ValueError):
            start(2, 0)

    def test_analytic_and_ripple_boundaries(self):
        self.assertEqual([sign(a, b) for a, b in ((0, 0), (1, -1), (-1, 1), (-2, 1), (3, -2))],
                         [0, -1, 1, -1, 1])
        self.assertEqual(averages(4), [[Fraction(7, 24), 0]]*4)
        self.assertEqual(averages(1)[1], [Fraction(1, 3), Fraction(1, 3)])
        self.assertEqual(bounds(1, 4, 0, 4, 0), [True, True])
        self.assertEqual(bounds(16, 32, 0, 0, 0), [False, False])
        self.assertEqual(apply(16383, increment(14)), 0)
        self.assertEqual(len(increment(14)), 36)

    def test_foreign_reconstructions(self):
        self.assertEqual(audit_moments(self.data["line"], 1024), 4096)
        self.assertEqual(verify_counts(self.data), (96, 15360))
        self.assertEqual(audit(), {"surfaces": 1872, "path_terms": 425152,
                                   "moments": 192, "increments": 32766})
        self.assertEqual(draw(self.data), DESTINATION.read_bytes())

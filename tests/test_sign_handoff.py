"""M70. Separate missing information, inferred sign and physical handoff."""
from fractions import Fraction
import gzip
import shutil
import subprocess
import unittest

from stlocal.evidence import check, parse
from stlocal.m19 import archive
from stlocal.m70 import ARCHIVE
from stlocal.protocol import ROOT
from stlocal.scan_trial import RAW, build
from stlocal.sign_learning import choose, fits, rank_law, signatures
from stlocal.sign_ports import calibrate, projection, stimulus, support
from stlocal.sign_probe import inspect, read_local
from stlocal.sign_reader import hardware, route
from stlocal.sign_scan import automaton, fixed, scan, signals
from tools.check_sign_tables import audit


class TestSignHandoff(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = archive(ARCHIVE)

    def test_loss_from_fold_not_from_unavailable_information(self):
        self.assertIsNotNone(support(4, 1)["unrestricted_conflict"])
        self.assertIsNone(support(9, 153)["unrestricted_conflict"])
        self.assertEqual(inspect(self.data, 9, 153)["opposite_signs_same_four_bits"], [0, 294])
        self.assertEqual(inspect(self.data, 4, 1)["reason"], "insufficient access")
        self.assertRaises(ValueError, support, 4, 3)
        self.assertFalse(fixed(6, 9, (2, 4, 6)))

    def test_blind_plus_calibration_and_error_probabilities(self):
        actual = calibrate(projection(stimulus(6, 0), 6, 9))
        self.assertEqual(sorted(actual), [0, 3, 17, 18])
        self.assertEqual(fits(actual), [9, 11, 13, 15])
        self.assertEqual(choose(signatures([0, 17])), 8)
        self.assertIsNone(choose(signatures([0, 1])))
        self.assertEqual(Fraction(*rank_law(0, 5)["pass"]), Fraction(1, 32))
        self.assertEqual(Fraction(*rank_law(1, 2)["pass"]), Fraction(7, 16))
        self.assertLess(Fraction(*rank_law(4, 14)["pass"]), Fraction(1, 1024))

    def test_solo_and_connected_are_separate(self):
        for engine in ("IC-S", "IC-P", "reversible"):
            report = inspect(self.data, 6, 9, engine)
            self.assertEqual(report["first"]["index_from_zero"], 21)
            self.assertEqual(report["accepted"]["index_from_zero"],
                             21 if engine == "reversible" else 23)
            typed = inspect(self.data, 6, 9, engine, "fit_typed")
            self.assertEqual(typed["cost"]["tickets"], 1)
            self.assertEqual(typed["first"]["bad_on_support"], dict(tap=0, right=0, chain=0))
        case = inspect(self.data, 6, 9, "IC-P")
        self.assertEqual(case["witness"]["rows"][0][0], "garbage or wrong cell accounting")

    def test_signal_only_reader_and_interrupted_prefixes(self):
        ref = automaton()
        hw = hardware(ref)
        for n, mask, e, value in ((4, 1, 2, 3), (6, 9, 2, 2), (6, 9, 4, 1),
                                  (9, 153, 0, 1), (9, 153, 294, 2)):
            raw = signals(n, mask, e)
            self.assertEqual(scan(ref, *raw), value)
            self.assertEqual(route(hw, [raw])[0], [value])
            for j in range(n):
                self.assertEqual(route(hw, [raw], j)[0], [0])
        self.assertEqual(read_local("??0??0", 1)["decision"], "phase flip")
        self.assertEqual(read_local("???0", 1)["decision"], "ambiguous")
        self.assertRaises(ValueError, read_local, "????", 1)

    def test_local_truth_tables_and_external_alphabets(self):
        summary, raw = build()
        check(raw, parse(gzip.decompress(RAW.read_bytes())))
        self.assertEqual(summary["cohorts"]["holdout"]["full"], 300)
        self.assertEqual(summary["checks"]["local_rows"], 66560)
        self.assertEqual(audit(), dict(layouts=2300, hidden_words=3776416, shots=97603,
                                      decisions=39780))

    @unittest.skipUnless(shutil.which("node"), "physical cross-check needs Node.js")
    def test_foreign_graph_replay(self):
        subprocess.run(["node", "tools/check_signs.cjs"], check=True, cwd=ROOT)

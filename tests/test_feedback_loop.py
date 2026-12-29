"""M54 actual chord, observed event count, intervention and channel checks."""
from copy import deepcopy
from hashlib import sha256
import gzip
import unittest

from stlocal.chamber import Ring
from stlocal.edition import spec
from stlocal.evidence import check, parse, path_for
from stlocal.feedback_probe import probe, value
from stlocal.feedback_run import FirstPair, plans, trial, validate
from stlocal.feedback_stats import summary
from stlocal.feedback_witness import replay
from stlocal.m19 import archive
from stlocal.splice_run import RAW, REPORT, protocol
from stlocal.splice_study import report
from tools.check_feedback import verify
from tools.check_splice import compare


class LoopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = spec("M54")
        cls.data = archive("M54-feedback.json.gz")
        cls.cases = cls.data["cases"]
        cls.report = parse(path_for("M54").read_bytes())["result"]
        cls.raw = gzip.decompress(RAW.read_bytes())
        cls.supp = parse(cls.raw)

    def test_response_and_all_ablations(self):
        data = self.cases["2/4/0/7"]["effects"]["z/0"]
        row = data["base"]["pairs"][0]
        self.assertEqual([value(row["chord"], str(j)) for j in range(4)], ["1/2", "0", "1/2", "1"])
        self.assertEqual(value(row["F1"], "3"), "2")
        self.assertEqual(value(row["F2"], "3"), "1")
        self.assertEqual(value(row["C"], "mixed"), "2")
        for cut in ("tag", "swap", "matter", "shape"):
            for r in data[cut]["pairs"]:
                self.assertEqual(r["chord"][2:4], [0, 0])

    def test_permit_cost_and_activated_counts_differ(self):
        dev = self.cases["2/4/0/7"]
        events = dev["schedules"][0]["forward"]
        self.assertEqual(sum(x == 8 for x, _, _ in events), 25)
        rows = deepcopy(dev["effects"]["k1/0"]["base"])
        validate(rows["pairs"], rows["detector"])
        rows["pairs"][0]["F2"] = [2, 2, 0, 0, 1]
        with self.assertRaisesRegex(ArithmeticError, "event budget"):
            validate(rows["pairs"], rows["detector"])

    def test_independent_and_complete_counts(self):
        counts = verify(self.cases, self.cfg)
        self.assertEqual(counts["matrices"], 40960)
        self.assertEqual(counts["base"], 125)
        for name in ("tag", "swap", "matter", "shape"):
            self.assertEqual(counts[name], 0)
        for name, v in summary(self.cases, self.cfg).items():
            check(v, self.report[name])
        with self.assertRaisesRegex(ValueError, "coverage"):
            verify({}, self.cfg)

    def test_explicit_entrance(self):
        key, prep, index = self.report["observations"]["chord"]["base"]["first_contrast"]
        self.assertEqual(index, 1)
        sample = replay(Ring(2, 4), 0, 7, 5, prep, self.cases[key]["effects"][prep])
        check(sample, self.data["direct"])

    def test_pin_changes_only_one_choice_then_feedback_propagates(self):
        data = probe(splice=True, trace=True)
        self.assertEqual(data["timeline"][:2], [[9, 7, 0, -1], [12, 8, 0, -1]])
        a, b = data["first_0"], data["first_1"]
        self.assertEqual(data["unforced"], a)
        self.assertEqual([v["pairs"][1]["u"] for v in (a, b)], ["1/4", "1/4"])
        self.assertEqual([v["pairs"][1]["chord"] for v in (a, b)], ["3/4", "1/4"])
        self.assertEqual([v["detector"][13]["left"] for v in (a, b)], ["1437/4096", "1149/4096"])
        for cut in ("clock", "feedback", "clock_feedback"):
            data = probe(control=cut, splice=True)
            a, b = data["first_0"], data["first_1"]
            self.assertEqual(a["detector"], b["detector"])
            self.assertEqual([row["chord"] for row in a["pairs"][1:]],
                             [row["chord"] for row in b["pairs"][1:]])

    def test_certain_later_port(self):
        device = probe(2, 5, 20, 7, "k1", 0, "0", splice=True)
        self.assertEqual([device[key]["detector"][7]["left"] for key in ("first_0", "first_1")], ["1", "0"])

    def test_splice_data_and_commutation(self):
        result = parse(REPORT.read_bytes())
        self.assertEqual(result["raw_sha256"], sha256(self.raw).hexdigest())
        check(report(self.supp), result)
        self.assertEqual(result["after_observation"]["feedback_different"], 0)
        self.assertEqual(result["after_observation"]["none_different"], 2048)
        totals = compare(self.cases, self.supp, self.cfg, protocol()["controls"])
        self.assertEqual((totals["runs"], totals["effects"], totals["consistent"]), (512, 40960, 12800))

    def test_orders_and_controls_beyond_archive(self):
        ring = Ring(3, 5)
        board, paths = plans(ring, 9, 2)
        for pin in (0, 1):
            d = trial(board, paths, 9, 7, "k1", 3, "feedback", pin)
            self.assertEqual(value(d["pairs"][0]["chord"], "2"), str(pin))
        with self.assertRaises(ValueError):
            FirstPair(0, pin=2)
        with self.assertRaises(ValueError):
            probe(control="shape", splice=True)
        with self.assertRaises(ValueError):
            probe(t=3, site=6)
        with self.assertRaises(ValueError):
            plans(ring, 9, 0)

"""M58. Verify the reader without trusting precomputed HTML or requiring a browser."""
from fractions import Fraction as Q
import unittest

from stlocal.batch import prerequisites
from stlocal.edition import spec
from stlocal.evidence import parse, path_for, publications
from stlocal.m19 import archive
from stlocal.observatory_physics import compact, history, sources
from stlocal.protocol import ROOT
from tools.check_seventh import audit


class TestObservatory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = archive("M58-observatory.json.gz")
        cls.book = data["book"]
        cls.evidence = data["audit"]
        cls.summary = parse(path_for("M58").read_bytes())

    def test_bound_history(self):
        self.assertEqual(prerequisites("M58"), {f"M{n}" for n in range(1, 58)})
        self.assertEqual(audit(), dict(files=48, histories=13080, calls=7680,
                                       classes=96, conditions=162))

    def test_reader_from_raw(self):
        path = ROOT/spec("M58")["reader"]["path"]
        derived = publications("M58", self.summary)
        self.assertEqual(derived, {path: path.read_bytes()})
        self.assertRaises(ValueError, publications, "M58", self.summary,
                          {"M58-observatory.json.gz": b"{}"})
        for fragment in (b"@@DATA@@", b"http://", b"https://", b"localStorage", b"fetch("):
            self.assertNotIn(fragment, derived[path])

    def test_consistent_cuts(self):
        cuts = self.book["record"]["2/4/0/7"]
        self.assertEqual([x[0] for x in cuts[:2]], [3, 15])
        self.assertEqual(sources(cuts[2]["z/0"][0][0]), (Q(1, 2), 1, Q(1, 2), 0, Q(1, 2)))
        self.assertEqual(self.evidence["history"]["m52_equal"], 768)
        self.assertEqual(self.evidence["feedback"]["m53_equal"], 512)
        self.assertRaises(ArithmeticError, sources, [0, 0, 0, 0, 0])

    def test_distinct_services(self):
        memory, settings, routes = self.book["history"]["2/4/4/6"]
        self.assertEqual(memory, [9, 9, 36, 8])
        self.assertNotEqual(routes[0][1], routes[1][1])
        row = settings["k1/0"][7]
        self.assertEqual([sources(m)[3] for m in row[:3]], [Q(55, 64), Q(21, 64), Q(55, 64)])
        self.assertEqual(sum(sources(m)[3] for _, m in row[-1]), 1)
        before = archive("M52-records.json.gz")
        broken = archive("M53-histories.json.gz")
        item = next(iter(broken.values()))
        item["routes"][0]["memory"]["hops_each_way"] += 1
        self.assertRaises(ValueError, history, broken, before)

    def test_pair_order(self):
        pins = self.book["feedback"]["pins"]
        self.assertEqual([pins["2/4/0/7"]["n"], pins["2/5/20/7"]["n"]], [10, 11])
        self.assertEqual([pins["2/5/20/7"]["writes"][7], pins["2/5/20/7"]["opened"][3]],
                         [76, 106])
        traces = self.evidence["feedback"]["traces"]
        self.assertEqual(traces["2/4/0/7"]["base"]["differences"], [14, 15])
        self.assertEqual(traces["2/5/20/7"]["base"]["differences"], [8])
        for item in traces.values():
            for mode in ("feedback", "clock", "clock_feedback"):
                self.assertEqual(item[mode]["differences"], [])
        original = archive("M54-feedback.json.gz")["cases"]["2/4/0/7"]["effects"]["k1/1"]["base"]
        original["pairs"][0]["F1"] = [0, 0, 0, 0, 1]
        self.assertRaises(ValueError, compact, original)

    def test_questions(self):
        d = self.book["identify"]
        lookup = lambda k, i: Q(d["table"][k][i], d["scale"])
        self.assertEqual((lookup("none:0001", 0), lookup("none:0001", 72)), (Q(7, 16), Q(3, 16)))
        self.assertTrue(all(col[84] == col[96] for col in d["table"].values()))
        self.assertEqual(self.evidence["identify"]["threshold"], "27/512")
        self.assertEqual(self.evidence["identify"]["equivalent"], 36)

    def test_delivery(self):
        g = self.book["wiring"]
        orig, flipped = g["samples"]["100"]["cases"]["IC-S"]["right"]
        self.assertEqual([orig[0], flipped[0]], [0, 0x808])
        self.assertEqual(orig[1][3][2][:2], [5, 7])
        self.assertEqual(flipped[1][3][2][:2], [4, 6])
        self.assertEqual(len(self.evidence["wiring"]["prefixes"]), 126)
        price = self.book["pricing"]
        q = Q(25927, 33936)
        charges = [a+q*b for a, b, *_ in price["grid"]["repeat/uniform/62/large"]["runs"]]
        self.assertEqual({k for k, v in zip(price["labels"], charges) if v == min(charges)},
                         {"groups/no_book:lru", "shortest:one"})
        self.assertEqual(self.evidence["pricing"]["fixed_without_loss"], 9)


if __name__ == "__main__":
    unittest.main()

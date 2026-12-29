"""Independent M55 re-evaluation, complete error policies, and adverse replies."""
from copy import deepcopy
from fractions import Fraction
import gzip
from unittest import TestCase

from stlocal import adaptive_study, cover_replay, margin_study
from stlocal.edition import spec
from stlocal.evidence import canonical, check, parse, path_for
from stlocal.m55 import evaluate
from stlocal.protocol import ROOT
from stlocal.question_margin import decode
from stlocal.question_model import quantize
from stlocal.question_oracle import oracle
from stlocal.question_probe import compare, interrogate
from stlocal.question_study import bound
from stlocal.question_tree import walk
from tools import check_adaptive, check_margin, check_questions


class Questions(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = spec("M55")
        cls.fixed = cls.cfg["queries"]["initial"]
        cls.book, cls.plans = margin_study.load()
        cls.raw = parse(gzip.decompress((ROOT/"results/M55-questions.json.gz").read_bytes()))
        cls.result = parse(path_for("M55").read_bytes())["result"]
        cls.margin = parse(margin_study.REPORT.read_bytes())
        cls.cover = cover_replay.certificate()
        cls.game = adaptive_study.certificate()

    def test_reconstruct_reports(self):
        got, stored = evaluate(self.book, self.cfg, self.raw["runs"], self.result["counts"])
        check(got, self.result)
        check(stored, self.raw)
        self.assertEqual(got["groups"], {"initial": 3, "passive": 40, "no_launch": 40, "all": 96})
        self.assertEqual(got["pairs"], {"separated": 7104, "proved": 36, "max_shortest": 8})
        exact = got["precision"]["exact"]
        self.assertEqual(exact["smallest_gap"], "1/2048")
        self.assertEqual(exact["shots_99"]["max"], 93716592)

    def test_independent_frequency_calculation(self):
        result = check_questions.check(self.book, self.cfg, self.raw)
        self.assertEqual(result["predictions"], 48600)
        self.assertEqual(result["physical"], 2916)
        self.assertEqual(result["leaves"]["1"], 75)
        self.assertEqual(result["leaves"]["0"], 96)

    def test_sealed_physical_witness(self):
        proof = self.book["witness"]
        self.assertEqual(proof["ids"], [0, 72])
        names = [self.book["targets"][i] for i in proof["ids"]]
        for name in names:
            self.assertEqual([oracle(name, q) for q in proof["passive"]],
                             ["1/2", "3/4", "5/8", "7/16"])
        self.assertEqual([oracle(name, proof["question"]) for name in names], ["7/16", "3/16"])
        self.assertEqual(compare(self.book, 0, 72)["first_exact"], "none:0001")
        self.assertEqual(oracle("base/z/0/1/L", "L:0"), "1")
        self.assertEqual(oracle("base/z/0/1/L", "R:0"), "1/2")
        with self.assertRaises(ValueError):
            oracle(names[0], "L:02")

    def test_ties_and_non_nested_displays(self):
        self.assertEqual(quantize("1/4", 1), "1")
        self.assertEqual(quantize("1/2", 0), "1")
        self.assertEqual(quantize("3/4", 1), "2")
        row = compare(self.book, 9, 21, 1, "none:00000010")
        self.assertEqual(row["first_exact"], "none:00000001")
        self.assertIsNone(row["first_display"])
        self.assertEqual(row["physical"]["none:00000010"]["display"], ["1/2"]*2)
        self.assertEqual(compare(self.book, 9, 21, 0)["first_display"], "none:00000010")
        self.assertEqual(self.result["precision"]["1"]["lost_pairs"], 54)

    def test_unknown_target_gets_only_requested_questions(self):
        first = interrogate(self.book, replies={})
        self.assertEqual(first["next"], "none:0")
        trace = interrogate(self.book, target=84)
        self.assertEqual(list(trace["labels"]), ["84", "96", "108"])
        self.assertEqual(interrogate(self.book, replies=dict(trace["transcript"])), trace)
        with self.assertRaises(ValueError):
            interrogate(self.book, replies={"none:00": "3/4"})
        with self.assertRaises(ValueError):
            interrogate(self.book, target=-1)
        with self.assertRaises(ValueError):
            interrogate(self.book, target=0, question="none:111")
        with self.assertRaises(ValueError):
            walk(self.book["trees"]["exact"], lambda _: "7/9")

    def test_panel_centers_intervals_and_graph_data(self):
        measurements = parse(gzip.decompress(margin_study.RAW.read_bytes()))
        check(margin_study.check_panels(self.book, self.plans, measurements), self.margin)
        self.assertEqual(self.margin["physical_replays"], 4800)
        self.assertEqual(self.margin["hardest"], [15, 51])
        self.assertEqual(self.margin["critical"], "27/512")
        self.assertEqual(self.margin["panels"]["weighted"]["shots"], 52562)
        self.assertEqual(bound(None, 6), 1)
        self.assertEqual(bound(Fraction(27, 256), 29), 2338)
        policy = "uniform"
        queries = self.plans["panels"][policy]["queries"]
        points = {q: self.margin["midpoints"][q] for q in queries}
        self.assertIsNone(decode(self.book, self.plans, policy, points))
        points.pop(next(iter(points)))
        with self.assertRaises(ValueError):
            decode(self.book, self.plans, policy, points)

    def test_fixed_panel_lower_bounds(self):
        stats = check_margin.verify(self.book, self.margin, self.cover, self.fixed)
        self.assertEqual([stats["minimum"], stats["visits"]], [29, 270])
        self.assertEqual(stats["certificate_nodes"], [21, 129])
        data = cover_replay.replay(self.book, self.plans, False)
        self.assertEqual(data, gzip.decompress(cover_replay.EXTRA.read_bytes()))
        self.assertEqual(sum(map(len, parse(data))), 480)
        bad = deepcopy(self.cover)
        bad["panel"].pop()
        with self.assertRaises(ValueError):
            check_margin.verify(self.book, self.margin, bad, self.fixed)

    def test_infeasible_certificate_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "infeasible dual"):
            check_margin.prove([1, [[1, 2, 2]]], {(1, 2): 1}, [1], {0: 1}, 1, dominance=True)
        with self.assertRaisesRegex(ValueError, "budget leaf"):
            check_margin.prove([], {(1, 2): 1}, [1], {0: 1}, 1, dominance=False)

    def test_interactive_tolerance(self):
        trace = interrogate(self.book, target=9, adaptive=10)
        self.assertIn("9", trace["labels"])
        partial = dict(trace["transcript"][:-1])
        again = interrogate(self.book, replies=partial, adaptive=10)
        self.assertEqual(again["next"], trace["transcript"][-1][0])
        with self.assertRaises(ValueError):
            interrogate(self.book, replies={"none:0": "1/4"}, adaptive=10)
        with self.assertRaises(ValueError):
            interrogate(self.book, target=0, precision=0, adaptive=10)

    def test_adaptive_certificates(self):
        report = check_adaptive.verify(self.book, self.fixed, self.game)
        self.assertEqual(report["minimum_visits"], 42)
        self.assertEqual(report["excluded"], [[8, 81], [9, 57], [10, 42]])
        self.assertEqual([row[:2] for row in report["upper"]], [[9, 58], [10, 43], [11, 42]])
        self.assertEqual(len(self.game["policies"]), 3)

    def test_bad_adaptive_proofs(self):
        machine = check_adaptive.Game(self.book, Fraction(27, 256), self.fixed)
        with self.assertRaisesRegex(ValueError, "circular"):
            machine.refute([["3", 2, 5, [0]]])
        with self.assertRaisesRegex(ValueError, "unjustified"):
            machine.refute([["3", 1, 15, []]])
        altered = deepcopy(self.game["policies"][-1])
        altered["actions"].pop(next(iter(altered["actions"])))
        with self.assertRaisesRegex(ValueError, "uncovered"):
            machine.policy(altered)

    def test_adaptive_archive(self):
        observer = adaptive_study.Observer(self.book, self.game)
        doc = adaptive_study.replay(self.book, observer, False)
        self.assertEqual(canonical(doc), gzip.decompress(adaptive_study.ADDITIONS.read_bytes()))
        self.assertEqual(doc["center_and_offsets"], 1080)
        self.assertTrue(all(row["shots"] < 52562 for row in doc["worst"]))

"""M71. Check proof hits, terminal markers, latent prices and early stopping."""
from fractions import Fraction
import gzip
from itertools import product
import unittest

from stlocal.anytime_trial import build, RAW
from stlocal.binding_cache import INDEX, ONLINE, STATES, bill, requests, stream
from stlocal.binding_optimal import abundant, oracle
from stlocal.binding_probe import inspect, load
from stlocal.evidence import check, parse
from stlocal.sign_catalog import costs, palette, reachable
from tools.check_bindings import audit, optimum


class TestPairedStorage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.primary = load(False)
        cls.adjusted = load(True)

    def test_calibration_and_live_service_are_distinct(self):
        args = ("new", "burst", 100, 5, 2, 1, "proof")
        cheap = inspect(self.primary, *args)
        rank = inspect(self.adjusted, *args)
        self.assertEqual(cheap["tariff_totals"]["proof"], 290982)
        self.assertEqual(cheap["tariff_totals"]["image"], 1318481)
        self.assertEqual(cheap["prices_before_hint"]["negative_hits"], 19)
        self.assertEqual(cheap["prices_before_hint"]["shots"], 197)
        self.assertEqual(rank["prices_before_hint"]["shots"], 27)
        self.assertEqual(rank["tariff_totals"]["proof"], 142685)
        for name in ("refused", "delivered", "proof_hits", "execution", "installation"):
            self.assertEqual(cheap["prices_before_hint"][name], rank["prices_before_hint"][name])

    def test_no_free_prefetch_or_invalid_retirement(self):
        tasks = self.primary[0]["prior"]["tasks"]
        live = INDEX[(0, 0, 0, 0, 1)]
        too_high = INDEX[(2, 0, 0, 0, 0)]
        job = [(0, 1900, 5), (4, 20000, 20)]
        self.assertRaises(ValueError, bill, tasks, job, [live, 0], 8, 2)
        self.assertRaises(ValueError, bill, tasks, job, [too_high, 0], 2, 2)
        self.assertRaises(ValueError, bill, tasks, job, [0, live], 8, 2)
        self.assertEqual(len(STATES), 162)

    def test_online_prefix_does_not_depend_on_avoided_samples(self):
        pack = self.primary[0]["prior"]
        tasks = pack["tasks"]
        for mode in ONLINE:
            left = stream(mode, iter([1, 1, 3, 4, 0, 0]), tasks, 5, 2)
            right = stream(mode, iter([1, 1, 3, 4, 4, 2, 1]), tasks, 5, 2)
            self.assertEqual(left[:4], right[:4])

    def test_no_lookahead_bound_and_interval_replay(self):
        pack = self.primary[0]["new"]
        tasks = pack["tasks"]
        jobs = requests(pack, "mixed", 100)
        for b, r in product((2, 4, 6, 14, 19), (1, 16, 99, 2400)):
            fees, plan = oracle(tasks, jobs, b, r)
            self.assertEqual(fees, bill(tasks, jobs, plan, b, r)["total"])
            self.assertEqual(fees, optimum([(i, c, tasks[i]) for i, c, _ in jobs], b, r))
            if b == 19:
                self.assertEqual(fees, abundant(tasks, jobs, r))
        for rank in (False, True):
            self.assertEqual(audit(rank), {"packing": 720, "steps": 230400})

    def test_rank_and_promise_failure(self):
        family, automaton = reachable()
        self.assertEqual(len(automaton["states"]), 498)
        self.assertEqual(len(family), 52)
        standards, clique = palette(family)
        self.assertEqual(len(clique), len(standards))
        self.assertEqual(len(clique), 9)
        self.assertIn(tuple(range(32)), family)
        for item in costs(family):
            coupon, full, known = map(Fraction, item["expect"])
            self.assertLessEqual(known, full)
            self.assertLessEqual(full, coupon)
            if len(item["pairs"]) == 16:
                self.assertEqual(full, Fraction(194, 35))
        summary, raw = build()
        self.assertEqual(summary["catalogue"]["fault"], {"pairs": [0, 17], "unsafe_mask": 2})
        check(raw, parse(gzip.decompress(RAW.read_bytes())))

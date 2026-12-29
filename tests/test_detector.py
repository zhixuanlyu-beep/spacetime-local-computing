"""M52. Autonomous station, which-input control, independent sweeps and online law."""
from copy import deepcopy
import unittest

from stlocal.chamber import Ring
from stlocal.detector_probe import probe
from stlocal.detector_runs import prepare, trial
from stlocal.edition import spec
from stlocal.evidence import check, parse, path_for
from stlocal.first_record import experiment, law, online
from stlocal.local_issuer import Issuer
from stlocal.m19 import archive
from stlocal.m52 import census
from stlocal.protocol import ROOT
from stlocal.pulse_order import SHARED
from stlocal.record_fronts import extremes
from stlocal.record_station import basis_check, column, effect, incident, readings, scatter
from tools.check_detector import inventory, verify
from tools.check_first_record import compare


class LocalRecord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = archive("M52-records.json.gz")
        cls.cfg = spec("M52")["geometry"]
        cls.report = parse(path_for("M52").read_bytes())["result"]

    def test_all_basis_states_and_reverse_order(self):
        self.assertEqual(basis_check(), 32)
        self.assertEqual(column(1, 0, 0, False, True),
                         ((1, 0, 1, 1, 1), (0, 1, 0, 1, -1)))
        self.assertEqual(column(1, 1, 1, True, True), ((1, 1, 0, 2, 0),))
        with self.assertRaises(ValueError):
            column(0, 2, 0, False, True)

    def test_no_permit_no_change(self):
        ring = Ring(2, 4)
        packet = incident(ring, 0, "z", 1)
        wait, degree = scatter(ring, packet, 7, True)
        self.assertEqual((wait, degree), ({s: {0: (2, 0)} for s in packet}, 2))
        with self.assertRaises(ArithmeticError):
            scatter(ring, packet, 7, True, expect=1)
        with self.assertRaises(ArithmeticError):
            effect(packet, packet, 1)

    def test_nonadjacent_visibility_and_controls(self):
        counts = probe(2, 4, 0, 7, 1, trace=True)
        self.assertEqual(counts["forward"][-1], (7, SHARED))
        self.assertEqual(counts["readings"][0]["quarter_turns"], ["1/2", "1", "1/2", "0"])
        self.assertEqual(counts["first_prediction"], [1, 1, 0, -1, 2])
        for kw in ({"tag": True}, {"swap": True}):
            rows = probe(2, 4, 0, 7, 9, **kw)["readings"]
            for row in rows:
                self.assertEqual(row["quarter_turns"], [row["mixture"]]*4)

    def test_distinct_causal_cuts_and_direct_propagation(self):
        board, routes = prepare(Ring(2, 4), 0, 7, self.cfg)
        self.assertEqual([r.stops[0] for r in routes], [3, 15])
        self.assertTrue(all(r.stats()["different_inverse"] for r in routes))
        got = trial(board, 0, 0, 7, routes, "z", 1, explicit=True)
        self.assertEqual(got, self.records["2/4/0/7"]["effects"]["z/1"])
        self.assertNotEqual(got["scatter"][7], self.records["2/4/0/7"]["effects"]["z/0"]["scatter"][7])

    def test_no_response_at_first_is_not_a_certificate(self):
        cfg = (2, 4, 4, 7, 4)
        readings = probe(*cfg)["readings"]
        for row in readings[:3]:
            self.assertEqual(len(set(row["quarter_turns"])), 1)
        self.assertEqual(readings[3]["quarter_turns"], ["21/32"]*2 + ["13/32"]*2)

    def test_reversed_fringe_with_right_sample(self):
        for switch, vals in (("zero", ["1/2"]*4), ("plus", ["1/2", "1", "1/2", "0"]),
                             ("minus", ["1/2", "0", "1/2", "1"])):
            row = probe(2, 4, 8, 7, 1, switch)["readings"][0]
            self.assertEqual(row["quarter_turns"], vals)
            self.assertEqual(row["effect"], law(4, 4, 2, switch))

    def test_unplanned_orders(self):
        for seed, site in ((0, 7), (13, 7), (11, 6)):
            board = Issuer(Ring(2, 4), 0)
            doc = self.records[f"2/4/{seed}/{site}"]["effects"]["k1/1"]
            for policy in ("low", "high", "first", "defer"):
                hits, _, _ = online(board, seed, site, "k1", 1, "zero", policy, 9)
                self.assertEqual([z for _, z in hits], doc["scatter"])

    def test_online_interventions(self):
        check(experiment(), parse((ROOT/"benchmarks/M52-first.json").read_bytes()))
        self.assertEqual(compare(4, 6), {"words": 56, "sites": 192,
                                       "zero": 18, "plus": 36, "minus": 36})

    def test_independent_fourier_counts(self):
        self.assertEqual(set(self.records), inventory(self.cfg))
        counts = verify(self.records, 9)
        self.assertEqual((counts["scatter"], counts["swap"]), (5904, 5904))
        self.assertEqual((counts["devices_responding"], counts["loses_response"]), (121, 55))
        check({"local_basis_checks": 32, **census(self.records)}, self.report)

    def test_missing_and_changed_observations(self):
        key = "2/4/0/7"
        group = deepcopy(self.records[key])
        group["effects"]["z/0"]["scatter"][0][3] = 1
        with self.assertRaisesRegex(ValueError, "different effect"):
            verify({key: group}, 9)
        del group["effects"]["k1/1"]
        with self.assertRaisesRegex(ValueError, "missing setting"):
            verify({key: group}, 9)

    def test_reject_bad_frontiers_positions_and_forecasts(self):
        ring = Ring(2, 4)
        with self.assertRaises(ValueError):
            extremes(Issuer(ring, 0), ring.entrance(0), ring.a.fast, 2)
        for args in ((2, 4, 16, 6, 1), (2, 3, 0, 6, 1), (2, 4, 0, 7, 0)):
            with self.assertRaises(ValueError):
                probe(*args)
        with self.assertRaises(ValueError):
            law(4, 8, 2, "zero")
        with self.assertRaises(ArithmeticError):
            readings([1, 1, 0, 2, 2])

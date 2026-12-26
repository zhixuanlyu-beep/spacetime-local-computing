"""M29 exact clocks, finite boundary limits, local histories and controls."""
from collections import Counter
from dataclasses import replace
from unittest import TestCase

from stlocal.cut_orders import (OUTPUT as CUTS, calibrated, certificate, conflicts, ideals, precedences, rule)
from stlocal.dyadic import Capacity
from stlocal.evidence import check, parse
from stlocal.m29 import Library, relation
from stlocal.scale import (SETTINGS, chamber, continuation, entrance, maps, observe, optics,
                           prepare, restore)
from stlocal.scale_law import cumulative, law, prediction
from stlocal.scale_probe import query
from tools.check_scales import inputs, verify
from tools.retest_boundary import OUTPUT, report


class ScaleTests(TestCase):
    def test_independent_replay(self):
        verify(*inputs())

    def test_periodic_labels_and_capacity_retest(self):
        check(report(), parse(OUTPUT.read_bytes()))

    def test_local_rule_overlap_certificates(self):
        stored = parse(CUTS.read_bytes())
        check(calibrated(), stored["calibration"])
        for key, tally in stored["guards"].items():
            r, on = map(int, key.split("/"))
            check(conflicts(r, bool(on)), tally)
            self.assertEqual(sum(tally.values()), (2*r+1)*r)
        self.assertTrue(rule(20, True, 0).components.isdisjoint(rule(20, True, -3).components))
        self.assertIn(("b", -1), rule(20, True, -2).components)

    def test_layer_graphs_and_counts(self):
        _, _, raw = inputs()
        for key, facts in parse(CUTS.read_bytes())["dags"].items():
            r, on, index = map(int, key.split("/"))
            path = raw["trajectories"][index]
            measured, order = certificate(r, bool(on), path, path["forward"].count(0))
            check(measured, facts)
            self.assertNotIn(order, (path["forward"], path["alternate"]))
            if facts["events"] < 25:
                exact = ideals(precedences(r, bool(on), order))
                self.assertGreaterEqual(exact["orders"], int(facts["extension_lower_bound"]))

    def test_scaling_and_controls_from_graph(self):
        k = 5
        w = prepare(k, 8*k+4, 1, (0, 2, 2))
        for arm in (True, False):
            first = entrance(w, k, arm)
            branches = tuple(continuation(first, k, j) for j in (0, 1))
            for b in branches:
                self.assertTrue(all(relation(first, b, k).values()))
            for setting in SETTINGS:
                if (setting != "cut_matter") != arm:
                    continue
                for q in range(4):
                    self.assertEqual(optics(*maps(first, branches, setting), q)[0],
                                     law(k, 1, setting, q))

    def test_occupancy_and_orientation_are_distinct(self):
        x = [query(2, center=i) for i in range(4)]
        self.assertEqual([r["first_ticks"] for r in x], [(2, 2), (4, 2), (2, 2), (4, 2)])
        self.assertEqual(x[1]["quarter_prediction"], x[3]["quarter_prediction"])
        self.assertNotEqual(x[1]["quarter_prediction"], x[2]["quarter_prediction"])
        for intervention in ("cut_matter", "cut_clock", "equal_inner"):
            self.assertEqual(query(2, setting=intervention)["joint_quarters_00_01_10_11"],
                             (4, 0, 0, 0))

    def test_equal_distance_and_phase_aliases(self):
        a = query(4, center=1)
        b = query(4, center=0)
        self.assertNotEqual(a["first_ticks"], b["first_ticks"])
        self.assertEqual(a["joint_quarters_00_01_10_11"], b["joint_quarters_00_01_10_11"])
        self.assertEqual(query(2, setting="equal_outer")["first_ticks"], (4, 1))
        self.assertEqual(query(2, setting="equal_inner")["first_ticks"], (2, 2))

    def test_closed_halo_and_folded_witnesses(self):
        one = query(2, radius=13, seam=True)["branches"][0]
        self.assertFalse(one["ordinary_checks"]["sites"])
        self.assertTrue(one["ordinary_checks"]["totals"] and one["periodic_total_by_site"])
        small = query(2, radius=3, center=0)["branches"][0]
        self.assertFalse(small["ordinary_checks"]["totals"])
        self.assertTrue(small["ordinary_checks"]["sockets"])
        failed = query(2, radius=3)
        self.assertIn("failure", failed["branches"][0])
        self.assertNotIn("joint_quarters_00_01_10_11", failed)

    def test_no_remote_input_to_chamber(self):
        a = prepare(3, 28, 3)
        b = prepare(3, 34, 3, seam=True, load=True)
        self.assertEqual(chamber(entrance(a, 3).end, 25), chamber(entrance(b, 3).end, 25))
        with self.assertRaises(ValueError):
            chamber(a, 29)

    def test_bad_counts_wrong_budget_and_forbidden_firing(self):
        world = prepare(1, 12, 0)
        with self.assertRaises(Capacity):
            observe(world, 1, cap=0)
        for invalid in ({1: 256}, {-1: -1}, {13: 1}, {0: True}):
            with self.assertRaises(Capacity):
                restore(world, invalid)
        with self.assertRaises(ValueError):
            query(13)
        with self.assertRaises(ValueError):
            cumulative(3, 1)
        with self.assertRaises(ValueError):
            prediction(1, False, False, [-4])

    def test_independent_local_history_mutation(self):
        path = entrance(prepare(2, 20, 1), 2)
        lib = Library()
        index = lib.book(path)
        bad = {**lib.events[index], "alternate": path.alternate[::-1]}
        with self.assertRaises(ValueError):
            certificate(20, True, bad, 2)
        cut = replace(path, alternate=path.order)
        self.assertNotEqual(lib.book(cut), index)
        self.assertEqual(Counter(path.order), Counter(path.backward))

"""The actual edge guard, material flow, coherent transfers and local controller."""
from dataclasses import replace
from itertools import product
import unittest

from stlocal.chamber import Ring
from stlocal.chamber_checks import brute, ongoing, priority_check
from stlocal.chamber_field import (Setting, apply, certify, material_operator, operator, predicted,
                                   prepare, settings)
from stlocal.chamber_law import instructions, material_law, predicted_trajectory, restore
from stlocal.chamber_probe import probe
from stlocal.chamber_stream import definite
from stlocal.edition import spec
from tools.chamber_order import ideal_counts, order_spec
from tools.check_chambers import export, spectral


class Direction(unittest.TestCase):
    def test_physically_installed_chord_defers_center(self):
        r = Ring(3, 3)
        first = r.entrance(1 << 3)  # A fast station is a source
        a = r.a
        # Make the near slow station a source too.
        slow = r.move(first, a.slow, (0, 0))
        self.assertIsNotNone(slow)
        for h in (0, 1):
            ctrl = (h, 0)
            opened = r.move(slow, a.fast, ctrl)
            self.assertEqual(opened.chords[0], 1 if h else -1)
            after_w = r.move(opened, a.middle, ctrl)
            self.assertEqual(after_w.chords[0], 0 if h else -1)
            self.assertEqual(r.code(after_w, 0), 1)
            self.assertEqual(r.move(after_w, a.center, ctrl) is None, bool(h))
            self.assertEqual(r.move(after_w, a.middle, ctrl, True), opened)
            self.assertEqual(r.move(opened, a.fast, ctrl, True), slow)
        with self.assertRaises(ValueError):
            r.audit(replace(first, chords=(1, -1)))

    def test_all_ideals_against_independent_orders(self):
        for s, t, w in [(2, 2, 0), (2, 3, 6), (3, 4, 13)]:
            r = Ring(s, t)
            for h, b in product((0, 1), repeat=2):
                expected = ideal_counts(order_spec(f"{s}/{t}/{w}", [h], b))
                outcome = brute(r, r.entrance(w), (h, b), 2000)
                self.assertEqual(expected, {k: outcome[k] for k in expected})
                self.assertGreater(outcome["already_enabled_outside"], 0)
                self.assertGreater(outcome["diamonds"], 0)
        with self.assertRaises(OverflowError):
            brute(r, r.entrance(w), (0, 1), 1)

    def test_sampling_and_material_cycle(self):
        for t in range(2, 10):
            ring = Ring(4, t)
            for word in (0, 3, (1 << (t+2))-1):
                first = ring.entrance(word)
                law = material_law(ring, first)
                _, moved = predicted_trajectory(law, first.material, 1)
                self.assertEqual(restore(law["permutation"], moved), first.material)
                history, labels = predicted_trajectory(law, first.material, law["period"])
                self.assertEqual(labels, first.material)
                self.assertEqual(len(set(history)), law["period"])
                check = ongoing(ring, first, (0, 1), len(history))
                self.assertEqual(tuple(check["samples"]), history)
        with self.assertRaises(ValueError):
            restore((0, 0), (1, 2))

    def test_negative_control(self):
        for high in (False, True):
            data = probe(high=high, permanent=True)
            self.assertEqual(data["events"], 36)
            self.assertEqual(data["stop"], "no local move")


class Field(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ring = Ring(2, 3)
        cls.words = [priority_check(ring, ring.entrance(0), (h, 1))["word"] for h in (0, 1)]

    def test_full_linear_maps(self):
        for setting in settings(spec("M43")):
            for u in (0, 1):
                forward = operator(self.words, setting, u)
                reverse = operator(self.words, setting, u, True)
                self.assertEqual(forward, predicted(setting, u))
                self.assertEqual(export(spectral(setting.key, u)), [[list(v) for v in col] for col in forward])
                certify(forward, reverse)

    def test_tampered_trajectory_and_nonunitary_inverse(self):
        mode = Setting(1)
        ctrl = [instructions(0)]*2
        self.assertNotEqual(operator(ctrl, mode, 1), predicted(mode, 1))
        with self.assertRaises(ValueError):
            certify(operator(self.words, mode, 1), operator(self.words, mode, 0, True))

    def test_coherent_material_superposition(self):
        law = material_law(Ring(5, 6), Ring(5, 6).entrance(0))
        mode = Setting(3, "keep")
        operators = [[operator(self.words, mode, u, back) for back in (False, True)] for u in (0, 1)]
        state = {1: {2: (0, 1)}, 2: {15: (1, -2), 23: (-1, 1)}}
        after = state
        for _ in range(7):
            after = material_operator(after, operators, law)
        for _ in range(7):
            after = material_operator(after, operators, law, True)
        self.assertEqual(after, state)
        with self.assertRaises(ValueError):
            material_operator(state, operators, {"source": 0, "permutation": [0, 0]})
        ambiguous = apply(operators[1][0], prepare("z"))
        with self.assertRaises(ValueError):
            definite(ambiguous)

    def test_controls_and_return(self):
        for route in ("none", "matter", "shape", "clock", "feedback", "straight"):
            base = probe(pairs=3, cut=route)
            changed = probe(pairs=3, cut=route, load="other")
            self.assertEqual(base["pairs"][0]["path_1"] != changed["pairs"][0]["path_1"],
                             route in ("none", "feedback"))
        off = probe(pairs=4)["pairs"]
        self.assertEqual(off, probe(pairs=4, marker="erase")["pairs"])
        self.assertNotEqual(off, probe(pairs=4, marker="keep")["pairs"])
        self.assertEqual(probe(load="coherent")["pairs"][0]["first_chord"], "1/2")

    def test_live_execution(self):
        left = probe(high=False)
        right = probe(high=True)
        self.assertEqual(left["pairs"], right["pairs"])
        for result in (left, right):
            self.assertTrue(result["live"]["restored"])
            self.assertTrue(result["live"]["outside"])
            self.assertEqual(result["live"]["changes"], 5)
        self.assertEqual([left["live"]["events"], right["live"]["events"]], [437, 438])
        self.assertNotIn("live", probe(clock="z"))


if __name__ == "__main__":
    unittest.main()

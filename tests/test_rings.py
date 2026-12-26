"""Analytic M30 counts, real boundary refusals and independent material audit."""
from collections import Counter
from unittest import TestCase
from unittest.mock import patch

from stlocal.dyadic import Capacity
from stlocal.m30 import horizon_words, material_words
from stlocal.ring_counts import bits, envelope, final_mask, first_unavailable, points
from stlocal.ring_engine import attempt, execute, exterior, prepare, pulses, rewind, undo
from stlocal.ring_probe import query
from tools.check_rings import inputs, least, verify


class RingTests(TestCase):
    def test_independent_material_and_fixed_point(self):
        verify(*inputs())

    def test_envelope_vs_relaxation_exhaustively(self):
        for r in (3, 4, 5):
            for word in range(1 << (2*r-2)):
                for b in range(5):
                    for h in range(b+1):
                        outcome = envelope(r, word, b, h)
                        self.assertEqual(outcome, least(r, word, b, h))
                        if outcome is not None:
                            self.assertEqual(final_mask(r, word, outcome).bit_count(), word.bit_count()-h)

    def test_guards_and_addressing(self):
        self.assertEqual(points(3), (1, 2, 3, -3, -2))
        for r in range(3, 10):
            for word in horizon_words(r)+material_words(r):
                self.assertEqual(exterior(prepare(r, word)), word)
        for invalid in (True, -1, 16):
            with self.assertRaises(ValueError):
                bits(3, invalid)
        with self.assertRaises(ValueError):
            envelope(3, 0, 1, 2)
        with self.assertRaises(ValueError):
            final_mask(3, 0, Counter({1: 2}))

    def test_exterior_word_not_just_number(self):
        x, y = [query(3, word, levels="000") for word in (1, 2)]
        self.assertEqual(x["negative"], y["negative"])
        self.assertEqual([x["cuts"][0]["executed"], y["cuts"][0]["executed"]], [7, 6])

    def test_delays_do_not_recharge(self):
        for r in (3, 6):
            observed = query(r, 1, levels="1001")
            self.assertEqual(observed["status"], "cycle")
            self.assertTrue(observed["both_restored"])
            self.assertEqual([v["remaining"] for v in observed["cuts"][:3]], [0]*3)
            self.assertEqual(first_unavailable(1, [1, 0, 0, 1]), 4)
        self.assertIsNone(first_unavailable(0, [0]*5))

    def test_no_prediction_or_log_in_the_dynamics(self):
        world = prepare(3, 1)
        commands = pulses((1, 0, 1))
        with (patch("stlocal.ring_counts.envelope", side_effect=AssertionError),
              patch("stlocal.ring_counts.final_mask", side_effect=AssertionError)):
            answer = execute(world, commands)
        self.assertEqual(answer["restored"], [True, True])
        self.assertEqual(answer["status"], "cycle")
        self.assertEqual([row["on"] for row in answer["returns"]], [1, 0, 1])
        partial = attempt(prepare(3, 0).particle().toggle(1), False, 16)
        self.assertEqual(partial.status, "cycle")
        self.assertNotIn(0, partial.events)
        self.assertEqual(undo(partial.state, [partial.counters], [1], 16, True), prepare(3, 0))

    def test_finite_capacity_has_its_own_failure(self):
        narrow = query(5, 15, center=1, gray=True)
        wide = query(5, 15, center=1, gray=True, limit=64)
        self.assertEqual(narrow["status"], "capacity")
        self.assertTrue(narrow["cuts"][-1]["directionally_possible"])
        self.assertNotEqual(wide["status"], "capacity")
        self.assertTrue(narrow["both_restored"] and wide["both_restored"])
        self.assertEqual(len(narrow["cuts"]), 7)

    def test_carrier_changes_during_the_experiment(self):
        result = query(5, 15, center=0)
        self.assertEqual([r["signal"] for r in result["cuts"]], [0]+[1]*9)
        self.assertEqual([r["active"] for r in result["cuts"]], [0, 1]*5)
        self.assertTrue(result["both_restored"])

    def test_malformed_controls(self):
        world = prepare(3, 0)
        with self.assertRaises(Capacity):
            rewind(world, [256]*7, 16, True)
        with self.assertRaises(ValueError):
            undo(world, [], [1], 16, False)
        for args in ({"levels": "012"}, {"center": 0, "levels": "1"}, {"levels": ""}, {"center": 2, "limit": 3}):
            with self.assertRaises(ValueError):
                query(3, 1, **args)

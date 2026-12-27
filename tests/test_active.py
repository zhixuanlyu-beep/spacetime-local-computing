"""Behavior of the terminal-only policy on synthetic reversible examples."""
from itertools import product
import unittest

from stlocal.active import collision, learn, shortlex
from stlocal.inference import ambiguous, prediction
from stlocal.readout_machine import distinguish

LIMITS = {"states": 128, "queries": 2048, "length": 64, "repeat": 32, "refinements": 32}


class ActiveTests(unittest.TestCase):
    def test_injective_columns_can_be_misleading(self):
        _, ring = ambiguous(4)
        result = learn(lambda w: prediction(ring, w), LIMITS, "adaptive0")
        self.assertTrue(result["permutation"])
        self.assertEqual(result["training_errors"], 0)
        self.assertFalse(result["history"])
        self.assertEqual(distinguish(ring, result["machine"]), "00000")

    def test_delayed_separation(self):
        n = 12
        ring = [((int(i != 0), int(i == 0)), (i+1) % n, (i+1) % n) for i in range(n)]
        seen = []
        def meter(word):
            seen.append(word)
            return prediction(ring, word)
        result = learn(meter, LIMITS, "adaptive0")
        self.assertIsNone(distinguish(ring, result["machine"]))
        self.assertEqual(result["history"][0]["power"], n-1)
        self.assertEqual(len(set(seen)), result["queries"])
        self.assertEqual(len(seen), len(set(seen)))
        self.assertEqual(result["symbols"], sum(map(len, seen)))
        self.assertEqual(result["suffixes"], sorted(result["suffixes"], key=shortlex))
        self.assertTrue(all(x[1:] in result["suffixes"] for x in result["suffixes"]))
        naive = learn(meter, LIMITS, "matched", len(result["suffixes"]))
        self.assertEqual(len(naive["suffixes"]), len(result["suffixes"]))
        self.assertIsNotNone(distinguish(naive["machine"], ring))
        for field in ("queries", "length", "states", "repeat", "refinements"):
            limited = learn(meter, {**LIMITS, field: 0 if field == "refinements" else 1}, "adaptive0")
            self.assertEqual(limited["limit"], field)
            self.assertNotIn("machine", limited)

    def test_collision_order_and_replay(self):
        self.assertEqual(collision([(0, 1, 0), (0, 0, 0), (0, 1, 2)]), (0, 0, 2))
        with self.assertRaises(ValueError):
            learn(None, LIMITS, "matched", 0)
        with self.assertRaises(ValueError):
            learn(None, LIMITS, "hidden")
        machine = [((0, 1), 1, 2), ((1, 0), 2, 0), ((1, 0), 0, 1)]
        for method in ("fixed3", "fixed5", "adaptive0", "adaptive1", "adaptive3"):
            run = learn(lambda w: prediction(machine, w), LIMITS, method)
            self.assertTrue(run["permutation"])
            for bits in product("01", repeat=6):
                self.assertEqual(prediction(run["machine"], bits), prediction(machine, bits))

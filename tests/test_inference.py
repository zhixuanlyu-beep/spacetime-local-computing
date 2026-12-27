import unittest
from itertools import product

from stlocal.discovery_checks import carrier, classify, source
from stlocal.inference import ambiguous, consistent, identify, prediction, reversible
from stlocal.learn_terminal import instrument, normalized, report
from stlocal.packet import Device
from stlocal.pulse import forecast, trace
from stlocal.readout_machine import distinguish

CAPS = {"states": 30, "length": 20, "queries": 2048}


class InferenceTests(unittest.TestCase):
    def test_only_terminal_queries(self):
        table = [((1, 0), 1, 2), ((1, 0), 2, 0), ((0, 1), 0, 1)]
        calls = []
        def sensor(word):
            calls.append(word)
            return prediction(table, word)
        model, memo = identify(sensor, 1, CAPS)
        self.assertEqual(calls, list(memo))
        self.assertEqual(len(set(calls)), len(calls))
        self.assertLess(len(calls), model["requests"])
        self.assertTrue(reversible(model["machine"]))
        self.assertEqual(model["representatives"], ["", "0", "1"])
        self.assertFalse(consistent(model["machine"], memo))
        self.assertIsNone(distinguish(table, model["machine"]))

    def test_invertible_and_still_wrong(self):
        a, b = ambiguous(4)
        for n in range(5):
            for word in product("01", repeat=n):
                self.assertEqual(prediction(a, word), prediction(b, word))
        self.assertTrue(reversible(a) and reversible(b))
        self.assertEqual(distinguish(a, b), "00000")
        row = report(lambda word: prediction(b, word), 0, CAPS)
        self.assertTrue(row["permutation"])
        self.assertEqual(row["wrong_queries"], 0)
        self.assertEqual(classify(row, b)["word"], "00000")

    def test_limits_are_not_exact_models(self):
        _, ring = ambiguous(1)
        for key in ("length", "queries", "states"):
            row = report(lambda w: prediction(ring, w), 2, {**CAPS, key: 1})
            self.assertEqual(row["failure"], key)
            self.assertEqual(classify(row, ring), {"exact": False, "limit": key})
        with self.assertRaises(ValueError):
            identify(None, -1, CAPS)

    def test_distinct_views_and_physical_preparation(self):
        read, clear = instrument(Device("k1", 0))
        self.assertEqual(normalized(read(""), "joint"), (1, 0, 0, 0))
        self.assertEqual(normalized(read("100"), "p"), (1, 1))
        self.assertEqual(normalized(read("100"), "g"), (1, 0))
        self.assertEqual(normalized(read("1000"), "p"), (1, 0))
        clear()
        self.assertEqual(normalized(read("1000"), "p"), (1, 0))
        with self.assertRaises(ValueError):
            normalized((1, 1, 1, 1), "hidden")

    def test_initialize_material_word_and_undo(self):
        grid, lanes = carrier(6)
        self.assertEqual(len(set(lanes)), 6)
        word = "110101"
        data = source(word, lanes)
        bits = tuple(map(int, word))
        self.assertEqual(forecast(grid, 0, data, 6), (lanes, bits))
        for order in (False, True):
            record = trace(grid, 0, data, order, 6, 4)
            self.assertEqual(tuple(b for j, b in record["local"] if not j), bits)
            self.assertEqual(tuple(b for j, b in record["back"] if not j), bits[::-1])
            self.assertTrue(record["restored"])
        with self.assertRaises(ValueError):
            source(word+"1", lanes)

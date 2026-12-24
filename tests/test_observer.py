from itertools import product
from math import pi, sqrt
import unittest

import numpy as np

from stlocal.edition import spec
from stlocal.m12 import audit_channel, measure, source
from stlocal.observer import SHAPE, authorize, execute, gate, reduced

TOL = 1e-12


class ObserverTest(unittest.TestCase):
    def setUp(self):
        self.initial, _ = source(("zero", 4, 4))

    def test_moving_information_does_not_restore_visibility(self):
        moved = execute(self.initial, "WS", pi/2)
        self.assertTrue(np.allclose(reduced(moved, (2,)), reduced(self.initial, (2,))))
        r = measure(moved, TOL)
        self.assertAlmostEqual(r["distance"]["environment"], 1.)
        self.assertAlmostEqual(r["distance"]["observer"], 0.)
        self.assertAlmostEqual(r["visibility"], 0.)
        self.assertEqual(audit_channel("WS", pi/2, TOL)["observer"], ["environment"])
        self.assertTrue(np.allclose(execute(moved, "SU", pi/2), self.initial))

    def test_strength_and_incomplete_undo(self):
        for word, v, m, e in [("W", sqrt(.5), sqrt(.5), 0.), ("WC", sqrt(.5), .5, .5),
                              ("WCU", .5, .5, .5), ("WCCU", 1., 0., 0.)]:
            r = measure(execute(self.initial, word, pi/4), TOL)
            self.assertAlmostEqual(r["distance"]["observer"], m)
            self.assertAlmostEqual(r["distance"]["environment"], e)
            self.assertAlmostEqual(r["visibility"], v)
        skew, _ = source(("zero", 4, 2))
        self.assertAlmostEqual(measure(execute(skew, "WU", pi/2), TOL)["visibility"], 0.)

    def test_disconnected_detector_and_label_rollback(self):
        cfg = spec("M12")
        for word, cap in product(cfg["policies"].values(), cfg["capacity"]):
            auth = authorize(word, cap)
            self.assertEqual(auth.rollback(), "ready")
            self.assertTrue(word.startswith(auth.completed))
        self.assertEqual(authorize("WW", (1, 1)).refusal, "occupied")
        self.assertEqual(authorize("WS", (1, 0)).completed, "W")
        self.assertEqual(authorize("W", (0, 1)).completed, "")
        with self.assertRaises(ValueError):
            authorize("clock", (1, 1))

    def test_full_matrix_inverse_and_illegal_reset(self):
        all_states = np.eye(32, dtype=complex).reshape(*SHAPE, 32)
        out = execute(all_states, "WCU", pi/3)
        self.assertTrue(np.allclose(execute(out, "WCU", pi/3, True), all_states))
        # Reset both observer basis values to zero loses rank on the full space.
        corrupt = np.zeros_like(out)
        corrupt[:, :, 0] = out[:, :, 0] + out[:, :, 1]
        self.assertEqual(np.linalg.matrix_rank(corrupt.reshape(32, 32)), 16)
        with self.assertRaises(ValueError):
            gate("W", float("nan"))
        with self.assertRaises(ValueError):
            measure(self.initial*2, TOL)

    def test_restricted_socket_support(self):
        self.assertEqual(audit_channel("W", pi/2, TOL)["observer"], ["path", "observer"])
        self.assertEqual(audit_channel("WU", pi/2, TOL)["observer"], ["observer"])
        self.assertEqual(audit_channel("W", 0., TOL)["observer"], ["observer"])

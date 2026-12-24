import math
from unittest import TestCase

import numpy as np

from stlocal.geometry import Router, paths_for
from stlocal.interference import (SHAPE, TOLERANCE, evolve, inverse_matrix_audit, observe,
                                  prepare, probability, schedules, split)
from stlocal.m7 import all_route_orders, calibrations


class Interference(TestCase):
    def test_operators_against_explicit_tensor_products(self):
        # An independent reference with the clock shift written out column by column.
        p0, p1 = np.diag([1, 0]), np.diag([0, 1])
        shift = np.array([[0, 0, 0, 1], [1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]])
        clock = np.kron(shift, np.eye(2))
        operators = {
            "A": np.kron(p0, clock) + np.kron(p1, np.eye(8)),
            "B": np.kron(p1, clock) + np.kron(p0, np.eye(8)),
            "M": np.kron(p0, np.eye(8)) + np.kron(p1, np.kron(np.eye(4), [[0, 1], [1, 0]]))
        }
        h = np.kron([[1, 1], [1, -1]], np.eye(8)) / math.sqrt(2)
        basis = np.eye(16, dtype=complex).reshape(*SHAPE, 16)
        np.testing.assert_allclose(split(basis).reshape(16, 16), h)
        for op, expected in operators.items():
            for back in (False, True):
                actual = evolve(basis, op, inverse=back).reshape(16, 16)
                np.testing.assert_array_equal(actual, expected.T if back else expected)

    def test_orders_and_inverses(self):
        orders = list(schedules(4, 2))
        self.assertEqual(len(set(orders)), 15)
        self.assertTrue(all(sorted(word) == list("AAAABB") for word in orders))
        inv = inverse_matrix_audit(orders)
        self.assertEqual(inv["basis_round_trips"], 15 * 15 * 16 * 2)
        self.assertLess(inv["max_amplitude_error"], TOLERANCE)
        self.assertLess(inv["max_unitarity_error"], TOLERANCE)
        r = Router(paths_for(2, 1))
        start = r.start((((0, 1), (1,)), ((1, 0), (0,))))
        self.assertEqual(all_route_orders(r, start, 9), 9)
        with self.assertRaises(ValueError):
            all_route_orders(r, start, 15)

    def test_calibration_and_phase_shift(self):
        results = calibrations(schedules(4, 2))
        expected = {
            # visibility, phase-zero output, reduced purity
            "equal": (1, 1, 1), "unequal": (0, 0.5, 0.5), "eigen": (1, 0, 1),
            "catch_up": (1, 1, 1), "marked": (0, 0.5, 0.5), "unmarked": (1, 1, 1),
            "partial": (0.5, 0.75, 0.625)
        }
        for name, reference in expected.items():
            row = results[name]["measurement"]
            self.assertEqual((row["visibility"], row["probabilities"][0], row["path_purity"]),
                             reference)
        eigen = prepare("eigen")
        np.testing.assert_allclose(evolve(eigen, "A")[0], 1j * eigen[0])
        self.assertEqual(observe(evolve(prepare(), "AABAAB" * 2))["visibility"], 1)

    def test_complex_coherence_and_phase_scan(self):
        rng = np.random.default_rng(17)
        psi = rng.normal(size=SHAPE) + 1j * rng.normal(size=SHAPE)
        psi /= np.linalg.norm(psi)
        state = evolve(psi, "ABAABM")
        report = observe(state)
        real, imag = report["off_diagonal"]
        self.assertGreater(abs(imag), 0.01)
        for angle in np.linspace(0, 2 * math.pi, 257):
            # The scan includes phases outside the four calibration quadratures.
            output = probability(state, np.exp(1j * angle))
            self.assertAlmostEqual(output, 0.5 + real * math.cos(angle) + imag * math.sin(angle),
                                   delta=TOLERANCE)
        np.testing.assert_allclose(evolve(state, "MBABAA", inverse=True), psi, atol=TOLERANCE)

    def test_invalid_inputs(self):
        psi = prepare()
        for f in (lambda: observe(psi * 2), lambda: observe(psi.real),
                  lambda: observe(psi * np.nan), lambda: evolve(psi, "C"),
                  lambda: evolve(psi[0], "A"), lambda: probability(psi, 0.99),
                  lambda: prepare("not-a-clock"), lambda: inverse_matrix_audit([]),
                  lambda: inverse_matrix_audit(["AB", "AB"])):
            with self.assertRaises(ValueError):
                f()

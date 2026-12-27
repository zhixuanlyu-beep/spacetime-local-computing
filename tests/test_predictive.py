from copy import deepcopy
from fractions import Fraction
from itertools import product
import unittest

import numpy as np

from stlocal.boolean import checked_roles
from stlocal.components import load_library
from stlocal.edition import spec
from stlocal.m40 import archive
from stlocal.observer_circuit import low_bits, pack
from stlocal.predictive import Stop, apply, independent, learn, on_grid, predict, solve
from stlocal.predictive_checks import certify
from stlocal.predictive_circuit import compile_predictor, deposit_form, signed_digits
from stlocal.predictive_probe import run
from stlocal.predictive_proof import certify_model, check_forms, determinant
from stlocal.readout_machine import read
from tools.check_predictive import det


class Linear(unittest.TestCase):
    def test_minor_selects_actual_observations(self):
        rows = [[0, 4, 1], [0, -8, -2], [3, 0, -1], [5, 4, 7]]
        basis, pivots = independent(rows, 3)
        self.assertEqual((basis, pivots), ([0, 2, 3], [1, 0, 2]))
        a = [rows[i] for i in basis]
        self.assertEqual(determinant(a), det(a))
        self.assertEqual(determinant(rows[:3]), 0)
        with self.assertRaises(Stop):
            independent(rows, 2)

    def test_exact_solve(self):
        left, right = [[0, 1], [3, -2]], [[2, 3], [1, 7]]
        forms = solve(left, right)
        for x, y in zip(left, right):
            self.assertEqual(apply(forms, x), tuple(y))
        self.assertEqual(apply(forms, [1, 0])[0], Fraction(5, 3))
        with self.assertRaises(Stop):
            solve([[1, 0], [2, 0]], right)
        with self.assertRaises(ValueError):
            on_grid((1, 2), 4)

    def test_int64_guard_falls_back_to_exact_products(self):
        a = np.array([[2, 1], [4, 2]], dtype=np.int64)
        b = np.array([[1], [2]], dtype=np.int64)
        self.assertIsNone(check_forms(a, [(1, (2**80, 1-2**81))], b))
        self.assertIsNotNone(check_forms(a, [(1, (2**80, 2-2**81))], b))


class Learning(unittest.TestCase):
    table = [((1, 0), 1, 2), ((1, 1), 2, 0), ((0, 1), 0, 1)]
    limits = spec("M40")["limits"]

    def learn(self, **limits):
        return learn(lambda w: read(self.table, w), 1, {**self.limits, **limits})

    def test_exact_relation_and_detection(self):
        trial = self.learn()
        model = trial["model"]
        before = deepcopy(trial)
        proof, image = certify_model(trial, self.table)
        self.assertEqual(proof["rank"], 3)
        f = predict(model)
        for s in product("01", repeat=6):
            self.assertEqual(f("".join(s)), on_grid(read(self.table, s), 2))
        roles = checked_roles(load_library())
        d = compile_predictor(model, 8, roles)
        self.assertEqual(certify(d, roles, image)["rows_per_order"], 6)
        model["inverse"][0] = model["moves"][0]
        self.assertEqual(certify_model(trial, self.table)[0]["equation"], "inverse0")
        dim = len(before["model"]["initial"])
        before["model"]["output"] = [(1, (0,)*dim)]*2
        self.assertEqual(certify_model(before, self.table)[0]["equation"], "readout")

    def test_limits(self):
        for k in ("rank", "queries", "length", "refinements"):
            self.assertEqual(self.learn(**{k: 0})["limit"], k)

    def test_noninvertible_model(self):
        bad = learn(lambda w: (0, 1) if "0" in w else (1, 0), 1, self.limits)
        self.assertEqual(bad["limit"], "singular")

    def test_fixed_and_moving_probes(self):
        batch = archive()
        self.assertEqual(batch["z/01/keep/none/joint"]["5"]["limit"], "rank")
        self.assertEqual(batch["z/01/keep/none/p"]["5"]["limit"], "singular")
        trial = batch["z/02/off/none/g"]["5"]
        example = run(trial["model"], "z/02/off/none", "g", "101011", True)
        self.assertTrue(example["restored"])
        self.assertEqual(example["rank"], 9)


class Arithmetic(unittest.TestCase):
    def test_signed_decomposition(self):
        for width in range(1, 10):
            for i in range(-260, 261):
                value = sum(sign*(1 << j) for j, sign in signed_digits(i, width))
                self.assertEqual((i-value) % (1 << width), 0)

    def test_rational_operations_exact_on_valid_points(self):
        a, b, y = tuple(range(3)), tuple(range(3, 6)), tuple(range(6, 9))
        work = tuple(range(9, 20))
        for d, coeff in [(6, (5, -2)), (8, (16, -3)), (2, (1, 1)), (3, (3, 0)),
                         (1, (-1, 3)), (2, (1, 0)), (1, (0, 0))]:
            gates = deposit_form((d, coeff), (a, b), y, work, 20)
            points = 0
            for i, j in product(range(8), repeat=2):
                z, r = divmod(coeff[0]*i+coeff[1]*j, d)
                if r or z not in range(8):
                    continue
                points += 1
                for flag in range(2):
                    initial = low_bits(i, 3)+low_bits(j, 3)+low_bits(5, 3)+(0,)*len(work)+(flag,)
                    data = list(initial)
                    for gate in gates:
                        gate.apply(data)
                    self.assertEqual(pack(data[6:9]), 5 ^ (flag*z))
                    self.assertEqual(tuple(data[9:]), initial[9:])
                    for gate in reversed(gates):
                        gate.apply(data)
                    self.assertEqual(tuple(data), initial)
            self.assertGreater(points, 1)

    def test_bad_ports(self):
        with self.assertRaises(ValueError):
            deposit_form((1, (2,)), ((0,),), (0,), (1,))


if __name__ == "__main__":
    unittest.main()

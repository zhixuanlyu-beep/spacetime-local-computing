"""Signed symmetry, elementary wire exchange, coverage and invalid packets."""
from copy import deepcopy
from fractions import Fraction
from itertools import permutations, product
import unittest

from stlocal.boolean import checked_roles
from stlocal.components import load_library
from stlocal.edition import spec
from stlocal.m41 import archive
from stlocal.mode_batch import targets
from stlocal.predictive_checks import certify
from stlocal.predictive_proof import embedded
from stlocal.signed_basis import Bound, Q, discover, encoding, symmetry
from stlocal.signed_checks import embedding, validate
from stlocal.signed_circuit import compile_graph, permute, rails, units, wire_map
from stlocal.switch_probe import probe
from tools.check_switches import contrasts
from tools.sector_model import combined


class WirePermutation(unittest.TestCase):
    def test_controlled_permutations(self):
        for order in permutations(range(4)):
            gates = permute((1, 2, 3, 4), order, 0)
            for source in product((0, 1), repeat=5):
                row = list(source)
                for g in gates:
                    g.apply(row)
                self.assertEqual(row, [source[0]]+[source[1+j] for j in (order if source[0] else range(4))])
                for g in reversed(gates):
                    g.apply(row)
                self.assertEqual(tuple(row), source)

    def test_magnitudes_and_signs(self):
        blocks = encoding([Fraction(1, 3), Fraction(-1, 2)], [[0, 1]])
        self.assertEqual(blocks[0]["unit"], [1, 6])
        basis = {"blocks": blocks, "rows": [0, 1]}
        quantum, widths = units(basis)
        self.assertEqual(rails([Fraction(1, 3), Fraction(-1, 2)], quantum, widths),
                         (0, 1, 0, 0, 0, 0, 1, 1))
        with self.assertRaises(ValueError):
            rails([Fraction(1, 5), Fraction(-1, 2)], quantum, widths)
        with self.assertRaises(ValueError):
            permute([1, 2], [0, 0])
        with self.assertRaises(ValueError):
            wire_map([(1, 1), (0, -1)], [(0,), (1,), (2, 3), (4, 5)])


class Symmetry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.limits = spec("M42")["limits"]
        cls.model = archive()["z/02/keep/none/g"]["repair128"]["trial"]["model"]
        cls.basis = discover(cls.model, cls.limits)

    def test_exact(self):
        n = 2**90
        self.assertEqual(Q([[n, 0], [0, n]], n) @ Q([3, -4], 7), Q([3, -4], 7))
        self.assertEqual(Q([2, -4], 4), Q([1, -2], 2))
        self.assertRaises(ValueError, Q, [1.0, 2], 2)
        self.assertRaises(ValueError, Q([0, 0]).oriented)

    def test_limits_precede_claims(self):
        for item in ("order", "pieces", "orbit", "conjugates"):
            with self.assertRaisesRegex(Bound, item):
                discover(self.model, {**self.limits, item: 1})
        one = Q([[1]])
        with self.assertRaisesRegex(Bound, "odd"):
            symmetry((one, one), (one, one), self.limits)
        with self.assertRaises(ValueError):
            symmetry((one, one), (one, Q([[2]])), self.limits)

    def test_certificate_corruption(self):
        validate(self.model, self.basis)
        contrasts(self.basis, self.limits)
        for field in ("initial", "moves", "pieces"):
            candidate = deepcopy(self.basis)
            if field == "moves":
                candidate["moves"][0][0] = (0, -1)
            elif field == "pieces":
                candidate["pieces"].pop()
            else:
                candidate["initial"][0] = [5, 1]
            with self.assertRaises(ValueError):
                validate(self.model, candidate)

    def test_independent_table_and_real_cut(self):
        _, table = combined("z/02/keep/none", "g", {"sector": 8192, "product": 65536})
        numeric = embedding(self.model, self.basis, embedded(table, self.model))
        roles = checked_roles(load_library())
        device = compile_graph(self.basis, self.model["scale"], 8, roles)
        self.assertEqual(certify(device, roles, numeric)["rows_per_order"], 256)
        out = probe("z/02/keep/none", "g", "1000", 2)
        self.assertTrue(out["restored"])
        self.assertEqual(out["cuts"][-1]["numerators"], [2, 6])
        with self.assertRaises(ValueError):
            probe(next(iter(dict(targets()))), "g", "x")


if __name__ == "__main__":
    unittest.main()

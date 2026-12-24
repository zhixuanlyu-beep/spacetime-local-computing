from itertools import permutations
import unittest

from stlocal.boolean import anf, checked_roles, diagram, optimize, row_order
from stlocal.components import load_library
from stlocal.logic import bit_rows
from stlocal.m16 import fresh, observe


class BooleanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.roles = checked_roles(load_library())

    def test_exhaustive_small_truth_tables_and_orders(self):
        for table in range(256):
            bits = [(table >> i) & 1 for i in range(8)]
            ds = [diagram(bits, p) for p in permutations(range(3))]
            first, best, stats = optimize(3, table)
            self.assertEqual(first, ds[0])
            self.assertEqual(best.rank(), min(d.rank() for d in ds))
            self.assertEqual(stats["orders"], 6)
            for d in ds:
                self.assertEqual([d.evaluate(x) for x in bit_rows(3)], bits)
            for p in [anf(3, table, self.roles)] + [d.compile(self.roles) for d in ds]:
                for j, x in enumerate(bit_rows(3)):
                    start = list(p.frame(x, (1,)))
                    for gate in p.gates:
                        gate.apply(start)
                    self.assertEqual(start, list(p.frame(x, (1 ^ bits[j],))))

    def test_complemented_reference_zero_and_constant(self):
        for truth, gate_count in [(0, 0), (0xffff, 1), (0x00ff, 2), (0xff00, 1)]:
            _, d, _ = optimize(4, truth)
            p = d.compile(self.roles)
            self.assertEqual((len(p.gates), p.scratch), (gate_count, 0))
            self.assertEqual(observe(truth, p)["trials"], 32)

    def test_dense_complete_port_verification(self):
        t = fresh(6)["dense"]
        p = anf(6, t, self.roles)
        self.assertEqual(observe(t, p)["trials"], 128)
        with self.assertRaises(ValueError):
            observe(t ^ 1, p)

    def test_challenge_edges(self):
        for n in (5, 6, 7):
            tables = fresh(n)
            self.assertEqual(tables["adjacent"] & 1, 0)
            self.assertEqual((tables["adjacent"] >> ((1 << (n-1)) + 1)) & 1, 1)
            self.assertEqual(tables["mod_three"] & 1, 1)
            self.assertEqual((tables["comparison"] >> 1) & 1, 1)
            self.assertEqual((tables["selector"] >> (1 << (n-3))) & 1, 1)
        self.assertEqual(row_order((1, 0)), bytes([0, 2, 1, 3]))

    def test_bad_alphabet_or_width(self):
        lib = dict(load_library())
        lib["copy_A"] = lib["binary_08"]
        with self.assertRaises(ValueError):
            checked_roles(lib)
        for width, truth in [(0, 0), (3, 256), (8, 0), (2, -1)]:
            with self.assertRaises(ValueError):
                optimize(width, truth)
        with self.assertRaises(ValueError):
            row_order((0, 0))

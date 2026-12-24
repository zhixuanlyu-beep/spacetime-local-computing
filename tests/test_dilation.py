import unittest
from dataclasses import replace
from itertools import product

from stlocal.dilation import Ring, Site, Unready, bits, validate_ports
from stlocal.dyadic import (Atom, Capacity, Conflict, canonical_chain, child,
                            cross, distinct, join, redistribute, rename, shift)
from stlocal.edition import spec
from stlocal.m11 import figure, fixture, halves, masked, photo, ring_stress


class DilationTest(unittest.TestCase):
    cfg = spec("M11")["ring"]

    def test_algebra(self):
        a, b = Atom(5, "rl", -10), Atom(7, "ll", 8)
        for name in (a, b, join(a, b)):
            self.assertEqual(join(child(name, "l"), child(name, "r")), name)
            self.assertEqual(shift(shift(name, 12), -12), name)
            for side in "lr":
                self.assertEqual(child(shift(name, 2), side), shift(child(name, side), 2))
                self.assertEqual(child(rename(name), side), rename(child(name, side)))
        self.assertEqual(shift(join(a, b), 7), join(shift(a, 7), shift(b, 7)))
        for n, m in product(range(1, 10), repeat=2):
            src = tuple(Atom(i, "l", -i) for i in range(n))
            output = redistribute(src, m, 1)
            distinct(output)
            self.assertEqual(redistribute(output, n, -1), src)
        with self.assertRaises(Conflict):
            distinct((join(a, b), shift(child(a, "l"), 7)))

    def test_gray_normalization_and_bound(self):
        self.assertEqual(canonical_chain((0, 3, 0)), (3,))
        self.assertEqual(canonical_chain((0, 0, 0)), ())
        self.assertEqual(cross((), 1, (), (0, 2, 2), 4), ((), 2, (2,), (1,)))
        with self.assertRaises(Capacity):
            cross((0, 1, 2), 3, (1,), (), 4)
        with self.assertRaises(ValueError):
            canonical_chain((0, 1))

    def test_no_log_reversal_and_time_tags(self):
        for mode in ("literal", "uniform"):
            examples, trace, end = fixture(self.cfg, mode)
            self.assertEqual(end.cells[0].name.tag, 1)
            self.assertEqual(end.cells[-2].name.tag, 2)
            self.assertEqual(end.cells[1].name.tag, 1)
            self.assertEqual(bits(end.lines[-1]), (2,))
            self.assertEqual(bits(end.lines[0]), (1,))
            self.assertEqual(photo(end, self.cfg)["black_left"], [-1])
            state = end
            for s in reversed(trace):
                state = state.step(s["x"], mode, backward=True).validate()
            self.assertEqual(state, figure(self.cfg))
            for k, (state, x) in examples.items():
                self.assertEqual(state.cone(x), k)
                updated = state.step(x, mode)
                self.assertEqual(updated.transpose().transpose(), updated)
                self.assertEqual(updated.cone(x, True), updated.transpose().cone(x))

    def test_literal_witness_does_not_disprove_bijectivity(self):
        examples, _, _ = fixture(self.cfg, "literal")
        g, x = examples["3"]
        inp = masked(g, x, "3", 1, 0, x, ())
        out = inp.step(x)
        self.assertEqual(halves(out, x, "3"), (0, 1, 0, 0))
        wrong = out.step(x, backward=True, mirror=True)
        self.assertEqual(halves(wrong, x, "3"), (1, 0, 0, 0))
        self.assertEqual(out.step(x, backward=True), inp)
        self.assertEqual(out.step(x, "uniform", backward=True, mirror=True), inp)

    def test_ring_cycle_witness_and_distant_control(self):
        g = Ring(tuple(Site(Atom(i)) for i in range(5)), (1, 1, 1, -1, 1), -1, ((),)*5)
        g.validate()
        self.assertEqual(g.cone(4), "1-span")
        with self.assertRaisesRegex(ValueError, "cycle"):
            g.step(4).validate()
        safe = replace(g, black=(1, -1, 1, -1, 1)).validate()
        self.assertEqual(safe.cone(4), "1-span")
        safe.step(4).validate()
        self.assertEqual(ring_stress(5)["cycle"], 1)

    def test_ports_and_prerequisites(self):
        g = figure(self.cfg)
        with self.assertRaises(Unready):
            g.step(0)
        with self.assertRaises(ValueError):
            validate_ports(g.sites(), list(g.edges()) + [next(g.edges())])
        with self.assertRaises(ValueError):
            g.step(-2, mirror=True)

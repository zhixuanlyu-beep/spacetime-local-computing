from dataclasses import replace
from itertools import product
import unittest

from stlocal.boolean import checked_roles, update
from stlocal.components import load_library
from stlocal.factor_probe import probe
from stlocal.m39 import archive, projection, tables_for
from stlocal.mode_checks import certify_bundle, mean, orbit
from stlocal.mode_circuit import accumulate, add_bit, compile_bundle, layout
from stlocal.observer_checks import planes, propagate
from stlocal.observer_circuit import low_bits
from stlocal.edition import spec


def example():
    t = [((1, 0), 1, 2), ((0, 1), 2, 1), ((1, 1), 0, 0)]
    return (t, [((1, 2), 0, 0)], t, [((1, 0), 0, 0)])


class Addition(unittest.TestCase):
    def test_carries_and_wrap(self):
        for n in range(1, 7):
            x, y = tuple(range(n)), tuple(range(n, 2*n))
            work = tuple(range(2*n, 3*n-1))
            word = accumulate(x, y, work)
            source, target = [], []
            for i, j in product(range(1 << n), repeat=2):
                source.append(low_bits(i, n)+low_bits(j, n)+(0,)*len(work))
                target.append(low_bits(i, n)+low_bits((i+j) % (1 << n), n)+(0,)*len(work))
            before, after = planes(source), planes(target)
            self.assertEqual(propagate(word, range(len(word)), before, len(source)), after)
            self.assertEqual(propagate(word, reversed(range(len(word))), after, len(source)), before)

    def test_reject_alias_and_short_registers(self):
        for args in [(1, (), ()), (1, (1, 2), (3,)), (0, (1, 2), (2,)), (0, (1, 2), ())]:
            with self.assertRaises(ValueError):
                add_bit(*args)
        with self.assertRaises(ValueError):
            accumulate((1, 2), (3, 4), (2,))


class ModeBundles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.roles = checked_roles(load_library())

    def test_unequal_scales_and_nonbinary_denominator(self):
        self.assertEqual(mean(((1, 2), (1, 1), (1, 0), (0, 1))), (11, 13))
        tables = example()
        for style in ("cache", "recompute"):
            d = compile_bundle(tables, style, self.roles)
            self.assertEqual(d.lanes.den, 24)
            states, rows, minimal = orbit(tables, 3)
            self.assertEqual(projection(rows, minimal), [0, 1, 2])
            self.assertEqual(certify_bundle(d, self.roles, states, rows)["rows_per_order"], 6)
            # All possible mode numbers, even padded and unreachable combinations.
            net = d.program.net()
            for i, j, u in product(range(4), range(4), range(2)):
                state = (i, 0, j, 0)
                start = net.load(d.frame(state, u, 257))
                after = net.run(start, "lifo").final
                self.assertEqual(after.bits, d.after(state, u, 257))
                self.assertEqual(net.run(after, "fifo", backward=True).final, start)

    def test_bad_product_and_nonpermutation_rejected(self):
        with self.assertRaises(OverflowError):
            orbit(example(), 2)
        with self.assertRaises(ValueError):
            layout(example()[:3], "cache")
        with self.assertRaises(ValueError):
            layout(example(), "unknown")
        with self.assertRaises(ValueError):
            layout(([((1,), 0, 0), ((1,), 0, 1)],)*4, "cache")
        with self.assertRaises(ValueError):
            layout((*example()[:3], [((1,), 0, 0)]), "recompute")

    def test_scrambled_export_rejected(self):
        t = example()
        d = compile_bundle(t, "cache", self.roles)
        states, rows, _ = orbit(t, 3)
        for extra in [update((), 0), update((d.lanes.public[0],), 1),
                      update((), d.lanes.public[-1]), update((), 1)]:
            p = replace(d.program, gates=(*d.program.gates, extra),
                        witnesses=(*d.program.witnesses, self.roles[extra.kind]))
            with self.assertRaises(ValueError):
                certify_bundle(replace(d, program=p), self.roles, states, rows)

    def test_small_case_is_reliable_on_real_cuts(self):
        for style in ("cache", "recompute"):
            run = probe("z/02/off/none", "p", "011011", style)
            self.assertTrue(run["restored"])
            self.assertEqual(run["inverse_gates"], 6*run["gates_per_drive"])
            self.assertEqual(len(run["cuts"]), 6)
            self.assertEqual(bool(run["cached_bits"]), style == "cache")
        with self.assertRaises(ValueError):
            probe("z/02/off/none", "p", "h")

    def test_large_projection_and_nontrivial_quotient(self):
        tables = tables_for(archive(), "z/01/keep/none", "p", spec("M39")["modes"])
        states, rows, table = orbit(tables, 65536)
        self.assertEqual((len(states), len(table)), (4608, 1152))
        self.assertEqual(set(projection(rows, table)), set(range(1152)))
        with self.assertRaises(ArithmeticError):
            projection(rows, [((0, 1), 0, 0), *table[1:]])


if __name__ == "__main__":
    unittest.main()

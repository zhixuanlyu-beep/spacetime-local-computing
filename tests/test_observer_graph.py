"""Synthetic, untrained checks on the reversible probability compiler."""
from dataclasses import replace
from itertools import product
import unittest

from stlocal.logic import Gate
from stlocal.observer_checks import Machine, apply, certify, stream
from stlocal.observer_circuit import (coefficients, compile_device, deposit, encode, low_bits,
                                     pack, relabel, representation)

ROLES = {k: (k, "checked") for k in ("X", "CX", "CCX")}
SMALL = [([1, 0], 2, 1), ([1, 1], 0, 2), ([0, 1], 1, 0)]


class ObserverGraphTests(unittest.TestCase):
    def test_change_of_labels_and_padding(self):
        table, ids = relabel(SMALL, "cycle")
        self.assertEqual(ids, [0, 2, 1])
        self.assertEqual(representation(SMALL, table), [0, 2, 1])
        with self.assertRaises(ValueError):
            representation(SMALL, [(b, j, i) for b, i, j in SMALL])
        with self.assertRaises(ValueError):
            relabel([([1, 0], 0, 0), ([0, 1], 0, 1)], "bfs")
        with self.assertRaises(ValueError):
            encode([1, 2], 4)
        with self.assertRaises(ValueError):
            coefficients(3, [0, 1])

    def test_all_dirty_accumulators(self):
        for mode, order in product(("plain", "shared", "separate"), ("bfs", "cycle")):
            d = compile_device(SMALL, 4, ROLES, order=order, method=mode)
            report = certify(d, ROLES)
            self.assertEqual(report["rows_per_order"], 8)
            self.assertEqual(d.successor(3, 0), 3)
            self.assertEqual(d.reading(3), 0)
            for u, state, r in product(range(2), range(4), range(64)):
                bits = list(d.frame(state, u, r))
                for gate in d.program.gates:
                    gate.apply(bits)
                self.assertEqual(tuple(bits), d.next_frame(state, u, r))

    def test_uniform_and_constant(self):
        d = compile_device([([1, 1], 0, 0)], 4, ROLES)
        self.assertEqual((d.bits, len(d.program.gates)), (0, 0))
        self.assertEqual(certify(d, ROLES)["depth"], 0)
        row = stream(Machine(d), (1, 0), (0, 1), [[2, 2]]*2, 4)
        self.assertEqual(row["gates"], 0)
        self.assertGreater(row["returns"], 0)

    def test_forward_then_fresh_inverse(self):
        d = compile_device(SMALL, 4, ROLES)
        m = Machine(d)
        drives = (1, 1, 0)
        result = stream(m, drives, drives[::-1], [[1, 1], [0, 1], [1, 1]], 4)
        self.assertTrue(result["restored"])
        with self.assertRaises(ValueError):
            stream(m, drives, (1, 1, 1), [[1, 1], [0, 1], [1, 1]], 4)
        out, acc, _ = apply(m, 0, m.prepared, 1, False)
        self.assertEqual((out, acc), (1, 18))

    def test_shared_and_direct_conjunctions(self):
        # All 32 input patterns. Two output masks overlap but are not equal.
        sources, targets, scratch = tuple(range(5)), (5, 6), (7, 8, 9)
        words = [(int(x == 31) | (int(x in (15, 23)) << 1)) for x in range(32)]
        a, b = (deposit(sources, targets, scratch, words, shared) for shared in (False, True))
        self.assertLess(len(b), len(a))
        for gates in (a, b):
            for x, dirty in product(range(32), range(4)):
                state = list(low_bits(x, 5)+low_bits(dirty, 2)+(0, 0, 0))
                for g in gates:
                    g.apply(state)
                self.assertEqual(pack(state), x+((dirty ^ words[x]) << 5))
        with self.assertRaises(ValueError):
            deposit(sources, targets, (), words, True)
        with self.assertRaises(ValueError):
            deposit(sources, (4, 5), scratch, words, True)

    def test_control_readout_must_be_truly_passive(self):
        d = compile_device(SMALL, 4, ROLES)
        extra = Gate("CX", (d.program.width-1, 1))
        program = replace(d.program, gates=(*d.program.gates, extra),
                          witnesses=(*d.program.witnesses, ROLES["CX"]))
        with self.assertRaises(ValueError):
            certify(replace(d, program=program), ROLES)

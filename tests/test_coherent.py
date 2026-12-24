from itertools import product
import unittest

from stlocal.coherent import (BASIS, GRAPHS, PACKETS, apply, audit, block,
                              checked_visit, graph_index, norm2, switch,
                              tick, visit, words)
from stlocal.m13 import graph_probe, initial, returned
from stlocal.edition import spec


class CoherentTest(unittest.TestCase):
    def test_closed_graph_and_spectator(self):
        self.assertEqual(graph_index(GRAPHS[1][::-1]), 1)
        for bad in [(("A", "L"), ("B", "L")), (("A", "L"), ("A", "R")),
                    (("C", "L"), ("B", "R")), (("A", "L"),)]:
            with self.assertRaises(ValueError):
                graph_index(bad)
        for g, p in product((0, 1), repeat=2):
            self.assertEqual(switch(switch(g, p), p), g)
        for code in range(8):
            self.assertEqual(tick(code, "R"), code)
            self.assertEqual(tick(code+8, "L"), code+8)
            self.assertEqual(tick(tick(code, "L"), "L", True), code)

    def test_independent_orders_do_not_add_amplitudes(self):
        ops = [visit(w, 1, "mark") for w in words((2, 1))]
        self.assertEqual(len(ops), 3)
        self.assertEqual(ops[0], ops[1])
        self.assertEqual(ops[0], ops[2])
        self.assertEqual(norm2(ops[0][0, 0]), 4)
        bad = {k: 3*z for k, z in ops[0][0, 0].items()}
        self.assertEqual(norm2(bad), 36)
        self.assertNotEqual(visit("RL", 1, "mark"), ops[0])

    def test_held_input_cannot_be_dephased_and_reversed(self):
        f, b = checked_visit((2, 1), 1, "mark")
        s, v = checked_visit((2, 1), 1, "clear")
        forward = block(f, s, 1, True)
        inverse = block(b, v, 1, True, True)
        audit(forward, inverse, BASIS, 4)
        src = initial(0)
        out = apply(forward, src)
        row = returned(src, out, inverse)
        self.assertEqual(row["graph_p"], [.5, .5])
        self.assertEqual((row["coherent_return"], row["dephased_return"]), (1., .5))
        self.assertEqual({(g, t) for g, t, i, j in out}, {(0, 1), (1, 0)})

    def test_non_unitarity_leak_and_branch_deletion(self):
        op = visit("LLR", 1, "clear", axis="graph")
        inverse = visit("RLL", 1, "clear", True, "graph")
        audit(op, inverse, PACKETS, 2)
        with self.assertRaisesRegex(ValueError, "leaked"):
            audit(op | {(0, 0): {(2, 0): 2}}, inverse, PACKETS, 2)
        op[0, 0].pop(next(iter(op[0, 0])))
        with self.assertRaisesRegex(ValueError, "adjoint"):
            audit(op, inverse, PACKETS, 2)
        with self.assertRaises(ValueError):
            norm2({0: .5})

    def test_two_topologies_interfere_only_with_indistinguishable_records(self):
        rows, _ = graph_probe(spec("M13")["topology_probe"])
        values = {(tuple(r["lengths"]), r["clock"], r["tag"]): r["p_g0"] for r in rows}
        for mode in ("clear", "erase"):
            self.assertEqual(values[(2, 1), "eigen", mode], [.5, 1., .5, 0.])
            self.assertEqual(values[(2, 1), "zero", mode], [.5]*4)
            self.assertEqual(values[(1, 1), "zero", mode], [1., .5, 0., .5])
        self.assertEqual(values[(2, 1), "eigen", "mark"], [.5]*4)

from itertools import combinations
import unittest

import networkx as nx

from stlocal.evidence import check, parse
from stlocal.logic import Gate, bit_rows
from stlocal.m1 import example, reference
from stlocal.net import Cut, Cutoff, Net


class Reversibility(unittest.TestCase):
    def test_port_graph(self):
        net = example()
        self.assertTrue(nx.is_directed_acyclic_graph(net.dag))
        self.assertEqual(net.depth, nx.dag_longest_path_length(net.dag) + 1)
        self.assertEqual(net.dag.number_of_edges(), sum(net.ends) - net.width)
        for a, b, w, d in net.dag.edges(data=True, keys=True):
            self.assertEqual(net.gates[a].ports[d["src"]], w)
            self.assertEqual(net.gates[b].ports[d["dst"]], w)

    def test_every_order_and_cut(self):
        net = example()
        for bits in bit_rows(4):
            start = net.load(bits)
            end = Cut(reference(bits), net.ends)
            proof = net.explore(start, end)
            self.assertEqual(net.explore(end, start, backward=True), proof)
            self.assertEqual(proof["orders"], len(list(nx.all_topological_sorts(net.dag))))
            for order in nx.all_topological_sorts(net.dag):
                self.assertEqual(net.replay(start, order), end)
                self.assertEqual(net.replay(end, reversed(order), True), start)
            for a, b in combinations(net.enabled(start), 2):
                ab = net.step(net.step(start, a), b)
                ba = net.step(net.step(start, b), a)
                self.assertEqual(ab, ba)
                self.assertEqual(net.step(ab, a, True), net.step(start, b))

    def test_early_observation(self):
        net = example()
        c = net.load((1, 1, 1, 0))
        self.assertIsNone(net.observe(c, (0,)))
        c = net.step(net.step(c, 1), 0)
        c = net.step(net.step(c, 2), 3)
        self.assertEqual(net.observe(c, (0,)), (0,))
        self.assertEqual(net.enabled(c), (4, 5))
        self.assertEqual(net.observe(net.run(c).final, (0,)), (0,))

    def test_invalid_inputs_and_tampering(self):
        net = example()
        c = net.load((1, 0, 1, 0))
        for op in (lambda: Gate("CX", (0, 0)), lambda: Gate("X", (True,)),
                   lambda: Gate("T", (0, 1, 2), (3, 8)),
                   lambda: Net(1, [Gate("X", (1,))]),
                   lambda: net.load((True, 0, 0, 0)), lambda: net.step(c, -1),
                   lambda: net.step(c, 5), lambda: net.step(c, 0, True),
                   lambda: net.validate(Cut(c.bits, (0, 1, 0, 0))),
                   lambda: net.replay(c, (0,)), lambda: net.run(c, "magic"),
                   lambda: net.explore(c, Cut((0,) * 4, net.ends)),
                   lambda: check({"status": True}, {"status": 1}),
                   lambda: parse('{"a":2,"a":3}'), lambda: parse("[NaN]"),
                   lambda: parse("[1.0e400]"), lambda: net.observe(c, ([],)),
                   lambda: net.observe(Cut(c.bits, (0, 1, 0, 0)), (0,))):
            with self.assertRaises(ValueError):
                op()

    def test_empty_graph_and_bounds(self):
        net = Net(2, [])
        c = net.load((1, 0))
        self.assertEqual(net.run(c, limit=0).readable, 0)
        self.assertEqual(net.explore(c, c)["orders"], 1)
        with self.assertRaises(ValueError):
            net.run(c, backward=0)
        net = example()
        c = net.load((0,) * 4)
        with self.assertRaises(Cutoff):
            net.run(c, limit=5)
        with self.assertRaises(Cutoff):
            net.explore(c, c, states=2)
        with self.assertRaises(Cutoff):
            net.explore(c, c, transitions=1)

from dataclasses import replace
from itertools import product
from unittest import TestCase

import networkx as nx

from stlocal.geometry import Router, paths_for, CapacityError, Packet, SPLIT, pack, unpack
from stlocal.m6 import traffic
from stlocal.net import Cutoff


class Geometry(TestCase):
    def test_naming_and_topology(self):
        frames = (((1, 1), (0,)), ((0, 0), (1,)))
        graph = Router(paths_for(2, 1))
        renamed = Router((("other", "name"), ("z",)))
        self.assertEqual(sorted(len(x) - 2 for x in nx.all_simple_paths(graph.graph, "S", "J")), [1, 2])
        for p in ("fifo", "lifo", "seed17"):
            _, tr = graph.run(graph.start(frames), p)
            _, other = renamed.run(renamed.start(frames), p)
            without_site = lambda log: [{k: v for k, v in row.items() if k != "site"} for row in log]
            self.assertEqual(without_site(tr), without_site(other))
            cuts = [r for r in tr if r["event"] == "pack"]
            self.assertEqual([r["clocks"] for r in cuts], [[2, 1], [0, 2]])
            self.assertEqual(cuts[0]["links"][0], SPLIT)
            self.assertNotEqual(cuts[1]["links"][0], SPLIT)

    def test_disjoint_events_and_reverse(self):
        for a, b in product((1, 2), repeat=2):
            machine = Router(paths_for(a, b))
            for frames in traffic(a, b, 1):
                start = machine.start(frames)
                after_a = machine.step(start, "A")
                after_b = machine.step(start, "B")
                self.assertEqual(start.lanes[1], after_a.lanes[1])
                self.assertEqual(machine.step(after_a, "B"), machine.step(after_b, "A"))
                end, _ = machine.run(start, "fifo")
                self.assertEqual(machine.run(end, "lifo", True)[0], start)
                self.assertEqual(tuple(lane.delivered[0] for lane in end.lanes), frames[0])

    def test_local_inverse_has_no_copy_of_cargo(self):
        r = Router(paths_for(2, 1))
        state = r.start((((0, 1), (1,)),))
        for op in ("A", "A", "B"):
            state = r.step(state, op)
        packed = r.step(state, "pack")
        self.assertFalse(any(l.cargo or l.delivered for l in packed.lanes))
        self.assertFalse(any(t for l in packed.lanes for t in l.samples))
        mutated = replace(packed, buffers=(pack((0, 0)), packed.buffers[1]))
        self.assertNotEqual(r.step(mutated, "pack", True), state)
        self.assertEqual(r.step(packed, "pack", True), state)

    def test_controls(self):
        with self.assertRaises(CapacityError):
            pack((1, 1), 0)
        self.assertEqual(unpack(pack((1, 0), 0), 2), (1, 0))
        r = Router(paths_for(1, 1))
        initial = r.start((((0,), (0,)),))
        with self.assertRaises(Cutoff):
            r.run(initial, "fifo", limit=1)
        for f in (lambda: paths_for(0, 2), lambda: Router((("a", "a"), ("b",))),
                  lambda: r.step(initial, "pack"), lambda: r.step(initial, "release", True),
                  lambda: r.run(initial, "fifo", 1), lambda: r.run(initial, "fifo", limit=-1),
                  lambda: unpack(Packet(1, SPLIT), 1), lambda: unpack(Packet(1, ()), 2)):
            with self.assertRaises(ValueError):
                f()

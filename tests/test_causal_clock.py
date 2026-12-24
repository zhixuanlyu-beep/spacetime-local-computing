from dataclasses import replace
from itertools import product
import unittest

from stlocal.causal_clock import (Packet, Unready, Wave, backward, background, expose,
                                  forward, rewind, tags_only)
from stlocal.m18 import interference, nonzero_tag_control, run_order_audit


class CausalClockTest(unittest.TestCase):
    def test_local_switch_has_actual_edges_and_involves_no_erase(self):
        start = background(20, (0, 2, 1, 1), (0, 2, 2))
        live = start.particle().validate()
        self.assertEqual(live.ring.cells, start.ring.cells)
        self.assertEqual(len(list(live.edges())) - len(list(start.edges())), 2)
        self.assertEqual(live.particle(), start)
        self.assertFalse(background(20, (0, 2, 2, 1)).particle().active)
        with self.assertRaises(Unready):
            live.fire(-2).toggle(1)

    def test_occupancy_phase_and_wire(self):
        for bit, phase, link in product((0, 1), (0, 2), (False, True)):
            start = background(20, (0, 3, bit, 2), (0, 2, 2))
            end, (first, second) = forward(start, phase, link)
            check, paths = forward(start, phase, link, True)
            self.assertEqual(end, check)
            self.assertNotEqual(paths[0], first)
            self.assertEqual((first.count(0), second.count(0)), (2, 2))
            self.assertEqual(end.first.ticks(), (2+2*bit, 2))
            self.assertEqual(end.first.port(), bit ^ (phase//2))
            self.assertEqual(end.second.ticks(), (2+2*(phase//2 if link else bit), 2))
            self.assertEqual(backward(end, phase, link), start)
            self.assertEqual(tags_only(end.world, end.first.field, end.second.field, phase, link), start)

    def test_echo_and_full_hidden_record(self):
        armed = background(20, (0, 0, 1, 0)).particle()
        out = interference(armed)
        self.assertEqual(out["echo"]["updates"], [(4, 2), (2, 4)])
        self.assertEqual(out["zero"]["reading"]["visibility"], 0.)
        self.assertEqual(out["eigen"]["reading"]["visibility"], 1.)
        self.assertEqual(out["record"]["reading"]["visibility"], 0.)
        self.assertEqual(out["unrecord"]["reading"]["visibility"], 1.)

    def test_order_count_and_bounds(self):
        for bit, ways in [(0, 5775), (1, 20673945600)]:
            world = background(20, (0, 0, bit, 0)).particle()
            self.assertEqual(run_order_audit(world, 100000)["orders"], ways)
        with self.assertRaisesRegex(ValueError, "cycle"):
            forward(background(3, (0, 0, 1, 0)), 2, True, guard=True)

    def test_nonzero_initial_tag_and_broken_instruments(self):
        self.assertFalse(nonzero_tag_control()["tags_only_inverse"])
        world = background(20, (0, 0, 0, 0))
        end, pkt, _ = expose(world, Wave.source().mix())
        with self.assertRaises(ValueError):
            rewind(end, replace(pkt, counters=(8,)*len(pkt.counters)))
        with self.assertRaises(Unready):
            Packet(Wave.source().mix(), ()).port()

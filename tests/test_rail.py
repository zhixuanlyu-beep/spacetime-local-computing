"""Local program, damaged controls, costs and external M28 checks."""
from collections import Counter
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from stlocal.ballot import Ballot
from stlocal.cut_memory import Pattern
from stlocal.dilation import Boundary
from stlocal.dyadic import Capacity
from stlocal.m28 import Views, echo, interrupted, prefixes, snapshot
from stlocal.rail import L, R, MODES, Machine, Trace, compile_route, rank, terminal
from stlocal.rail_probe import prepare, query
from stlocal.rail_packing import OUTPUT, cycles, exchange, report, scalar
from stlocal.evidence import check as compare, parse
from tools.check_rail import check, load


class RailTests(TestCase):
    def test_rebuild_late_packing(self):
        compare(report(), parse(OUTPUT.read_bytes()))

    def test_gate_paths_fix_every_unrelated_input(self):
        for x in range(16):
            for y in range(16):
                gates = list(exchange(x, y))
                self.assertEqual(len(gates), max(0, 2*(x ^ y).bit_count()-1))
                for z in range(16):
                    output = scalar(z, gates)
                    self.assertEqual(output, y if z == x else x if z == y else z)
                    self.assertEqual(scalar(output, gates, True), z)
        self.assertEqual(list(cycles([1, 2, 4], [2, 3, 4], 5)), [[1, 2, 3], [4]])
        with self.assertRaises(ValueError):
            list(cycles([1, 2], [2, 2], 5))

    def test_archive_accounts(self):
        _, previous = load(23, "cuts")
        report, raw = load(28, "observer")
        for mode in MODES:
            check(mode, previous, report[mode], raw[mode])

    def test_calibration_cannot_supply_runtime(self):
        state = prepare("ranked", 172)
        a, b = (compile_route("ranked", side) for side in (False, True))
        self.assertNotEqual(a.instructions, b.instructions)
        with (patch("stlocal.rail.seed", side_effect=AssertionError),
              patch("stlocal.rail.terminal", side_effect=AssertionError),
              patch("stlocal.rail.opportunities", side_effect=AssertionError),
              patch("stlocal.rail.receive", side_effect=AssertionError),
              patch("stlocal.rail.send", side_effect=AssertionError),
              patch("stlocal.rail.Ballot.prepare", side_effect=AssertionError)):
            end = Machine(a, state).run()
            self.assertEqual(end.register, 172)
            self.assertEqual(Machine(b, end, undo=True).run(True), state)

    def test_record_vs_storage(self):
        raw, ranked = [compile_route(mode).costs() for mode in ("raw", "ranked")]
        self.assertEqual(raw["hops"], ranked["hops"])
        self.assertEqual(raw["retained"]-ranked["retained"], 5)
        self.assertEqual(ranked["mutable_layout"]-raw["mutable_layout"], 15)
        for layout in (raw, ranked):
            for key in ("actions", "hops"):
                self.assertEqual(layout[key], sum(s[key] for s in layout["segments"].values()))

    def test_physical_measurement_and_every_cut(self):
        for mode, index in (("fixed", 0), ("paired", 701), ("ranked", 17003), ("raw", 17003)):
            initial = prepare(mode, index)
            a, b = compile_route(mode), compile_route(mode, True)
            ref, inv = Trace(), Trace()
            end = Machine(a, initial).run(audit=ref)
            self.assertEqual(replace(end, register=0), terminal())
            self.assertEqual(Machine(b, end, undo=True).run(True, audit=inv), initial)
            self.assertEqual(Counter(ref.fired), Counter(inv.fired))
            self.assertNotEqual(ref.fired, inv.fired[::-1])
            self.assertEqual(prefixes(a, initial, end.register), len(a.instructions))

    def test_each_broken_edge_undoes_without_crossing(self):
        for mode in MODES:
            a = compile_route(mode)
            for x in range(L, R):
                result = interrupted(a, prepare(mode, 0), link=x)
                self.assertTrue(result["recovered"])
                self.assertIn(result["site"], (x, x+1))

    def test_unavailable_ports_and_damaged_payload(self):
        a = compile_route("ranked")
        observer = Machine(a, prepare("ranked", 0))
        with self.assertRaises(Boundary):
            observer.mark(0, 1)
        snap = snapshot(observer)
        with self.assertRaises(Boundary):
            observer.step(blocked=-1)
        self.assertEqual(snap, snapshot(observer))
        observer.run()
        observer.token.carry = 1
        with self.assertRaises(Pattern):
            observer.output()
        observer.token.carry = 0
        observer.delta[-16] = 1
        with self.assertRaises(Pattern):
            observer.output()
        observer.delta[-16] = 0
        observer.word = 1
        with self.assertRaises(Pattern):
            observer.output()

    def test_mark_on_dirty_input(self):
        observer = Machine(compile_route("ranked"), prepare("ranked", 101))
        observer.run()
        for w in (0, 1, 7, 15):
            bits = (1 << w)-1
            changed = observer.mark(bits, w)
            self.assertEqual(changed, bits ^ (101 & bits))
            self.assertEqual(observer.mark(changed, w), bits)
        with self.assertRaises(Capacity):
            observer.mark(2, 1)
        self.assertEqual(echo([0, 0, 1, 1], 1)["echo"], [1, 2])
        self.assertEqual(echo([0, 0, 0, 1], 1)["echo"], [5, 8])

    def test_bad_codes(self):
        a = compile_route("ranked")
        for code in (-1, True, 20020, 32767, 32768):
            with self.assertRaises(Pattern):
                Machine(a, replace(terminal(), register=code), undo=True)
        with self.assertRaises(Capacity):
            Machine(a, prepare("ranked", 0), capacity=14)
        for word in (-1, True, 0, 1 << 20):
            with self.assertRaises(Pattern):
                rank(word)
        self.assertEqual(rank(Ballot.expand(20019)), 20019)

    def test_same_near_graph_cannot_identify_a_distant_event(self):
        views = Views(compile_route("paired"))
        for i in (0, 64):
            views.add(i, prepare("paired", i).world)
        results = views.report()
        self.assertEqual(results["incident"][14]["witness"], [0, 64])
        self.assertEqual(results["incident"][15]["bits"], 0)
        self.assertEqual(results["sensors"][15]["bits"], 1)
        self.assertEqual(results["sensors"][16]["bits"], 0)

    def test_live_probe(self):
        for mode in ("raw", "ranked", "paired"):
            answer = query(mode, 0, swap=17)
            self.assertTrue(answer["cleared"] and answer["expected_origin"])
            self.assertFalse(answer["same_origin"])
            self.assertTrue(query(mode, 17, blocked=0)["rolled_back"])
        for bad in ({"origin": 20020}, {"origin": 0, "blocked": -17}, {"origin": 1, "blocked": 0, "swap": 1}):
            with self.assertRaises(ValueError):
                query("ranked", **bad)

from collections import Counter
from dataclasses import asdict, replace
from itertools import product
import unittest

from stlocal.causal_clock import background, forward, tags_only
from stlocal.cut_memory import (Audit, Boundary, Capacity, Pattern, Unready, Window, advance,
                               receive, retreat, send)
from stlocal.evidence import parse, path_for
from stlocal.m19 import archive
from stlocal.m23 import digest, prelim, signed, tagged


class CutRecordTests(unittest.TestCase):
    def setUp(self):
        self.w = Window(2)
        self.base = background(20, (0, 0, 1, 0), (0, 2, 2))

    def test_code_and_xor_uncompute_on_all_small_assignments(self):
        full, paired = Window(1, "full"), Window(1, "paired")
        possible = set()
        for mask in range(256):
            s = signed(self.base, full, mask)
            self.assertEqual(full.encode(s), mask)
            self.assertEqual(full.encode(s, 129), mask ^ 129)
            self.assertEqual(full.encode(s, mask), 0)
            try:
                code = paired.encode(s)
            except Pattern:
                continue
            possible.add(code)
            self.assertEqual(paired.encode(s, code), 0)
        self.assertEqual(possible, set(range(16)))
        for k in (1, 2, 3):
            self.assertEqual(Window(k).width, 6*k-2)
            self.assertEqual(Window(k, "full").width, 12*k-4)
            self.assertEqual(Window(k, "fixed").width, 0)

    def test_actual_all_tag_collision_and_bit_control(self):
        # Gather both outcomes with the original instrument and a different order.
        other = self.base.fire(-4)
        self.assertNotEqual(self.base, other)
        a, log_a = forward(self.base, 2, True)
        b, log_b = forward(other, 2, True, True)
        self.assertEqual((a.world, a.first.field, a.second.field),
                         (b.world, b.first.field, b.second.field))
        self.assertEqual(Counter(log_a[0])-Counter(log_b[0]), {-4: 1})
        self.assertNotEqual(a.first.counters, b.first.counters)
        end = send(self.base, self.w, 2, True)
        self.assertEqual(receive(end, self.w, 2, True), self.base)
        self.assertEqual(receive(replace(end, register=end.register ^ 1), self.w, 2, True), other)
        self.assertRaises(Pattern, send, other, Window(2, "fixed"), 2, True)

    def test_full_collision_archive(self):
        raw = archive("M23-cuts.json.gz")
        members = raw["collisions"]
        self.assertEqual(len({r["start_digest"] for r in members}), 1024)
        self.assertEqual({r["code"] for r in members}, set(range(1024)))
        terminals = {r["terminal_digest"] for r in members}
        self.assertEqual(terminals, {digest(raw["witness"]["common_end"])})
        for example in raw["witness"]["examples"]:
            s = prelim(self.base, self.w, example["mask"])
            self.assertEqual(digest(example["start"]), digest(asdict(s)))
            end, logs = forward(s, 2, True)
            self.assertEqual(digest(logs), digest(example["events"]))
            self.assertIn(digest([asdict(v) for v in (end.world, end.first.field, end.second.field)]),
                          terminals)

    def test_balance_after_every_single_firing(self):
        for mask, bit in product((0, 31, 519, 1023), (0, 1)):
            s = prelim(self.base, self.w, mask)
            world = s.particle()
            counts = Counter()
            active = 0
            for switch in (0, bit):
                world = world.toggle(switch)
                k = 0
                while k < 2:
                    site = world.prerequisite(bool(bit))
                    world = world.fire(site)
                    counts[site] += 1
                    if site == 0:
                        k += 1
                        active += int(world.active)
                    for w in (self.w, Window(2, "full")):
                        observed = dict(w.balances(world, w.encode(s), counts[0], active, False))
                        observed[0] = counts[0]
                        self.assertEqual(counts, Counter(observed))

    def test_no_hidden_event_audit_or_fresh_origin_required(self):
        s = tagged(self.base)
        a, b = Audit([]), Audit([])
        end = send(s, self.w, 2, True, audits=(a, b))
        a.events[:] = [99, -17]
        b.events.clear()
        self.assertEqual(receive(end, self.w, 2, True), s)
        self.assertEqual(receive(end, self.w, 2, True, right=False), s)
        self.assertEqual(end.world.ring.cells[18], s.ring.cells[18])
        far = background(20, (0, 0, 0, 0))
        cells = list(far.ring.cells)
        cells[18] = replace(cells[18], name=replace(cells[18].name, tag=1))
        far = replace(far, ring=replace(far.ring, cells=tuple(cells)))
        w = Window(2, "fixed")
        end = send(far, w, 0, True)
        self.assertNotEqual(tags_only(end.world, end.first, end.second, 0, True), far)
        self.assertEqual(receive(end, w, 0, True), far)

    def test_pilot_two_ports_and_odd_controls(self):
        for k in (1, 3):
            w = Window(k)
            start = background(28, (0, 0, 1, 0), (0, 2, 2))
            for q in (0, 2):
                self.assertRaisesRegex(Unready, "superposition", send, start, w, q, True)
                free = send(start, w, q, False)
                self.assertEqual(free.first.ports(), (0, 1))
                self.assertEqual(receive(free, w, q, False), start)
            for q in (1, 3):
                fixed = send(start, w, q, True)
                self.assertEqual(len(fixed.first.ports()), 1)
                self.assertEqual(receive(fixed, w, q, True), start)

    def test_escape_storage_and_caps(self):
        self.assertRaises(ValueError, Window, True)
        self.assertRaises(ValueError, Window, 2, "unknown")
        self.assertRaises(Boundary, self.w.fit, background(16, (0, 0, 1, 0)))
        # All left arrows point inward, requiring a predecessor beyond the frame.
        self.assertRaises(Boundary, send, signed(self.base, Window(1, "full"), 0),
                          Window(1, "full"), 2, True)
        self.assertRaises(Capacity, advance, self.base.particle(), self.w, limit=1)
        end = send(self.base, self.w, 2, True)
        self.assertRaises(Capacity, retreat, end.world, self.w, end.register, True, limit=1)
        for code in (-1, 1 << self.w.width, 0.0, False):
            self.assertRaises(ValueError, receive, replace(end, register=code), self.w, 2, True)

    def test_census_preserves_all_failures(self):
        d = parse(path_for("M23").read_bytes())["result"]
        self.assertEqual(d["original"]["outcomes"], {"restored": 2048})
        self.assertEqual(d["arbitrary"]["primary"]["attempts"], 512)
        self.assertEqual(d["arbitrary"]["supplement"]["attempts"], 512)
        self.assertEqual(d["paired_eligible"], 32)
        self.assertGreater(d["arbitrary"]["primary"]["outcomes"]["escape"], 0)
        self.assertEqual(d["scale"]["primary"]["outcomes"]["two_ports"], 48)
        self.assertEqual(d["scale"]["supplement"]["outcomes"], {"restored": 48})
        self.assertEqual(d["collisions"]["minimum_bits"], self.w.width)
        self.assertTrue(d["nonzero"]["bounded_recovery"])
        self.assertEqual(sum(r["outcome"] == ["ValueError", "directed cycle"]
                             for r in d["short"]), 4)

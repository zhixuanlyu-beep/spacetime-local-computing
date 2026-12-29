"""M59 local guards, bit circulation and timing without a fixed rate pair."""
from itertools import product
import random
import unittest

from stlocal.edition import spec
from stlocal.m19 import archive
from stlocal.stream_law import material_turn, predict
from stlocal.stream_ring import StreamRing, compile_rules, rise
from stlocal.stream_runs import compare, free, lost_cell, mass, mismatch, reverse_prefix
from tools.check_stream import Coordinates, example


class StreamTests(unittest.TestCase):
    def test_local_inverses(self):
        for active in (True, False):
            (forward, inverse), _ = compile_rules(active)
            self.assertEqual(len(forward), 28 if active else 32)
            for (site, a, b, q, u), result in forward.items():
                self.assertEqual(inverse[site, *result], (a, b, q, u))
                if site == "F":
                    self.assertEqual(q.bit_count()+u, result[2].bit_count()+result[3])
                if site == "C":
                    self.assertEqual(b == 1, active and rise(q >> 1))
        first, second = lost_cell()
        self.assertEqual(first["now"].queues[0] % 4, second["now"].queues[0] % 4)
        self.assertNotEqual(first["past"].chords, second["past"].chords)

    def test_guard_does_not_consult_other_end_or_hands(self):
        ring = StreamRing(4, 5)
        a = ring.entrance(1 << (ring.s+ring.t-3), "0011")
        x = ring.regions[0].fast
        first = ring.move(a, x)
        self.assertEqual(first.chords, (1, -1))
        for b, hands in product((0, 3, 6), (0, 1, 35, 255)):
            other = a._replace(queues=(0, b), hands=hands, cells=a.cells ^ 1,
                               black=a.black ^ (1 << 2))
            dst = ring.move(other, x)
            self.assertEqual(dst.chords, first.chords)
            self.assertEqual(dst.queues, (first.queues[0], b))
            self.assertEqual(dst.read(1), other.read(1))
            self.assertEqual(dst.read(0), ((hands+1) % 4, other.read(0)[1]))
            self.assertEqual(ring.move(dst, x, True), other)

    def test_reject_bad_boundary(self):
        ring = StreamRing(2, 3)
        for bits, delays in (("", (0, 0)), ("01", (1, 0)), ("11", (0, 5)),
                             ("11", (0, 8)), ("0a", (0, 0)), ("0", (0,))):
            self.assertRaises(ValueError, ring.entrance, 0, bits, delays)
        off = StreamRing(2, 3, False)
        self.assertEqual(predict(off, off.entrance(0, "01", (1, 5))).visits, 8)
        self.assertRaises(ValueError, ring.entrance, 8, "11")
        self.assertRaises(ValueError, free, ring, ring.entrance(0, "10"), 0)

    def test_different_rates_matched_mass(self):
        for enabled, counts in ((True, (63, 72, 63)), (False, (56, 56, 56))):
            ring = StreamRing(2, 4, enabled)
            for bits, total in zip(("110", "101", "011"), counts, strict=True):
                initial = ring.entrance(0, bits)
                for row in compare(ring, initial, 56):
                    self.assertEqual(row["stop"].read(), (total % 4, 0))
                    self.assertEqual(row["read"][-1][1], total)
                    self.assertEqual(mass(row["stop"]), 2)
                    self.assertTrue(row["inverse_reorders"])

    def test_random_partial_cuts_and_reversed_frontiers(self):
        # Never use event order to restore a state, even at non-entry cuts.
        r = random.Random(5901)
        for s, t in ((2, 2), (2, 5), (5, 3), (7, 14)):
            ring = StreamRing(s, t)
            word = r.randrange(1 << (s+t-2))
            bits = "".join(r.choice("01") for _ in range(t-1))
            start = current = ring.entrance(word, bits, (6, 2))
            model = Coordinates(s, t, word, bits, (6, 2))
            counts = [0]*ring.n
            for step in range(250):
                self.assertEqual(ring.audit(current), model.decode(counts))
                self.assertEqual(set(ring.choices(current, True)), model.ready(counts, True))
                available = ring.choices(current)
                self.assertEqual(set(available), model.ready(counts))
                x = r.choice(sorted(available))
                current = available[x]
                counts[x] += 1
                if step % 19 == 0:
                    self.assertEqual(reverse_prefix(ring, current, counts, step % 2)[0], start)

    def test_pressure_and_return(self):
        for s, t in ((2, 4), (4, 2), (5, 6)):
            ring = StreamRing(s, t)
            for word in (0, (1 << (s+t-2))-1):
                start = ring.entrance(word, "1"*(t-1), (7, 7))
                p = predict(ring, start)
                self.assertEqual(p.visits, p.length)
                for high in (False, True):
                    self.assertGreater(material_turn(ring, start, p, high), 0)
        self.assertEqual([len(mismatch(*args, False)["path"]) for args in ((2, 4), (5, 6))],
                         [24, 36])

    def test_independent_rejection(self):
        record = archive("M59-streams.json.gz")["comparisons"]["rise"]["101"]
        count = spec("M59")["witness"]["closures"]
        example(record, True, count)
        record["runs"][0]["stop"][-1] ^= 1
        self.assertRaises(ValueError, example, record, True, count)

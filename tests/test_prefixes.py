"""Independent controls for ranking the larger, causally dependent prefix family."""
from itertools import product
import unittest

from stlocal.ballot import Ballot, walk
from stlocal.causal_clock import background, forward
from stlocal.cut_memory import Pattern, Window, receive, send
from stlocal.evidence import parse, path_for
from stlocal.lab import origins
from stlocal.m19 import archive
from stlocal.m23 import signed
from stlocal.prefixes import FULL, LEFT_BITS, build


class PrefixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.book, cls.left, cls.right, cls.dimensions = build()

    def test_rank_is_a_bijection_including_multiple_firings(self):
        book = self.book
        self.assertEqual((len(self.left), len(self.right), book.size), (1430, 14, 20020))
        self.assertEqual((book.width, book.k), (15, 2))
        possible = {x | y for x, y in product(self.left, self.right)}
        self.assertEqual(possible, {book.expand(i) for i in range(book.size)})
        for word in (-1, book.size, (1 << book.width)-1, False, 1.0):
            self.assertRaises(Pattern, book.expand, word)
        invalid = signed(background(20, (0, 0, 1, 0)), FULL, 0)
        self.assertRaises(Pattern, book.encode, invalid)
        self.assertTrue(any(len(w) > len(set(w)) for _, w in self.left.values()))

    def test_isolated_arm_transitions_against_archive(self):
        summary = parse(path_for("M23").read_bytes())["result"]["prefixes"]
        stored = archive("M23-cuts.json.gz")["prefixes"]
        for side, arm, offset in [("left", self.left, 0), ("right", self.right, LEFT_BITS)]:
            stats = self.dimensions[side]
            self.assertEqual(stats["sinks"], 1)
            self.assertEqual(stats["cuts"], summary[side]["cuts"])
            self.assertEqual(stats["transitions"], stats["merged"] + stats["cuts"]-1)
            self.assertEqual(stored[side], [[key >> offset, list(arm[key][1])] for key in sorted(arm)])
        self.assertEqual(stored["rank_to_class"], [[i, 0] for i in range(self.book.size)])
        self.assertEqual(stored["failures"], [])
        self.assertEqual((summary["minimum_bits"], summary["rank_bits"]), (15, 15))

    def test_table_free_reflection_counter(self):
        for side, right, width in ((self.book.left, False, 14), (self.book.right, True, 6)):
            valid = dict(zip(side, range(len(side))))
            for code in range(1 << width):
                if code in valid:
                    self.assertEqual(walk(width, code, right=right), valid[code])
                else:
                    self.assertRaises(Pattern, walk, width, code, right=right)
        for rank in range(self.book.size):
            self.assertEqual(self.book.expand(rank), Ballot.expand(rank))
        self.assertRaises(Pattern, Ballot.expand, 20020)

    def test_live_comparison_swaps_only_the_record(self):
        for large, a, b in ((False, 0, 1), (True, 0, 20019), (True, 51, 5921)):
            r = origins(a, b, ranked=large, trace=True)
            self.assertTrue(r["different_origins"] and r["same_graph_with_tags"] and r["same_fields"])
            self.assertTrue(r["swapping_record_recovers_second"])
            self.assertNotEqual(r["cases"][0]["record"], r["cases"][1]["record"])
        self.assertFalse(origins(9, 9)["different_origins"])
        self.assertRaises(ValueError, origins, 0, 20020, True)
        self.assertRaises(ValueError, origins, -1, 1023)

    def test_longest_physical_prefix_and_original_counter_method(self):
        raw = background(20, (0, 0, 1, 0), (0, 2, 2))
        longest = tuple(max(arm.values(), key=lambda row: len(row[1]))[1]
                        for arm in (self.left, self.right))
        left_first = right_first = raw
        for x in longest[0] + longest[1]:
            left_first = left_first.fire(x)
        for x in longest[1] + longest[0]:
            right_first = right_first.fire(x)
        self.assertEqual(left_first, right_first)
        self.assertRaises(Pattern, Window(2).encode, right_first)
        end, _ = forward(raw, 2, True)
        other, _ = forward(left_first, 2, True, True)
        self.assertEqual((end.world, end.first.field, end.second.field),
                         (other.world, other.first.field, other.second.field))
        sample = send(right_first, self.book, 2, True, right=True)
        self.assertEqual(receive(sample, self.book, 2, True, right=False), left_first)
        self.assertEqual(self.book.encode(left_first, sample.register), 0)

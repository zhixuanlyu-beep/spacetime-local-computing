"""M32 closed directions, counterexamples, and independent finite graph checks."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from itertools import product
import json
import unittest

from stlocal.edition import spec
from stlocal.evidence import parse, path_for
from stlocal.m19 import archive
from stlocal.m32 import cuts, census, replay
from stlocal.twin import Board, frequencies, follow, prediction
from stlocal.twin_probe import inspect, main
from tools.check_twins import Explicit, audit


class DirectionTests(unittest.TestCase):
    def test_reject_bad_parameters_and_incomplete_cuts(self):
        for args in ((1, 2, "same", 3), (2, 1, "mirror", 3), (2, 2, "other", 1),
                     (2, 2, "mirror", 4), (2, 2, "same", True)):
            with self.assertRaises(ValueError):
                Board(*args)
        board = Board(2, 2, "mirror", 3)
        seed = board.seed(0)
        for word in (-1, 4, False):
            with self.assertRaises(ValueError):
                board.seed(word)
        for other in (-1, 1 << 10, True):
            self.assertFalse(board.valid(other))
        for x in (-1, 8, 0):
            with self.assertRaises(ValueError):
                board.apply(seed, x)
        with self.assertRaises(ValueError):
            prediction(board, board.apply(seed, 1), 1, 1)
        with self.assertRaises(ValueError):
            prediction(board, seed, -1, 0)
        with self.assertRaises(ValueError):
            Board(2, 3, "same", 3).construction(0)
        self.assertEqual(follow(board, seed, limit=1)["status"], "budget")

    def test_explicit_all_eight_site_orientations_even_unreachable(self):
        for layout, mask in product(("same", "mirror"), range(4)):
            board = Board(2, 2, layout, mask)
            direct = Explicit(2, 2, layout, mask)
            edges = direct.ring + direct.chords
            for flags in product((0, 1), repeat=len(edges)):
                state = tuple(e[::-1] if b else e for e, b in zip(edges, flags, strict=True))
                code = direct.code(state)
                self.assertEqual(board.valid(code), direct.legal(state))
                for back in (False, True):
                    actual = {x for x in range(8) if board.candidate(code, x, back) is not None}
                    self.assertEqual(actual, direct.options(state, back))
                    for x in actual:
                        self.assertEqual(board.candidate(code, x, back), direct.code(direct.edit(state, x)))

    def test_mirror_witness_and_free_run_have_no_quota_input(self):
        board = Board(2, 2, "mirror", 3)
        for word in range(4):
            start = board.seed(word)
            for high in (False, True):
                expected = [1, 1, 1, 1, 1, 2, 2, 1]
                period = board.construction(start, high)
                self.assertEqual(replay(board, start, period), (start, expected))
                row = follow(board, start, high)
                self.assertEqual(row["period_counts"], expected)
                self.assertEqual(row["refused"], 0)
        self.assertEqual(follow(board, board.seed(0), True)["start"], 4)

    def test_unbalanced_has_no_period_and_equal_ordinary_rates(self):
        for layout in ("same", "mirror"):
            for mask in ((0, 1, 2, 3) if layout == "same" else (0, 1, 2)):
                b = Board(3, 2, layout, mask)
                start = b.seed(6)
                measured = follow(b, start)
                if mask:
                    self.assertEqual(measured["status"], "terminal")
                    self.assertIsNone(frequencies(b))
                else:
                    self.assertEqual(measured["period_counts"], [1]*b.n)

    def test_opposite_prefix_needs_separate_arc_bounds(self):
        board = Board(2, 2, "mirror", 3)
        start = board.seed(0)
        self.assertEqual(prediction(board, start, 1, 2), ([-1, 2], None))
        _, moves, _, _, _, _ = census(board)
        _, rows = cuts(board, start, moves, 2)
        self.assertEqual(rows[5], [1, 2, [-1, 2], None, None, None, True])
        self.assertEqual(rows[8][3], [2, 2, 2, 2, 2, 4, 4, 2])

    def test_same_orientation_global_cycle_refusal_breaks_a_diamond(self):
        board = Board(2, 2, "same", 3)
        row = inspect(board, 0, [1, 5, 6, 2], (1, 1))
        self.assertEqual(row["current_state"], 836)
        self.assertEqual(row["choices"], {3: 328, 7: 644})
        self.assertEqual(row["noncommuting_pairs"], [[3, 7]])
        for state, last in ((328, 7), (644, 3)):
            self.assertEqual(board.choices(state), ({}, [last]))
            self.assertEqual(board.candidate(state, last), 136)
            self.assertFalse(board.valid(136))
            with self.assertRaisesRegex(ValueError, "directed cycle"):
                board.apply(state, last)
        self.assertEqual(board.apply(328, 3, True), 836)
        self.assertEqual(board.apply(644, 7, True), 836)

    def test_command_witness(self):
        result = StringIO()
        with redirect_stdout(result):
            main(["2", "2", "--word", "0x0", "--ask", "1", "2", "--high", "--detail"])
        row = json.loads(result.getvalue())
        self.assertTrue(row["entry_recovered"])
        self.assertEqual(row["free_from_current"]["period"], 10)
        self.assertIsNone(row["predicted_min_visits"])
        for args in (["1", "2"], ["2", "2", "--prefix", "0"], ["2", "2", "--word", "4"]):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                main(args)


class TwinArchiveTests(unittest.TestCase):
    def test_independent_explicit_replay(self):
        summary = parse(path_for("M32").read_bytes())["result"]
        raw = archive("M32-directions.json.gz")
        observed = audit(spec("M32"), summary, raw)
        self.assertEqual(observed["seeds"], 544)
        self.assertEqual(observed["large_seeds"], 28)
        self.assertEqual(observed["failed_pairs"], 6)
        self.assertEqual(observed["wrong_total_only"], 4074)
        self.assertEqual(observed["reachable_cuts"], 2367)
        self.assertEqual(summary["per_layout"]["mirror/3"]["can_terminal"], 0)
        self.assertEqual(summary["per_layout"]["same/3"]["can_cycle"], 0)

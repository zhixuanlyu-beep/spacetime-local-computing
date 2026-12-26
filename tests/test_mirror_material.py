from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import StringIO
from math import lcm
import unittest

from stlocal.dyadic import Atom, Capacity, Conflict
from stlocal.edition import spec
from stlocal.evidence import check, parse, path_for
from stlocal.m19 import archive
from stlocal.m33 import Trial, projected, schedules
from stlocal.mirror_grid import Grid, cycle_lengths, period, permute, restricted
from stlocal.mirror_material import measure, start, undo
from stlocal.mirror_probe import main, probe
from stlocal.period_law import lengths, order, predict
from stlocal.protocol import ROOT
from tools.check_material import audit
from tools.check_periods import experiment


class MaterialTests(unittest.TestCase):
    def test_dimensions_and_rejections(self):
        for d in (-1, 0, 3, True):
            with self.assertRaises(ValueError):
                Grid(2, 2, d)
        grid = Grid(2, 2, 4)
        self.assertEqual(grid.slots, 44)
        self.assertEqual(grid.widths, (8, 8, 8, 4, 4, 4, 4, 4))
        for word in (-1, 1 << grid.lanes, True):
            with self.assertRaises(ValueError):
                start(grid, 0, word)
        with self.assertRaises(ValueError):
            grid.block(4)
        with self.assertRaises(ValueError):
            grid.permutation([-1])
        with self.assertRaises(ValueError):
            restricted((0, 2, 1), [0, 1])
        with self.assertRaises(ValueError):
            cycle_lengths((0, 0, 2))
        with self.assertRaises(ValueError):
            lengths(2, 2, 4)

    def test_admissible_entry_overflows_only_when_joining(self):
        grid = Grid(2, 2, 4)
        data = grid.profile("fast", 0)
        trial = Trial(grid, 0, data, 4, 2)
        route = grid.board.construction(trial.initial.state)
        self.assertFalse(trial.run(route))
        self.assertEqual(trial.status, "capacity")
        self.assertEqual(trial.rejected, 0)
        self.assertTrue(trial.finish(True)["restored"])
        other = Trial(grid, 0, data, 8, 2)
        self.assertTrue(other.run(route))
        self.assertEqual(other.peak["slow"], 8)
        with self.assertRaises(Capacity):
            start(grid, 0, grid.profile("full", 0), 4)

    def test_single_particle_disappears_from_black_ports_only(self):
        row = probe(2, 2, lane=8)
        self.assertTrue(row["same_directions"])
        self.assertEqual((row["black_particles"], row["gray_particles"]), (0, 1))
        self.assertEqual(row["payload"], "0x10000")
        self.assertFalse(row["same_payload"])
        self.assertTrue(row["restored"])
        two = probe(2, 2, lane=8, cycles=2)
        self.assertTrue(two["same_payload"])
        self.assertFalse(two["same_tagged"])
        self.assertEqual(two["measured_order"], 14)

    def test_free_transient_is_not_reset(self):
        row = probe(2, 2, word=0, d=4, high=True, free=True, cycles=14)
        self.assertEqual(row["direction_period"], 10)
        self.assertEqual(row["transient_events"], 4)
        self.assertEqual(row["payload"], row["period_entry_payload"])
        self.assertNotEqual(row["payload"], row["initial_payload"])
        self.assertFalse(row["same_tagged"])
        self.assertTrue(row["restored"])
        self.assertGreater(row["end_sizes"]["name_bits"], row["origin_sizes"]["name_bits"])

    def test_known_empty_and_mixed_labels_with_wrong_counters(self):
        grid = Grid(3, 2, 2)
        data = grid.profile("mixed", 3)
        world = start(grid, 3, data)
        self.assertEqual(world.payload(grid), data)
        self.assertEqual(world.cells[0].name, Atom(0))
        before = measure(grid, world)
        with self.assertRaises(ValueError):
            undo(grid, world, [0]*3, 4)
        with self.assertRaises(ValueError):
            undo(grid, world, [-1]*grid.n, 4)
        with self.assertRaises(ValueError):
            undo(grid, world, [int(x == 1) for x in range(grid.n)], 4)
        self.assertEqual(before, measure(grid, world))
        bad = replace(world, cells=(world.cells[1], *world.cells[1:]))
        with self.assertRaises(Conflict):
            bad.validate(grid, 4)

    def test_permutation_predictions_at_another_scale(self):
        for d in (1, 2, 4, 8, 16):
            grid = Grid(7, 3, d)
            closed, free = schedules(grid, 67)
            result = projected(grid, closed, free)
            self.assertEqual(predict(grid, 67), result["map"])
            self.assertEqual(lengths(7, 3, 67), (9, 13))
            self.assertEqual(order(7, 3, 67), lcm(9, 13))
            self.assertEqual(period(result["map"]), 117)
            self.assertEqual(result["cycles"], [9]*(2*d)+[13]*(2*d))
            self.assertNotEqual(order(7, 3, 67, True), 117)
            data = grid.profile("mixed", 67)
            self.assertEqual(permute(data, result["map"]).bit_count(), data.bit_count())

    def test_bounded_observation_and_invalid_command(self):
        result = StringIO()
        with redirect_stdout(result):
            main(["2", "2", "--hidden"])
        self.assertEqual(parse(result.getvalue())["gray_particles"], 1)
        for args in (["2", "2", "--d", "5"], ["2", "2", "--hidden", "--free"],
                     ["2", "2", "--cycles", "0"], ["2", "2", "--lane", "22"]):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                main(args)


class MaterialsArchiveTests(unittest.TestCase):
    def test_independent_rational_positions(self):
        raw = archive("M33-material.json.gz")
        report = parse(path_for("M33").read_bytes())["result"]
        seen = audit(spec("M33"), report, raw)
        self.assertEqual(seen, dict(entries=204, projected_lanes=12824, hidden=204,
                                    basis_inputs=2360, long_runs=36))
        self.assertEqual(report["counts"]["same_erased"], 2)
        self.assertEqual(report["counts"]["same_tagged"], 0)

    def test_separate_period_supplement(self):
        fresh = experiment()
        check(fresh, parse((ROOT/"benchmarks/M33-periods.json").read_bytes()))
        self.assertEqual(fresh["totals"]["other"]["inputs"], 12032)
        self.assertEqual(fresh["totals"]["large"]["inputs"], 96)
        for row in fresh["totals"].values():
            for key in ("map_disagreements", "wrong_channels", "bad_sweeps",
                        "cycle_disagreements", "order_disagreements"):
                self.assertEqual(row[key], 0)
            self.assertGreater(row["weak_order_disagreements"], 0)

"""Autonomous feedback, equivalent readouts and adversarial cuts."""
from itertools import product
import gzip
import unittest

from stlocal.edition import spec
from stlocal.evidence import canonical, parse
from stlocal.m34 import settings
from stlocal.mirror_grid import Grid
from stlocal.mirror_material import start
from stlocal.observer_probe import inverse_columns, probe as observe
from stlocal.packet import Device, Wave, prepare, step, transform, wiring
from stlocal.protocol import ROOT
from stlocal.pulse import forecast, instruction, payload, replay, trace
from stlocal.pulse_probe import probe
from stlocal.readout_machine import close, make, read
from stlocal.spectral import permanent, prediction
from tools.check_observers import audit, product as verify_pairs


class PacketTests(unittest.TestCase):
    def test_local_unitaries_on_every_basis_vector(self):
        ops = {dev.gates(label, drive) for dev in settings(spec("M34")["device"])
               for label, drive in ((0, 0), (0, 1), (1, 0), (2, 0), (3, 0))}
        for v in range(128):
            basis = Wave(0, ((v, 1, 0),))
            for word in ops:
                result, _ = transform(basis, word)
                self.assertEqual(transform(result, word, True)[0], basis)

    def test_adversarial_gates(self):
        for bad in (lambda: wiring("noise", False), lambda: Device(q=True),
                    lambda: Device(cut="bars"), lambda: Device(marker="reset"),
                    lambda: prepare("k-1"), lambda: Device().gates(1, 1),
                    lambda: Wave(1, ((0, 1, 0),)).validate(),
                    lambda: Wave(0, ((32, 1, 0),)).read(0),
                    lambda: step(Wave(0, ((32, 1, 0),)), Device(), (0, 0))):
            with self.assertRaises(ValueError):
                bad()

    def test_pulse_and_spectral_words(self):
        for drives in product(range(2), repeat=3):
            local = tuple((j, u if j == 0 else 0) for u in drives for j in range(4))
            for dev in settings(spec("M34")["device"]):
                result = replay(local, local[::-1], dev)
                self.assertEqual((result["weights"], result["terminal"]),
                                 prediction(drives, dev.clock, dev.q, dev.marker, dev.cut))
                self.assertEqual(result["readout_cnot"], 12)
                self.assertEqual(result["packet_wire_hops"], 84)

    def test_matter_and_clock_cuts(self):
        for cut in ("none", "matter", "clock", "feedback"):
            rows = [probe(2, 2, load=load, q=1, cut=cut) for load in ("low", "high")]
            paths = [[x["P1"] for x in row["visits"]] for row in rows]
            self.assertEqual(paths[0] == paths[1], cut in ("matter", "clock"))
            second = probe(2, 2, q=3, cut=cut)
            # With equal ticks, q=1 and q=3 both give a fair first port.
            # With feedback removed, g is determined by the drive alone.
            self.assertEqual(rows[0]["visits"][0]["G1"] == second["visits"][0]["G1"],
                             cut in ("clock", "feedback"))
            if cut in ("clock", "feedback"):
                self.assertEqual(rows[0]["visits"][0]["G1"], "1/2" if cut == "clock" else "1")

    def test_record_hidden_then_visible(self):
        drives = (1, 0, 0, 0)
        bins = prediction(drives, "k1", 0, "off", "none")[0]
        records = permanent(drives, 0)
        self.assertEqual(bins[:2], records[:2])
        self.assertEqual(bins[2], (128, 128, 0, 0))
        self.assertEqual(records[2], (64,)*4)
        self.assertNotEqual(bins[3][1]+bins[3][3], records[3][1]+records[3][3])

    def test_no_free_reset_or_success(self):
        for label, limit in (("capacity", 2), ("ok", 4)):
            row = probe(2, 2, load="fast", limit=limit, clock="z", marker="keep")
            self.assertEqual(row["status"], label)
            self.assertEqual(row["unfinished_mass"], int(limit == 2))
            self.assertTrue(row["restored"])
        for stop in range(1, 11):
            row = probe(2, 2, load="mixed", budget=stop, count=3, marker="keep")
            self.assertEqual(row["status"], "event_limit")
            self.assertIsNone(row["terminal_match"])
            self.assertTrue(row["restored"] and row["checked_prefix"])
        for bad in ({"count": 0}, {"limit": 3}, {"data": -1}, {"budget": 0}, {"word": 4}):
            with self.assertRaises(ValueError):
                probe(2, 2, **bad)

    def test_local_race(self):
        # Small free prefixes: a concurrent remote action cannot change
        # the incident instruction or the sampled W bit.
        grid = Grid(2, 2, 1)
        region = grid.board.regions[0]
        pairs = 0
        for word in range(4):
            frontier = {start(grid, word, payload(grid, word, "mixed"))}
            for _ in range(9):
                new = set()
                for world in frontier:
                    moves, refused = grid.board.choices(world.state)
                    self.assertFalse(refused)
                    for x in moves:
                        a = world.fire(grid, x, 2)
                        new.add(a)
                        for y in moves:
                            if y == x:
                                continue
                            b = world.fire(grid, y, 2)
                            self.assertEqual(instruction(region, world, x), instruction(region, b, x))
                            self.assertEqual(a.fire(grid, y, 2), b.fire(grid, x, 2))
                            pairs += 1
                frontier = new
        self.assertGreater(pairs, 100)

    def test_local_return_requires_no_joint_cut(self):
        grid = Grid(3, 8, 2)
        data = payload(grid, 0, "low")
        rows = [trace(grid, 0, data, hi, 16, 4) for hi in (False, True)]
        self.assertNotEqual(rows[0]["tagged"], rows[1]["tagged"])
        self.assertEqual(rows[0]["local"], rows[1]["local"])
        self.assertEqual(forecast(grid, 0, data, 16)[1], (1,)+(0,)*14+(1,))
        self.assertEqual({len(r["order"]) for r in rows}, {380, 382})


class ObserverTests(unittest.TestCase):
    def test_rebuild_and_independent_closure(self):
        data = make()
        info = parse((ROOT / "benchmarks/M34-observers.json").read_bytes())
        self.assertEqual(canonical(data), gzip.decompress(
            (ROOT / "benchmarks/M34-observers.json.gz").read_bytes()))
        self.assertEqual(audit(data), info["checks"])
        self.assertEqual(data["unresolved"], [])
        for settings_row in data["devices"].values():
            for view in ("joint", "p", "g"):
                table = settings_row[view]
                inv = inverse_columns(table)
                for i, (_, a, b) in enumerate(table):
                    self.assertEqual((inv[0][a], inv[1][b]), (i, i))

    def test_readout_information(self):
        for view in ("joint", "p", "g"):
            row = observe("100", compare="k1/0/keep/none", view=view)
            self.assertEqual(row["equivalent_for_all_drives"], view == "p")
            self.assertTrue(row["restored_given_drive"])
        other = observe("0001", view="p", compare="k1/0/off/matter")
        self.assertEqual(other["shortest"], "0001")
        self.assertEqual(other["at_shortest"], [["0", "1"], ["1", "0"]])

    def test_bad_tables_and_unfinished_closures(self):
        with self.assertRaises(OverflowError):
            close(Device(q=0), 1)
        with self.assertRaises(ValueError):
            read([], "x")
        with self.assertRaises(ValueError):
            inverse_columns([([1], 0, 0), ([1], 0, 0)])
        with self.assertRaises(ValueError):
            verify_pairs("k1/0/off/none", {v: [([1, 0], 0, 0)] for v in ("joint", "p", "g")}, 8)

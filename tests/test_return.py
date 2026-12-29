"""M60 coherent returns and a matched slow path on unknown input words."""
import gzip
import unittest

from stlocal.align import RAW, joint_experiment, sweep, trial
from stlocal.common_pulses import pulse
from stlocal.edition import spec
from stlocal.evidence import parse
from stlocal.m19 import archive
from stlocal.m60 import apparatus, conditions
from stlocal.return_field import mix, prepare
from stlocal.return_hardware import execute, travel, Rail
from stlocal.stream_ring import StreamRing
from tools.check_return import inspect


class ReturnTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = spec("M60")
        cls.base = apparatus(cls.cfg, 0)
        cls.stored = archive("M60-common.json.gz")["0"]

    def test_first_search_and_physical_program(self):
        p = self.base["devices"]["normal"]["program"]
        self.assertEqual(len(p["actions"]), 86)
        self.assertEqual(p["access_cells"], 0)
        self.assertEqual(self.base["searches"], self.stored["searches"])
        for key, value in self.stored["devices"].items():
            self.assertTrue(all(a["columns"] == 256 for a in value["arms"]))
            self.assertEqual(value["program"]["costs"], self.base["devices"][key]["program"]["costs"])
        self.assertEqual([sum(a["signs"]) for a in self.base["devices"]["normal"]["arms"]], [84, 78])
        self.assertEqual(len(self.base["devices"]["normal"]["different_actions"]), 10)
        self.assertEqual(inspect(self.stored, 2, 0)["runs"], 240)

    def test_reverse_is_not_idle(self):
        r = StreamRing(2, 4)
        src = r.entrance(0, "110")
        for x, dst in r.choices(src).items():
            self.assertEqual(pulse(r, src, x), (dst, 1))
            self.assertEqual(pulse(r, dst, x), (src, -1))
        bad = {"actions": [("act", 1, -1), ("act", 1, -1)], "rail_cells": 0}
        self.assertRaises(ArithmeticError, execute, r, src, bad)

    def test_rail_and_ancilla(self):
        r = StreamRing(2, 4)
        aux = Rail((2, 6), 5)
        for x in range(r.n):
            self.assertEqual(travel(r, travel(r, aux, x, 1), x, -1), aux)
        # Deliberately fail the search budget. Only the test uses this issuer.
        a = apparatus(self.cfg, 0, limit=1)
        self.assertEqual(a["searches"]["combined"]["status"], "capped")
        self.assertEqual(a["devices"]["normal"]["program"]["access_cells"], 10)
        self.assertEqual(conditions(a["devices"], 1, "k1"), self.stored["experiments"]["k1/1"])

    def test_clock_phases_and_record(self):
        for hand in self.cfg["hands"]:
            for phase in self.cfg["phases"]:
                v = conditions(self.base["devices"], phase, hand)
                self.assertEqual(v, self.stored["experiments"][f"{hand}/{phase}"])
                self.assertEqual(v["normal"], v["undo"])
                self.assertEqual(v["tag"]["left"], 1)
                for label in ("mixer", "clock", "tag", "mixed"):
                    self.assertEqual(v[label], v["blind_"+label])
        rows = self.stored["experiments"]
        self.assertEqual([rows[f"k1/{p}"]["normal"]["left"] for p in range(4)], [1, 2, 1, 0])
        self.assertEqual(rows["k1/1"]["normal"]["read"], [2, 0, 0, 0])
        self.assertEqual(rows["k1/1"]["blind"]["read"], [1, 0, 0, 1])
        self.assertEqual(rows["z/0"]["normal"]["left"], 1)
        self.assertEqual(rows["z/0"]["blind"]["left"], 2)

    def test_exact_normalization(self):
        q = prepare(3, "k2")
        self.assertEqual(mix(mix(q), back=True), q)
        self.assertRaises(ArithmeticError, mix, {(0, 0, 0, 0): (1, 0)}, True)
        self.assertRaises(ValueError, prepare, 4, "k0")

    def test_universal_schedule_and_lower_bound(self):
        for s, t, w in ((3, 4, 0), (5, 6, 3), (6, 4, 21)):
            r = StreamRing(s, t)
            for high in (False, True):
                order = sweep(r, w, high)
                for j in range(1 << (t-1)):
                    start = r.entrance(w, format(j, f"0{t-1}b"))
                    kind, size, _, active, gap = trial(r, start, order)
                    self.assertEqual((kind, gap), ("return", 0))
                    self.assertEqual(size, r.n*(t+5))
                    if j == 0:
                        self.assertEqual(active, size)
        example = joint_experiment()
        self.assertEqual(example["experiments"], self.stored["experiments"])
        self.assertEqual(example["experiments"], parse(gzip.decompress(RAW.read_bytes()))["joint"]["experiments"])

    def test_failure_precedes_return(self):
        for size, pos, site in ((2, 35, 9), (4, 55, 1)):
            r = StreamRing(size, 4)
            row = trial(r, r.entrance(0, "100"), sweep(r, 0))
            self.assertEqual(row[:3], ["reverse", pos, site])
        self.assertRaises(ValueError, sweep, StreamRing(3, 4), 4)

    def test_independent_rejection(self):
        data = archive("M60-common.json.gz")["0"]
        data["experiments"]["k1/1"]["normal"]["read"][0] = 1
        self.assertRaises(ValueError, inspect, data, 2, 0)

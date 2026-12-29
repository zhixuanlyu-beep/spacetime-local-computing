"""M56. Keep costs, exclusions, interrupted decisions and physical witnesses testable."""
import gzip
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

from stlocal.edition import spec
from stlocal.scope_boundary import locked
from stlocal.scope_grammar import catalogue
from stlocal.scope_panels import panel
from stlocal.scope_policy import ALL, Meter, coverage, search
from stlocal.scope_probe import contract, wiring
from stlocal.scope_service import expected
from stlocal.scope_wiring import REPLAYS, REPORT, evaluate, restore

ROOT = Path(__file__).resolve().parents[1]


class TestScope(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = spec("M56")
        cls.probes, cls.primary, cls.prior = restore()

    def test_domain(self):
        locked(self.cfg)
        cat = catalogue(self.cfg)
        self.assertEqual(len(cat["goals"]), 64)
        for engine, probes in self.probes.items():
            self.assertEqual(len(probes), 256)
            self.assertEqual(sorted(p["truth"] for p in probes if p["truth"] is not None),
                             sorted(cat["goals"]*3))
            self.assertEqual(len(self.primary[engine]["services"]), 192)

    def test_meter(self):
        data = self.primary["IC-S"]
        meter = Meter(self.probes["IC-S"], data["services"], ["tap"])
        self.assertRaises(ValueError, meter.probe, 2)
        self.assertRaises(ValueError, meter.query, "screen", "tap", 1)
        self.assertIsNone(meter.probe(1))
        self.assertRaises(ValueError, meter.query, "validate", "tap", ALL)
        self.assertRaises(ValueError, meter.probe, 2)
        self.assertRaises(ArithmeticError, meter.finish, "deliver")
        meter.finish("invalid")
        self.assertRaises(ValueError, meter.finish, "invalid")
        self.assertEqual(meter.probe(2), 257)
        self.assertRaises(ValueError, meter.query, "screen", "right", 1)
        self.assertRaises(ValueError, meter.query, "open", "tap", 1)
        for mask in (0, -1, ALL+1, True):
            self.assertRaises(ValueError, meter.query, "screen", "tap", mask)
        self.assertEqual(meter.query("screen", "tap", 3), 0)
        self.assertRaises(ArithmeticError, meter.finish, "deliver")
        self.assertRaises(ValueError, meter.query, "validate", "tap", 6)
        self.assertNotEqual(meter.query("validate", "tap", ALL-3), 0)
        self.assertRaises(ArithmeticError, meter.finish, "deliver")
        self.assertRaises(ValueError, Meter, [], {}, [])
        self.assertRaises(ValueError, Meter, [], {}, ["open"])

    def test_interrupt(self):
        data = self.primary["IC-S"]
        m = Meter(self.probes["IC-S"], data["services"], ["tap"])
        found, memory = search(m, 17, ["tap"], "learn")
        self.assertEqual(found[257], 17)
        self.assertEqual(m.log[1]["learn"], ["tap", 2])
        self.assertTrue(memory["tap"] & 4)
        goals = catalogue(self.cfg)["goals"]
        almost = coverage(m.log, goals, m.total-1)
        self.assertNotIn(257, almost["delivered"])
        self.assertEqual(almost["halt"][:3], [17, "validate", "tap"])
        self.assertEqual(almost["spent"], m.total-1)
        self.assertIn(257, coverage(m.log, goals, m.total)["delivered"])

    def test_user_probe(self):
        status = contract("IC-S", "learn", "all", 257, 4)
        self.assertEqual(status["delivered"]["id"], 17)
        self.assertEqual(status["paid_candidates"][0]["learn"], ["tap", 2])
        self.assertRaises(ValueError, wiring, "IC-S", 0, "tap", 1, 0, 0)
        self.assertRaises(ValueError, contract, "IC-S", "full", "all", 0, 5)
        example = wiring("IC-S", 100, "right", 1, 1, 1)
        self.assertTrue(example["noncanonical"])
        self.assertTrue(example["original"]["passes_every_row"])
        self.assertEqual(example["dual"]["failed_rows"], "0x00000808")
        for order in example["dual"]["observation"]:
            self.assertEqual((order["result"], order["return"]), ("000100", "000110"))
        self.assertEqual(expected(34, "right", (0, 0, 0, 1, 1, 1)), (0, 0, 0, 1, 0, 1))

    def test_port_swap(self):
        data = json.loads(gzip.decompress(REPLAYS.read_bytes()))
        recomputed = evaluate(self.cfg, self.probes, self.primary, self.prior, data)
        self.assertEqual(recomputed, json.loads(REPORT.read_bytes()))
        for engine, cases in recomputed["engines"].items():
            for c in ("left", "right"):
                item = cases[c]
                self.assertEqual(item["counts"]["predicted_wrong"], 0)
                self.assertEqual(item["counts"].get("kernel_mismatch", 0), 0)
                self.assertEqual(len(item["lost"]), 0 if engine == "reversible" else 24)
                target = {"IC-S": (10, 18), "IC-P": (8, 16), "reversible": (0, 0)}
                self.assertEqual((item["old"]["size"], item["new"]["size"]), target[engine])

    def test_cover(self):
        self.assertEqual(panel([3, 5, 6, 7])["rows"], [0, 1])
        self.assertEqual(panel([0, 0])["mask"], 0)
        self.assertEqual(panel([1 << 31, 1, 0])["rows"], [0, 31])

    def test_independent_bills(self):
        subprocess.run([sys.executable, "tools/check_scope_bills.py"], check=True, cwd=ROOT)

    @unittest.skipUnless(shutil.which("node"), "optional Node physical replay")
    def test_independent_reducers(self):
        subprocess.run(["node", "tools/check_scope.cjs"], check=True, cwd=ROOT)


if __name__ == "__main__":
    unittest.main()

"""M62 regression checks with both IC interpreters and independent ledgers."""
import gzip
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

from stlocal.demand import classes, masks, screen
from stlocal.demand_probe import replay
from stlocal.demand_service import frozen
from stlocal.edition import spec
from stlocal.evidence import check, parse
from stlocal.frame_rules import reindex
from stlocal.interaction import reduce_graph
from stlocal.port_algebra import potential, proof, select
from stlocal.port_replay import locked
from stlocal.port_supplement import RAW, REPORT

ROOT = Path(__file__).resolve().parents[1]


def inspect(kinds, wires, outputs, live, peak, work):
    ids = list(range(outputs))
    for i in ids:
        for p in wires[3*i:3*i+3]:
            if p >= 0 and p//3 not in ids:
                ids.append(p//3)
    return reindex(kinds, wires, ids), live+outputs-len(ids), work


class DemandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = spec("M62")
        cls.domain, cls.rows = frozen(cls.cfg, False)

    def test_fresh_catalogue_and_hidden_controls(self):
        self.assertEqual(len(self.domain["goals"]), 20)
        for engine, rows in self.rows.items():
            good = [p["truth"] for p in rows if p["truth"] is not None]
            self.assertEqual(sorted(good), sorted(self.domain["goals"]*3))
            for f in good:
                for t in self.domain["tables"].values():
                    n = screen("compressed", engine, f, t)
                    self.assertLessEqual(n.bit_count(), 2)
                    self.assertEqual(n.bit_count(), len(classes(engine, f, t["demand"])))
        self.assertRaises(ValueError, classes, "fake", 1, 3)
        self.assertRaises(ValueError, masks, [0, 4, 7])
        self.assertRaises(ValueError, screen, "free", "IC-S", 0, {})

    def test_equivalent_consumers(self):
        tables = self.domain["tables"]
        for a, b in self.cfg["pairs"]:
            self.assertEqual(tables[a]["values"], tables[b]["values"])
            self.assertEqual(tables[a]["influence"], tables[b]["influence"])
        self.assertEqual(tables["repeat"]["influence"], 0)
        self.assertEqual(tables["repeat"]["demand"], 2**32-1)
        self.assertEqual(tables["idle"]["demand"], 0)
        term = self.cfg["contexts"]["self"]
        self.assertEqual(potential("P", term)["potential"], [0xaaaaaaaa, 0x55555555])

    def test_closed_residue_can_outlive_erasure(self):
        case = replay("IC-P", 14, "nested", 2, 0, 0)
        self.assertEqual(case["forecast_masks"]["demand"], "0x00000000")
        self.assertEqual(case["physical_mask"], "0x0000f0f0")
        self.assertEqual(case["fifo"], ["garbage or wrong cell accounting", None, 183, 0])
        self.assertEqual(case["supplement"]["measured_closed_cells"], 8)
        self.assertTrue(case["supplement"]["matches"])
        self.assertTrue(replay("IC-P", 14, "both", 2, 0, 0)["service_pass"])
        self.assertTrue(replay("reversible", 14, "nested", 2, 0, 0)["service_pass"])
        self.assertRaises(ValueError, replay, "IC-P", 81, "nested", 2, 0, 0)

    def test_repeated_uses_can_repair_a_row(self):
        self.assertEqual(select("P", "A0", "0", "A1"), ("0", 0))
        self.assertEqual(select("P", "A1", "0", "A1"), ("0", 8))
        a = replay("IC-P", 5, "self", 2, 0, 0)
        b = replay("IC-P", 5, "self", 2, 1, 0)
        self.assertFalse(a["failed_row"])
        self.assertFalse(a["service_pass"])
        self.assertEqual(b["lifo"][:2], [10, 11])
        self.assertTrue(b["supplement"]["matches"])

    def test_independent_queue_reducer_on_local_certificates(self):
        saved = parse(gzip.decompress(RAW.read_bytes()))
        for rep in ("S", "P"):
            table = proof(rep)
            check(table, saved["engines"]["IC-"+rep]["proof"])
            for certificate in table["cases"].values():
                kinds, wires = certificate["start"]
                expected = (certificate["result"], len(certificate["residue"][0]), len(certificate["moves"]))
                for order in ("fifo", "lifo"):
                    got = reduce_graph(list(kinds), list(wires), kinds.count(-1), policy=order,
                                       boundary=inspect)
                    self.assertEqual(got, expected)

    def test_challenge_archive(self):
        import hashlib
        report = parse(REPORT.read_bytes())
        data = gzip.decompress(RAW.read_bytes())
        self.assertEqual(hashlib.sha256(data).hexdigest(), report["raw_sha256"])
        rows = parse(data)["challenge"]["calls"]
        cases = locked()
        self.assertEqual(sum(p["held_out"] for p in cases), 732)
        for t, outcome in zip(cases, rows, strict=True):
            for name in ("S/clean", "P/clean", "S/raw", "P/raw"):
                self.assertEqual(outcome[name], [case for case in t[name] for _ in range(2)])

    def test_replay_bills(self):
        subprocess.run([sys.executable, "tools/check_demand.py"], cwd=ROOT, check=True)

    @unittest.skipUnless(shutil.which("node"), "optional Node.js replay")
    def test_all_circuits_with_independent_reducer(self):
        subprocess.run(["node", "tools/check_demand.cjs"], cwd=ROOT, check=True)


if __name__ == "__main__":
    unittest.main()

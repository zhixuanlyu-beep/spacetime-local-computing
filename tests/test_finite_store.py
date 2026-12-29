"""M57 bounded state, control comparisons, physical replay and exact prices."""
from fractions import Fraction
import gzip
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

from stlocal.edition import spec
from stlocal.finite_inputs import LOCK, seal
from stlocal.finite_price import REPORT, WITNESSES, compute, interval, lottery
from stlocal.finite_probe import inspect
from stlocal.finite_store import Layout, Store, fields, pack, resident, unpack
from stlocal.finite_trial import policies, request, service
from stlocal.m57 import material

ROOT = Path(__file__).resolve().parents[1]


class TestPackedState(unittest.TestCase):
    def test_layout_round_trip(self):
        mask = (1 << 62) | 41
        entries = tuple((4*i, 4*i+3, 255, 0, 9, 68) for i in range(10))
        key = (1 << 64)-1
        words = pack(key, mask, entries)
        self.assertEqual(len(words), 4)
        self.assertTrue(all(w.bit_length() <= 128 for w in words))
        self.assertEqual(unpack(words), (key, mask, entries))
        self.assertIsNone(pack(key, mask, (*entries, entries[0])))
        self.assertRaises(ValueError, unpack, (*words[:3], words[3] | (1 << 127)))
        self.assertRaises(ValueError, pack, key+1, 7, ())
        self.assertRaises(ValueError, pack, key, mask, [(2, 5, 0, 0, 0, 1)])
        self.assertRaises(ValueError, Layout, 3)
        self.assertEqual(fields(resident(key, 124, 65535, 65535)), (key, 124, 65535, 65535))
        self.assertRaises(ValueError, resident, key, 124, 65536, 1)

    def test_layout_replacement(self):
        bank = Layout(2)
        self.assertEqual(bank.lookup(8, 1), (None, False))
        bank.insert(1, pack(8, 2, []), False)
        self.assertEqual(bank.lookup(10, 3), (None, True))
        bank.insert(3, pack(10, 2, []), True)
        self.assertEqual(bank.lookup(10, 3), ((10, 2, ()), True))
        self.assertEqual(bank.lookup(8, 1), (None, True))
        self.assertEqual((bank.replaced, bank.reads, bank.writes), (1, 7, 8))

    def test_same_request_expiry_and_collision(self):
        state = Store(31, "gap", [4, 4, 0], False)
        self.assertEqual(state.words, 9)
        state.begin()
        self.assertFalse(state.visit(1, 12, 133))
        self.assertFalse(state.visit(1, 12, 133))
        self.assertEqual(state.admit, 0)
        state.begin()
        self.assertFalse(state.visit(1, 12, 133))
        self.assertEqual(fields(state.tags[0]), (1, 12, 3, 5))
        state.visit(5, 10, 111)
        self.assertEqual(state.collisions, 1)
        self.assertTrue(state.visit(1, 12, 133))  # Exactly at the deadline.
        self.assertEqual(fields(state.tags[0]), (1, 12, 5, 5))
        state.visit(5, 10, 111)
        self.assertEqual((state.expired, state.rent), (1, 2))
        self.assertEqual(state.close(), 0)
        self.assertFalse(any(state.snapshot()))

    def test_lru_multiple_victims_and_ban(self):
        store = Store(12, "lru", [4, 4, 0], False)
        for tag in (1, 2, 3, 1):
            store.begin()
            store.visit(tag, 4, 50)
        reads = store.tag_reads
        event = {}
        store.visit(4, 8, 91, trace=event)
        self.assertEqual(event["victims"], [2, 3])
        self.assertEqual(store.tag_reads-reads, 3+2)
        self.assertFalse(store.visit(1, 4, 50, False))
        self.assertTrue(store.visit(1, 4, 50))
        self.assertEqual(store.close(), 2)
        store.control = 65535
        self.assertRaises(OverflowError, store.visit, 1, 4, 50)

    def test_one_and_cold(self):
        for rule, size in (("one", 2), ("cold", 0)):
            s = Store(31, rule, [32, 32, 16], False)
            self.assertEqual(s.words, size)
            s.begin()
            for i in range(3):
                s.visit(i, 4, 47)
            self.assertEqual(s.admit, 3 if rule == "one" else 0)
            self.assertEqual(s.close(), int(rule == "one"))
            self.assertEqual(len(s.snapshot()), size)
            self.assertFalse(any(s.snapshot()))


class TestFinitePrograms(unittest.TestCase):
    def test_freeze_and_state(self):
        self.assertEqual(seal(), json.loads(LOCK.read_bytes()))
        data = material()
        cfg = spec("M57")
        self.assertEqual(len(list(policies(cfg))), 29)
        earlier = set(data["previous"])
        seen = [t["canonical"] for c in data["cases"].values() for t in c["tables"]]
        self.assertEqual(len(seen), len(set(seen)))
        self.assertEqual(len(seen), 96)
        self.assertFalse(earlier.intersection(seen))
        corpus = data["cases"]["repeat/formula"]
        policy = ("groups/learned", "gap", "")
        jobs = [request(t, policy[0], data["programs"]) for t in corpus["tables"]]
        prefixes = []
        for seq in corpus["orders"].values():
            before, after = service((jobs[i] for i in seq), policy, 31, cfg["banks"]["medium"])
            self.assertEqual(before["words"], 45)
            self.assertEqual(after["traffic"]["final"], 45)
            self.assertLessEqual(after["live_gates"], 31)
            prefixes.append(before)
        self.assertEqual(prefixes[:2], prefixes[1:])

    def test_price_exposure(self):
        q = Fraction(25927, 33936)
        args = ("repeat/uniform", 62, "large", "runs", "groups/no_book:lru")
        result = inspect(*args, q, True, 64, 2)
        self.assertEqual(result["excess"], "0")
        self.assertEqual(result["winners"], ["groups/no_book:lru", "shortest:one"])
        self.assertEqual({r["job"] for r in result["visits"]}, {64, 65})
        self.assertRaises(ValueError, inspect, *args, q, True, 319, 2)
        self.assertRaises(ValueError, inspect, *args, -1, True, 0, 0)

    def test_degenerate_prices(self):
        lines = {"x": (0, 2), "y": (1, 1), "z": (2, 0), "copy": (1, 1), "bad": (3, 1)}
        y = interval("y", lines)
        self.assertTrue(y["possible"])
        self.assertEqual((y["lower"], y["upper"], y["same"]), ("1", "1", ["copy"]))
        self.assertFalse(interval("bad", lines)["possible"])
        self.assertIsNone(interval("z", lines)["upper"])
        self.assertEqual(lottery([[1, 0], [0, 1]])["value"], "1/2")

    def test_recompute_and_certificates(self):
        report, payload = compute()
        self.assertEqual(json.loads(json.dumps(report)), json.loads(REPORT.read_bytes()))
        self.assertEqual(payload, gzip.decompress(WITNESSES.read_bytes()))
        self.assertEqual((len(report["zero"]), report["lottery_improves"]), (9, 45))
        subprocess.run([sys.executable, "tools/check_finite_price.py"], cwd=ROOT, check=True)

    @unittest.skipUnless(shutil.which("node"), "optional independent Node replay")
    def test_independent_replay(self):
        subprocess.run(["node", "tools/check_finite.cjs"], cwd=ROOT, check=True)


if __name__ == "__main__":
    unittest.main()

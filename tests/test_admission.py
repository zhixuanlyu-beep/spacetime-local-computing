"""M63 single-bank access, switching and offline certificates."""
import gzip
from hashlib import sha256
from itertools import product
from pathlib import Path
import shutil
import subprocess
import unittest

from stlocal.admission_probe import probe
from stlocal.burst_store import Bank, serve, update
from stlocal.burst_trial import ARCHIVE, REPORT, material as follow_up
from stlocal.edition import spec
from stlocal.evidence import parse
from stlocal.finite_trial import Call
from stlocal.m63 import jobs, material
from stlocal.promise_bound import bound, quote
from stlocal.switch_oracle import intervals, optimum, schedule, validate
from stlocal.switch_store import Selector, available, execute, initial

ROOT = Path(__file__).resolve().parents[1]
BANK = (4, 4, 10)
SINGLE = (1, 0, 3)


def call(tag, size=7):
    return Call(tag, size, 70+size, 23, 7, "whole", 0)


class TestAdmission(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.first = material()
        cls.second = follow_up()
        cls.cfg = spec("M63")

    def test_distinct_samples_and_shared_prefix(self):
        old = set(self.first["excluded"])
        for cohort, n in ((self.first, 7), (self.second, 8)):
            self.assertEqual(old, set(cohort["excluded"]))
            for section in cohort["cases"].values():
                for t in section["tables"]:
                    self.assertNotIn(t["canonical"], old)
                    old.add(t["canonical"])
                orders = section["orders"]
                self.assertEqual(len(orders), n)
                for stream in orders.values():
                    self.assertEqual(stream[:64], orders["pairs"][:64])
                    self.assertEqual(len(stream), 320)
        self.assertEqual(len(old), 421)

    def test_word_and_absent_memory(self):
        self.assertEqual(available((1, 0, 2)), ("cold", "one", "lru"))
        self.assertEqual(available((1, 0, 2), True), ("cold",))
        self.assertRaises(ValueError, available, (3, 3, 8))
        self.assertRaises(ValueError, Selector.read, 1 << 94)
        self.assertRaises(ValueError, Selector(0, 0, 1, 0, 1, 1, 1, 0).pack)
        word = initial(available(BANK, True))
        self.assertEqual(Selector.read(word).pack(), word)
        for n in (0, 2):
            bank = (1, 0, n)
            online = execute([call(0)]*40, 8, bank, "switch")
            self.assertEqual(online["counts"]["hits"], 0)
            self.assertLessEqual(online["peak"]["words"], n)
            if not n:
                self.assertEqual(online["charge"], execute([call(0)]*40, 8, bank, "cold")["charge"])

    def test_one_store_and_paid_delayed_activation(self):
        before = execute(iter([call(0)]*16), 31, SINGLE, "switch")
        self.assertEqual(before["counts"]["switches"], 0)
        self.assertEqual(Selector.read(int(before["windows"][0]["state"][0], 16)).next_mode, 1)
        after = execute(iter([call(0)]*18), 31, SINGLE, "switch")
        self.assertEqual(before["windows"], after["windows"])
        self.assertEqual(after["counts"]["hits"], 1)
        self.assertEqual(after["bill"]["reconfigure"], 3)
        self.assertEqual(after["bill"]["selector_io"], 38)
        self.assertEqual(after["bill"]["initial"], after["bill"]["final"])
        self.assertEqual(execute(iter([call(0)]*18), 31, SINGLE, "wait")["counts"]["switches"], 0)

    def test_no_suffix_lookahead(self):
        section = self.first["cases"]["first/formula"]
        tasks = jobs(section, self.first["programs"])
        for p in ("switch", "wait", "many"):
            cuts = []
            for order in section["orders"].values():
                record = execute((tasks[i].calls[0] for i in order), 62, BANK, p)
                cuts.append(record["windows"][:4])
            self.assertTrue(all(item == cuts[0] for item in cuts))

    def test_order_and_repricing_example(self):
        row = probe("first/uniform", "rapid", 124, "single", "switch", 79, 2)
        self.assertEqual([v["mode"] for v in row["events"]], ["cold", "one"])
        self.assertEqual(row["counts"]["hits"], 0)
        self.assertEqual(row["total"]-min(row["fixed"].values()), 46542)
        self.assertRaises(ValueError, probe, "first/uniform", "rapid", 124, "single", "gap")
        self.assertRaises(ValueError, probe, "first/uniform", "pairs", 31, "large", "burst")

    def test_full_interval_solver_against_all_actions(self):
        stream = [call(2), call(2), call(7), call(3)]*12
        matrix = intervals(stream, 9, BANK)
        ref = optimum(matrix, 2)
        candidates = []
        for n in range(3):
            for cuts in product((False, True), repeat=2):
                if sum(cuts) != n:
                    continue
                ends = [i+1 for i, yes in enumerate(cuts) if yes]+[3]
                for modes in product(matrix, repeat=len(ends)):
                    plan = list(zip(ends, modes, strict=True))
                    candidates.append((schedule(matrix, plan), plan))
        self.assertEqual(min(candidates), (ref["best"], ref["plan"]))
        for rule in (*matrix, "switch", "wait", "many"):
            validate(matrix, execute(stream, 9, BANK, rule))
        self.assertRaises(ValueError, intervals, stream[:-1], 9, BANK)

    def test_word_expiration_and_protection(self):
        state, same, left = update(0, 0, True)
        self.assertEqual((same, left), (False, 0))
        self.assertEqual(update(state, 0, True)[1:], (True, 4))
        self.assertRaises(ValueError, update, 1, 0, True)
        self.assertRaises(ValueError, Bank, 7, (1, 0, 2), "burst")
        data = serve([call(1)]+[call(2, 12)]*31+[call(1)], 7, SINGLE, "protect")
        self.assertEqual(data["counts"]["hits"], 1)
        late = serve([call(1)]+[call(2, 12)]*32+[call(1)], 7, SINGLE, "protect")
        self.assertEqual((late["counts"]["hits"], late["counts"]["expired"]), (0, 1))
        row = probe("repeat/uniform", "rotation", 124, "single", "burst", 64, 4, True)
        self.assertEqual(row["counts"]["hits"], 63)
        self.assertEqual(min(row["fixed"].values())-row["total"], 40805)

    def test_optimal_promises_against_path_enumeration(self):
        tasks = [call(1, 5), call(0, 6), call(2, 8)]
        seq = [0, 1, 2, 0, 1, 2, 1]
        for cap, slots in ((4, 1), (6, 1), (13, 1), (13, 2), (19, 3)):
            prices = []
            for bits in product((0, 1), repeat=len(seq)):
                path = [0]
                for k, take in zip(seq, bits, strict=True):
                    path.append((path[-1] & ~(1 << k)) | (take << k))
                try:
                    prices.append(quote(tasks, seq, cap, slots, path))
                except ValueError:
                    pass
            result = bound(tasks, seq, cap, slots)
            self.assertEqual(result["best"], min(prices))
        self.assertRaises(ValueError, quote, tasks, [0, 1], 19, 3, [0, 2, 0])
        self.assertRaises(ValueError, bound, tasks*2, [1, 2], 10, 1)

    def test_digest_and_negative_results(self):
        doc = parse(REPORT.read_bytes())
        self.assertEqual(sha256(gzip.decompress(ARCHIVE.read_bytes())).hexdigest(), doc["raw_sha256"])
        self.assertGreater(doc["folds"]["first"]["versus"]["fixed"]["net"], 0)
        self.assertLess(doc["folds"]["repeat"]["versus"]["fixed"]["net"], 0)
        self.assertEqual(doc["regret"]["burst"]["win"], 52)

    @unittest.skipUnless(shutil.which("node"), "optional independent Node.js replay")
    def test_independent_bills_and_conditional_optima(self):
        subprocess.run(["node", "tools/check_switch.cjs"], cwd=ROOT, check=True)


if __name__ == "__main__":
    unittest.main()

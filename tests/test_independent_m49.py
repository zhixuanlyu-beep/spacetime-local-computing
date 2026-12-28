"""Node is optional for the original Python suite, required for this audit."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "independent" / "m49"


def data(name):
    return json.loads((LAB / (name + ".json")).read_text(encoding="utf-8"))


class TestIndependentDelivery(unittest.TestCase):
    def test_firsts_and_budgets(self):
        saved = data("first")
        measured = data("service")
        report = data("delivery-results")
        for key, panel in data("prefixes").items():
            found = {i: (truth, price) for i, truth, price, _ in panel["checks"]}
            firsts = {i: (f, a, b) for i, f, a, b in measured[key]}
            used = set()
            for name in ("original", "ports"):
                ids = panel["orders"][name]
                self.assertEqual(len(ids), len(set(ids)))
                self.assertEqual(len(ids), max(data("delivery")["stops"]))
                seen = set()
                rank = []
                costs = [0]
                served = set()
                delivered = [set()]
                for n, i in enumerate(ids, 1):
                    truth, work = found[i]
                    if truth is not None and truth not in seen:
                        rank.append([n, i, truth])
                        seen.add(truth)
                        used.add(i)
                        v, a, b = firsts[i]
                        self.assertEqual(v, truth)
                        self.assertEqual((a[0], b[0]), (256, 64))
                        work += a[1] + a[2]
                        if a[-1] is None and b[-1] is None:
                            served.add(truth)
                    costs.append(costs[-1]+work)
                    delivered.append(served.copy())
                self.assertEqual(rank, saved[key][name])
                if name == "original":
                    original, earlier = costs, delivered
                else:
                    for stop, point in report["panels"][key].items():
                        n = int(stop)
                        m = max(j for j in range(n+1) if costs[j] <= original[n])
                        bill = point["delivery"]
                        self.assertEqual((bill["prefix"], bill["served"], bill["spent"]),
                                         (m, len(delivered[m]), costs[m]))
                        self.assertEqual(bill["gained"], len(delivered[m]-earlier[n]))
                        self.assertEqual(bill["lost"], len(earlier[n]-delivered[m]))
            self.assertEqual(used, set(firsts))
        self.assertEqual(report["total"]["failed"], 0)

    def test_interfaces(self):
        seals = data("predictions")
        compiled = data("cases")
        for k, r in data("results").items():
            masks = dict(seals[k]["noncanonical"])
            self.assertEqual(sorted(masks), r["singleFails"])
            self.assertEqual(r["singleFails"], r["streamFails"])
            rows = compiled[k]["profiles"]
            for i, _, single, stream, _ in compiled[k]["cases"]:
                self.assertEqual(masks.get(i, 0), rows[single]["mask"])
                self.assertEqual(i in masks, bool(rows[stream]["first"]))
        transfer = data("transfer-results")
        self.assertEqual(sum(p["programs"] for p in transfer["panels"].values()), 7985520)
        self.assertEqual(sum(p["missed"] for p in transfer["panels"].values()), 64)
        self.assertEqual(transfer["union"]["first"], [0, 1, 30, 31])
        self.assertEqual([r["failed"] for r in transfer["adversarial"]], [1 << i for i in range(32)])
        self.assertEqual(len(data("misses")), 64)

    @unittest.skipUnless(shutil.which("node"), "Node.js 18+ required for IC and gate replay")
    def test_node_replay(self):
        for script in ("run", "transfer", "all-misses", "delivery", "costs"):
            with self.subTest(script=script):
                subprocess.run(["node", str(LAB / (script + ".cjs"))],
                               cwd=ROOT, stdout=subprocess.DEVNULL, check=True, timeout=1200)

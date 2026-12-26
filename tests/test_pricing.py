from hashlib import sha256
import unittest

from stlocal.advantage import charge, read, stress
from stlocal.evidence import parse, path_for
from stlocal.m19 import archive
from stlocal.m20 import SEALED, decomposition, summarize, verdict
from stlocal.protocol import ROOT


class PricingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = parse(path_for("M20").read_bytes())["result"]
        cls.archive = archive("M20-allocations.json.gz")

    def test_decisions_from_the_sealed_prefix(self):
        raw = (ROOT/"experiments/m20_history.json").read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), SEALED)
        frozen = parse(raw)["prefixes"]
        self.assertEqual(frozen["hot"], frozen["swap"])
        self.assertEqual(frozen["different"], frozen["cycle"])
        for name, dataset in self.archive["forecast"].items():
            plans = frozen[name]["policies"]
            for method, evidence in dataset["modules"].items():
                for label, decision in evidence["layouts"].items():
                    policy = plans[method]["decisions"][label]
                    self.assertEqual(policy, {k: decision["history"][k] for k in policy})
                    self.assertEqual(decision["history"]["selector"], sum(policy["operations"].values()))
            if name in ("different", "common_parts"):
                self.assertTrue({t[0] for t in dataset["tape"]}.isdisjoint(
                                t[0] for t in frozen[name]["tape"]))

    def test_service_decomposition_and_counts(self):
        total = 0
        for phase in ("known", "forecast"):
            records = self.archive[phase]
            for group in self.result[phase]["groups"]:
                source = records[group["family"]]["modules"]
                for key, value in summarize(source, group["limit"]).items():
                    self.assertEqual(group[key], value)
            for family in records.values():
                for record in family["modules"].values():
                    for label, (observed, trace) in record["local"].items():
                        fields = decomposition(record, label)
                        direct = record["layouts"][label]["oracle"]
                        packed = record["layouts"][label.split("/")[0]+"/packed"]["oracle"]
                        self.assertEqual(sum(fields.values()), observed["work"]-packed["service"])
                        self.assertEqual(fields["terminal_cleanup"], observed["cleanup"]-direct["cleanup"])
                        self.assertEqual(trace["outputs"], record["fixed"]["cold"][1]["outputs"])
                        self.assertGreaterEqual(fields["collisions"], 0)
                        self.assertGreaterEqual(fields["padding"], 0)
                        total += 1
        self.assertEqual(total, 450)

    def test_exposed_keys_and_wrong_predictions_cost_real_work(self):
        failures = 0
        for family in self.archive["forecast"].values():
            for record in family["modules"].values():
                counts = dict(record["counts"])
                for block in record["layouts"].values():
                    history = block["history"]
                    predicted = history["keep"]
                    replay, trace = record["fixed"][history["replay"]]
                    self.assertEqual(history["hits"], sum(counts.get(k, 0) for k in predicted))
                    self.assertEqual(sum(trace["hits"]), history["hits"])
                    self.assertEqual(replay["work"], history["service"])
                    self.assertGreaterEqual(block["regret"], 0)
                    if predicted and not history["hits"]:
                        self.assertGreater(history["service"], record["fixed"]["cold"][0]["work"])
                        failures += 1
        self.assertGreater(failures, 0)

    def test_strict_criteria_exclude_ties(self):
        rows = [[1, 2, 3], [1, 1, 2], [9, 10, 8]]
        self.assertEqual(verdict(rows), {"work": rows, "saving": [1, 0, -1], "win": 1,
                                         "tie": 1, "split": False, "whole": False})

    def test_posthoc_control_includes_all_competing_whole_policies(self):
        raw = read()
        key = "common_parts/31/packed"
        rows = stress(raw)
        self.assertEqual(len(rows), 45)
        self.assertEqual({x for x, v in rows.items() if v["passes"]},
                         {key, "common_parts/31/padded"})
        for price in (0, 1, 4, 5):
            current = stress(raw, price)
            self.assertEqual(current[key]["worst_margin"]["all"], 69387-33280-33438-657*price)
            self.assertEqual(current[key]["passes"], price < 5)
            if price == 5:
                self.assertFalse(any(row["passes"] for row in current.values()))
        with self.assertRaises(ValueError):
            charge(raw["hot"]["modules"]["parts"], 31, "padded", "id", -1, True)

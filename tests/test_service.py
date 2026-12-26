"""M26 held-out replay, model-breaking controls and frontend tests."""
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from random import Random
import unittest

from stlocal.billing import audit
from stlocal.boolean import checked_roles, optimize
from stlocal.components import load_library
from stlocal.edition import spec
from stlocal.evidence import canonical, parse
from stlocal.forecast import prior
from stlocal.logic import Gate
from stlocal.m26 import comparisons
from stlocal.packing import forecast
from stlocal.protocol import ROOT
from stlocal.regions import compile_cover, cover, scan
from stlocal.segmentation import certify, split
from stlocal.templates import normalize
from stlocal.try_service import trial
from tools.check_adapter import report
from tools.check_service import all_sets, load_records, tariff, validate


class ServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.history, cls.raw, cls.results = load_records()
        cls.limits = spec("M26")["limits"]
        cls.roles = checked_roles(load_library())

    def test_all_programs_and_physical_charges_without_engine(self):
        count = 0
        for family, record in self.raw.items():
            trials, executions, jobs, exact = validate(self.history["prefix"][family], record)
            count += trials
            info = self.results["cohorts"][family]["actual"]
            self.assertEqual((executions, jobs), (info["executions"], info["jobs"]))
            if family == "formula":
                self.assertEqual(exact["parts/learned"][31], 54340)
                self.assertEqual(exact["shortest_plus"][31], 42083)
        self.assertEqual(count, 40960)

    def test_new_families_and_selector_isolation(self):
        bank = parse((ROOT/"experiments/m21_library.json").read_bytes())
        seen = prior(6, bank)
        self.assertEqual(len(seen), 53)
        for key, group in self.raw.items():
            before = self.history["prefix"][key]
            for row in before["rows"]+group["unseen"]:
                identity, _ = normalize(6, int(row["table"], 16))
                self.assertEqual(identity[1], int(row["canonical"], 16))
                self.assertNotIn(identity, seen)
                seen.add(identity)
            for name, chosen in before["decisions"].items():
                actual = group["materials"][name]
                self.assertEqual(chosen["tape"], actual["tape"][:8])
                self.assertEqual([r["digest"] for r in chosen["catalog"]],
                                 [r["digest"] for r in actual["recipes"][:len(chosen["catalog"])]])
                if not name.startswith("parts/"):
                    for data in group["sets"]["unseen"][name]["runs"]:
                        self.assertEqual(data["measured"]["hits"], 0)
        self.assertEqual(len(seen), 85)

    def test_ledger_mutations_are_observable(self):
        from stlocal.forecast import Catalog
        from stlocal.segmentation import Block
        from stlocal.billing import run
        c = Catalog("whole")
        p = optimize(3, 0x96)[1].compile(self.roles)
        c.add(3, 0x96, (Block(p, (0, 1, 2)),))
        limits = dict(self.limits, width=3, prefix=4, functions_per_half=1)
        jobs = c.stream(limits, prefix=True)
        config = {"limits": {**limits, "cell_span": {"whole": 512}}, "methods": ["whole"]}
        good = run(jobs, c.recipes, config, (0,))
        for field, key in (("measured", "cleanup"), ("measured", "sites"),
                           ("trace", "outputs"), ("trace", "hits")):
            bad = deepcopy(good)
            if field == "measured":
                bad[field][key] += 1
            else:
                bad[field][key][1] ^= 1
            with self.assertRaises(ValueError):
                audit(jobs, c.recipes, (0,), bad["measured"], bad["trace"])

    def test_uncertified_rebinding_and_lost_complement(self):
        for table in (0x00ffed12ffffffff, 0x0000408000008040):
            graph = optimize(6, table)[1]
            intervals, _ = scan(graph, self.roles)
            gain, selected = cover(len(graph.nodes), intervals, {130})
            self.assertGreater(gain, 0)
            p = compile_cover(graph, selected, self.roles)
            blocks = split(graph, selected, self.roles)
            self.assertEqual(certify(p, blocks, table), 128)
            bad = replace(blocks[0], sources=(99,)*len(blocks[0].sources))
            self.assertRaises(ValueError, certify, p, (bad,)+blocks[1:], table)
            self.assertRaises(ValueError, certify, p, blocks, table ^ 1)
            changed = replace(p, gates=p.gates+(Gate("X", p.outputs),))
            self.assertRaises(ValueError, certify, changed, blocks, table)

    def test_forecast_against_all_subsets_including_oversize(self):
        from stlocal.motifs import Recipe
        from stlocal.boolean import anf
        rng = Random(973)
        recipes, prices = [], []
        for k in range(12):
            p = anf(4, rng.randrange(1, 1 << 16), self.roles)
            recipes.append(Recipe(k, (), p, p.net().paths))
            prices.append(tariff({**recipes[-1].record(), "inputs": 4, "scratch": p.scratch,
                                  "word": [g.as_list() for g in p.gates]}))
        self.assertGreater(max(v[0] for v in prices), 1)
        counts = Counter({k: rng.randrange(1, 35) for k in range(len(prices))})
        for banned in ((), (1, 3), tuple(counts)):
            expected = all_sets(prices, {k: 4*v for k, v in counts.items()}, banned)
            for cap, best in expected.items():
                item = forecast(recipes, counts, cap, 4, banned)
                self.assertEqual((-item["saving"], item["sites"], item["keep"]), best)
        self.assertRaises(ValueError, forecast, recipes, {}, 31, 1)
        self.assertRaises(ValueError, forecast, recipes, counts, 0, 1)
        self.assertRaises(ValueError, forecast, recipes, counts, 31, 1, (999,))

    def test_prespecified_decision_and_conditional_advantage(self):
        training = sum(self.history["training"].values())
        self.assertEqual(training, 359978)
        for name, family in self.raw.items():
            measured = self.results["cohorts"][name]
            for kind, suffix in family["sets"].items():
                expected = measured["outcomes"][kind]
                actual = comparisons(family["prefix"], suffix, self.limits, training, expected["scan"])
                self.assertEqual(canonical(actual), canonical(expected))
                for cap in actual["budgets"].values():
                    self.assertFalse(cap["ready"] or cap["paid"])
                    self.assertEqual(cap["prices"]["1"]["test"]["macro_forward_hits"], 0)
                    if kind == "unseen":
                        unit = cap["prices"]["1"]
                        self.assertGreater(unit["all"]["learned"], unit["all"]["whole"][0])
                        if name == "uniform":
                            self.assertEqual(unit["test"]["whole"][0]-unit["test"]["learned"], 1218)
                            self.assertEqual(unit["test"]["learned"], unit["test"]["other_parts"][0])

    def test_controlled_polarity_and_forced_residency(self):
        data = report()
        expected = parse((ROOT/"benchmarks/M26-adapter.json").read_bytes())
        self.assertEqual(canonical(data), canonical(expected))
        a, b = data["original"], data["controlled"]
        self.assertNotEqual(a["prefix_key"], a["unseen_key"])
        self.assertEqual(b["prefix_key"], b["unseen_key"])
        self.assertEqual(b["rows"]["detected"], 160)
        self.assertEqual((b["forecast_uses"], b["strict_threshold"], b["actual_uses"]), (32, 48, 64))
        self.assertEqual(b["extra_to_force"], -784)
        self.assertEqual(a["extra_to_force"], 2283)
        self.assertEqual(b["suffix"]["force"]["including_prefix"]
                         -a["suffix"]["prediction"]["including_prefix"], 256)

    def test_custom_workloads_and_positive_hit_control(self):
        t = 0x0000408000008040
        same = trial(6, [t], [t])
        self.assertEqual(same["methods"]["parts/learned"]["macro_forward_hits"], 32)
        self.assertEqual(same["methods"]["parts/learned"]["macro_cleanup_hits"], 32)
        self.assertEqual(same["methods"]["shortest_plus"]["total_history"], 2933)
        # Change the suffix, holding the prefix and prices fixed.
        a = trial(3, [0x96], [0xe8], repetitions=1)
        b = trial(3, [0x96], [0x96], repetitions=1)
        for method, stats in a["methods"].items():
            for field in ("prefix", "selection", "retained_sites"):
                self.assertEqual(stats[field], b["methods"][method][field])
        for params in ((3, [], []), (3, [0x96], []), (3, [0], [2]), (3, [255], [2]),
                       (3, [0xaa], [2]), (3, [3], [256]), (2, [8], [6], -1)):
            self.assertRaises(ValueError, trial, *params)

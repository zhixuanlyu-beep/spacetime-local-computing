from dataclasses import replace
from itertools import combinations
from random import Random
import unittest

from stlocal.boolean import checked_roles, diagram
from stlocal.components import load_library
from stlocal.evidence import parse, path_for
from stlocal.lab import synthesize
from stlocal.logic import Gate, bit_rows
from stlocal.m16 import observe
from stlocal.m19 import archive
from stlocal.m21 import payback
from stlocal.mining import fixed_keys, fresh
from stlocal.protocol import ROOT
from stlocal.regions import Region, compile_cover, cover, essential, local_word, replay, scan


def graph(n, truth):
    return diagram([(truth >> i) & 1 for i in range(1 << n)], tuple(range(n)))


class RegionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.roles = checked_roles(load_library())

    def test_internal_reader_and_fake_binding(self):
        parent = graph(4, 0xafb4)
        candidates, reasons = scan(parent, self.roles)
        self.assertGreater(reasons["external_reader"], 0)
        self.assertEqual(len(candidates), 1)
        region = candidates[0]
        self.assertEqual(region.wires, (2, 3, 1))
        for bad in (replace(region, wires=(1, 1, 2)), replace(region, key=0),
                    replace(region, old=11), replace(region, end=2)):
            with self.assertRaisesRegex(ValueError, "uncertified"):
                compile_cover(parent, (bad,), self.roles)
        with self.assertRaisesRegex(ValueError, "overlapping"):
            compile_cover(parent, (region, region), self.roles)
        with self.assertRaisesRegex(ValueError, "socket"):
            local_word([], 4, 0, 1, [0, 1, 1])
        with self.assertRaisesRegex(ValueError, "restore"):
            replay([Gate("X", (0,))], (0, 1, 1), 0, 1)

    def test_repeated_key_in_disjoint_arms_and_complement(self):
        bits = [1 ^ ((a ^ (b & (c ^ 1))) if x else d ^ (e & (f ^ 1)))
                for x, a, b, c, d, e, f in bit_rows(7)]
        truth = sum(v << i for i, v in enumerate(bits))
        g = graph(7, truth)
        self.assertEqual(g.root & 1, 1)
        regions, _ = scan(g, self.roles)
        saved, chosen = cover(len(g.nodes), regions, {154})
        self.assertEqual([(c.start, c.end) for c in chosen], [(0, 1), (2, 3)])
        program = compile_cover(g, chosen, self.roles)
        self.assertEqual(g.rank()[0]-len(program.gates), saved)
        self.assertEqual(observe(truth, program)["trials"], 256)

    def test_full_target_and_reused_clean_temporary(self):
        # This three-input graph includes a cubic term and a dirty target.
        roles = self.roles
        found = 0
        for truth in range(256):
            p = graph(3, truth)
            candidates, _ = scan(p, roles)
            _, path = cover(len(p.nodes), candidates, {c.key for c in candidates})
            if path and path[-1].end == len(p.nodes)-1:
                result = compile_cover(p, path, roles)
                for j, x in enumerate(bit_rows(3)):
                    for target in (0, 1):
                        y = replay(result.gates, x, result.scratch, target)
                        self.assertEqual(y, target ^ ((truth >> j) & 1))
                found += int(result.scratch == 1)
        self.assertGreater(found, 0)

    def test_exact_cover_against_all_subsets(self):
        rng = Random(2111)
        for _ in range(100):
            items = tuple(Region(i, j, k, (0, 1, 2), rng.randrange(3, 8), 2)
                          for k, (i, j) in enumerate(rng.sample(list(combinations(range(7), 2)), 7)))
            keys = set(range(7))
            legal = []
            for count in range(8):
                for subset in combinations(sorted(items), count):
                    if all(a.end < b.start for a, b in zip(subset, subset[1:])):
                        legal.append((-sum(c.saving for c in subset), count, subset))
            negative, _, best = min(legal)
            self.assertEqual(cover(7, items, keys), (-negative, best))

    def test_task_class_filter_removes_aliases_and_constants(self):
        self.assertFalse(essential(3, 0))
        # x & ~y and y & ~x are the same task after permuting sources.
        feed = iter((0, 4, 2, 8))
        rows, stats = fresh(2, 2, set(), lambda: next(feed))
        self.assertEqual([r[1] for r in rows], [4, 8])
        self.assertEqual((stats["duplicate"], stats["redundant"]), (1, 1))


class TransferTests(unittest.TestCase):
    def test_new_input_cli_uses_only_effective_replacements(self):
        result = synthesize(6, 0x0400400008008000, "001111", 1, use_regions=True)
        self.assertEqual(result["chosen"], "mined_best_order")
        self.assertEqual(result["verified"]["mined_best_order"]["gates"], 8)
        plan = result["compile"]["regions"]["best_order"]
        self.assertEqual([i["key"] for i in plan["intervals"]], [40, 40])
        self.assertEqual(result["sample"]["input_frame"], result["sample"]["restored_frame"])
        empty = synthesize(2, 0, use_regions=True)
        self.assertEqual(empty["compile"]["regions"]["best_order"]["gate_saving"], 0)
        self.assertNotIn("mined_best_order", empty["verified"])

    def test_distinct_tasks_and_verified_billing(self):
        bank = parse((ROOT/"experiments/m21_library.json").read_bytes())
        data = archive("M21-circuits.json.gz")
        registry = {(row["width"], row["canonical"]) for row in bank["inputs"]}
        self.assertEqual(len(registry), 96)
        self.assertEqual(len(fixed_keys()), 6)
        for group in data.values():
            for row in group:
                tag = (row["width"], row["canonical"])
                self.assertNotIn(tag, registry)
                registry.add(tag)
                for ops, bill in zip(row["programs"], row["metrics"], strict=True):
                    self.assertEqual(bill["trials"], 2 << row["width"])
                    self.assertEqual(bill["gates"], len(ops))
                    self.assertEqual(bill["sixteen"], bill["one"]+15*bill["per_call"])
                    self.assertEqual(bill["load_retire"], 1+3*len(ops)+2*sum(len(g)-1 for g in ops)
                                     + 3*(row["width"]+bill["scratch"]+1))
        self.assertEqual(len(registry), 160)

    def test_negative_control_and_sensitivity(self):
        summary = parse(path_for("M21").read_bytes())["result"]
        self.assertEqual(summary["books"]["primary"]["random_sets"], 1)
        self.assertEqual(summary["books"]["expanded"]["random_sets"], 16)
        for row in summary["cohorts"].values():
            primary = row["primary"]
            self.assertEqual(set(primary["random_gates"]), {primary["cost"]["learned"]["gates"]})
            self.assertFalse(primary["transfer"])
            for view in ("primary", "expanded", "selected_order"):
                cost = row[view]["payback"]
                n = cost["threshold_for_positive_net"]
                delta = cost["fixed_gain"]-cost["external_proxy"]
                if n:
                    self.assertGreater(delta+cost["gain_per_call"]*n, 0)
                    if n > 1:
                        self.assertLessEqual(delta+cost["gain_per_call"]*(n-1), 0)
                else:
                    self.assertLessEqual(cost["gain_per_call"], 0)
        same = {"load_retire": 10, "per_call": 4}
        self.assertIsNone(payback(same, same, 0)["threshold_for_positive_net"])

"""Group cleanup, frozen induction and actual multi-output charges (M36)."""
from collections import Counter
from dataclasses import replace
from itertools import product
import unittest

from stlocal.bundles import choose, combine, installation, intervals, per_call, verify_layout
from stlocal.components import Program
from stlocal.group_forecast import initial, select
from stlocal.group_probe import query, recover
from stlocal.group_service import bind, catalog, execute
from stlocal.logic import Gate
from stlocal.m36 import check_call_cost, policies, program
from stlocal.packing import forecast
from stlocal.segmentation import Block


def fixture():
    # Three dependent ordinary workspace nodes followed by the result node.
    xor = Program(2, 0, 1, (Gate("CX", (0, 2)), Gate("CX", (1, 2))), ())
    both = Program(2, 0, 1, (Gate("CCX", (0, 1, 2)),), ())
    blocks = (Block(xor, (0, 2)), Block(both, (3, 1)), Block(xor, (2, 4)), Block(both, (1, 5)))
    truth = sum((y & (z ^ (y & (x ^ z)))) << j
                for j, (x, y, z) in enumerate(product(range(2), repeat=3)))
    return blocks, truth


LIMITS = {"width": 3, "functions_per_half": 1, "prefix": 4, "test": 8,
          "bundle_gates": 12, "bundle_nodes": 4, "temporary_gate_sites": 16,
          "period": 64, "capacity": [2, 5, 12], "prefix_bits_seed": 36004, "test_bits_seed": 36005}


class GroupTests(unittest.TestCase):
    def test_archive_replay_and_bad_bindings(self):
        blocks, truth = fixture()
        layout = choose(3, blocks, LIMITS)
        programs, tape = bind(3, [(truth, blocks)], [layout])
        row = {"programs": list(map(program, programs)), "tape": [tape[0].record()]}
        self.assertEqual(recover([], row), (programs, tape))
        row["tape"][0]["forward"][0] = (-1, (), (), "node", None)
        with self.assertRaises(ValueError):
            recover([], row)
        with self.assertRaises(ValueError):
            query("bad", 31)
        with self.assertRaises(ValueError):
            query("uniform", 123)

    def test_dependent_outputs_and_inverse(self):
        blocks, truth = fixture()
        x = combine(3, blocks, 0, 3, LIMITS)
        self.assertEqual(x.sources, (0, 2, 1))
        self.assertEqual(x.targets, (3, 4, 5))
        self.assertEqual(x.program.output_count, 3)
        self.assertEqual(len(x.program.gates), 5)
        layout = choose(3, blocks, LIMITS, mode="greedy")
        self.assertEqual(verify_layout(3, blocks, layout.chunks, truth), 16)
        with self.assertRaises(ValueError):
            verify_layout(3, blocks, layout.chunks, truth ^ 1)
        bad = (replace(x, sources=(2, 0, 1)), layout.chunks[-1])
        with self.assertRaises(ValueError):
            verify_layout(3, blocks, bad, truth)

    def test_never_merge_a_root_or_macro(self):
        blocks, _ = fixture()
        tagged = (replace(blocks[0], macro=23), *blocks[1:])
        for units, start, size, limits in ((blocks, 2, 2, LIMITS), (tagged, 0, 2, LIMITS),
                                          (blocks, 0, 3, dict(LIMITS, bundle_gates=4)),
                                          (blocks, 0, 3, dict(LIMITS, bundle_nodes=2))):
            with self.assertRaises(ValueError):
                combine(3, units, start, size, limits)
        self.assertEqual(choose(3, tagged, LIMITS, mode="greedy").stats()["lengths"], [1, 2, 1])

    def test_call_count_is_distinct_from_output_count(self):
        blocks, truth = fixture()
        results = []
        for mode in ("greedy", "plain"):
            choice = choose(3, blocks, LIMITS, mode=mode)
            programs, tape = bind(3, [(truth, blocks)], [choice])
            data = execute("groups/no_book", programs, tape, LIMITS, (), 0)
            check_call_cost([choice], data)
            results.append(data)
        self.assertEqual([r["calls"] for r in results], [24, 56])
        self.assertEqual([r["parent"] for r in results], [48, 48])
        self.assertEqual([r["events"]["gates"] for r in results], [88, 88])
        self.assertEqual(results[0]["outputs"], results[1]["outputs"])
        self.assertEqual(results[0]["events"]["attach"], 8*(6+3+6))

    def test_static_bills_and_preparation(self):
        blocks, truth = fixture()
        method = "groups/learned"
        decision, base = initial(method, [(truth, blocks)], LIMITS)
        port = policies(method, base, decision, [(truth, blocks)], LIMITS, True)
        for cap, policies_by_cap in port["policies"].items():
            for tag, record in policies_by_cap.items():
                service = port["runs"][record["run"]]["service"]
                self.assertLessEqual(service["sites"], int(cap))
                self.assertGreaterEqual(service["base"], port["relaxed"]["suffix"])
                if tag == "ban_bundle":
                    self.assertFalse(service["roles"].get("bundle_forward_hits"))
                if tag == "cold":
                    self.assertEqual(service["preinstall_cycle"], 0)
        with self.assertRaises(ValueError):
            execute(method, base[2], base[3], LIMITS, (0,), 1)

    def test_optimum_with_arbitrary_frozen_programs(self):
        blocks, _ = fixture()
        units = list(intervals(3, blocks, LIMITS))
        for mask in (0, 1, 3, 7, 21, 35, 73, 127):
            active = {c.program for j, (_, c) in enumerate(units) if mask >> j & 1}
            result = choose(3, blocks, LIMITS, active)
            trials = []
            for splits in ((3,), (1, 2), (2, 1), (1, 1, 1)):
                pieces = [combine(3, blocks, sum(splits[:i]), s, LIMITS) for i, s in enumerate(splits)]
                root = combine(3, blocks, 3, 1, LIMITS)
                cost = sum(2*per_call(b.program, active) for b in pieces)+per_call(root.program, active)
                trials.append((cost, len(splits), tuple(-j for j in splits+(1,))))
            self.assertEqual(result.work, min(trials)[0])
            self.assertEqual(tuple(-c.size for c in result.chunks), min(trials)[2])

    def test_selection_matches_exhaustive_reference(self):
        blocks, _ = fixture()
        programs = tuple(dict.fromkeys(c.program for _, c in intervals(3, blocks, LIMITS)))
        counts = Counter({i: i+1 for i in range(len(programs))})
        for excluded in ((), (0,), tuple(range(len(programs)))):
            for cap in range(1, 15):
                self.assertEqual(select(programs, counts, cap, 3, excluded),
                                 forecast(catalog(programs), counts, cap, 3, excluded))
        self.assertGreater(installation(programs[0]), 0)

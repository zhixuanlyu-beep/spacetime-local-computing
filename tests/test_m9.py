from dataclasses import replace
from fractions import Fraction
from itertools import combinations, product
import gzip
from math import comb
from random import Random
import unittest

from stlocal.budget import ITEM, ranks, spend
from stlocal.edition import spec
from stlocal.evidence import parse, path_for
from stlocal.factors import Problem, planes, verify_planes, reversible
from stlocal.geometry import CapacityError
from stlocal.interaction import Circuit
from stlocal.junction import Junction, rewire
from stlocal.logic import bit_rows
from stlocal.components import load_library
from stlocal.net import Cutoff
from stlocal.protocol import ROOT
from stlocal.transfer import ranking
from tools.freeze_m9 import render


class Budget(unittest.TestCase):
    def test_sealed_before_transfer(self):
        self.assertEqual(render(), (ROOT / "experiments/m9.json").read_bytes())
        cfg = spec("M9")["transfer"]
        self.assertEqual([x["train_index"] for x in cfg["picks"]], [9, 33, 45])
        self.assertEqual(set(cfg["inputs"]), {16383 - x for x in cfg["inputs"]})

    def test_sampling_and_charge(self):
        self.assertEqual(spend([(5, 3), (2, 0)], 8, 10),
                         {"status": "cutoff", "completed": 1, "paid": 10,
                          "stopped_at": 2, "partial": 7})
        self.assertEqual(spend([(5, 3), (2, 0)], 8, 11)["paid"], 11)
        self.assertEqual(spend([(3, 1)], 8, 1)["status"], "absent_in_prefix")
        for mode in ("uniform", "short_first", "fixed"):
            for seed in range(10):
                ids = ranks(mode, Random(seed), [1, 5, 25], 17)
                self.assertEqual(len(set(ids)), 17)
                if mode != "uniform":
                    self.assertEqual(set(ids[:6]), set(range(6)))

    def test_logged_probes(self):
        result = parse(path_for("M9").read_bytes())["result"]["search"]
        data = gzip.decompress((ROOT / "results/M9-prefix.bin.gz").read_bytes())
        details = parse(gzip.decompress((ROOT / "results/M9-budgets.json.gz").read_bytes()))
        raw = gzip.decompress((ROOT / "results/M2-probes.bin.gz").read_bytes())
        for mode, rounds in details.items():
            for trial in (rounds[0], rounds[-1]):
                for task, entry in trial.items():
                    c = result["contracts"][task]
                    pos = entry["offset_bytes"]
                    values = list(ITEM.iter_unpack(data[pos:pos + ITEM.size * c["cap"]]))
                    self.assertEqual(len(set(i for i, _ in values)), c["cap"])
                    self.assertTrue(all(raw[c["offset"] + i] == v for i, v in values))
                    self.assertEqual(spend(values, c["probes"], c["cap"]), entry["tight"])
            stats = result["strategies"][mode]
            if mode != "fixed":
                self.assertLess(abs(stats["ample"]["mean_coverage"] - stats["expected_ample"]), 0.5)


class PairedGraphs(unittest.TestCase):
    def test_ic_output_and_accounting(self):
        ops = (("and", 0, 1), ("or", 0, 2), ("and", 3, 4))
        for representation in "SP":
            circuit = Circuit(3, ops, representation)
            for x in bit_rows(4):
                trace = []
                r = circuit.run(x, trace=trace)
                self.assertEqual(r.outputs, x[:3] + (x[3] ^ ((x[0] & x[1]) & (x[0] | x[2])),))
                self.assertEqual(sum(r.census), len(trace))
                self.assertEqual(r.initial + 2*sum(r.census[1:3]) + 4*r.census[4], r.allocated)
                self.assertEqual(r.allocated - 2*r.interactions, 4)
            with self.assertRaises(Cutoff):
                circuit.run((0,) * 4, live_limit=2)
            with self.assertRaises(Cutoff):
                circuit.run((1,) * 4, limit=0)
        with self.assertRaises(ValueError):
            Circuit(2, (("and", 0, 2),))

    def test_independent_reference_and_planes(self):
        graph = Problem(3, ((1, 0), (1, 2)))
        vectors = planes(graph.width)
        truth = 0
        for i, x in enumerate(bit_rows(graph.width)):
            self.assertEqual(tuple((v >> i) & 1 for v in vectors), x)
            truth |= graph.truth(x) << i
        lib = load_library()
        for order, flags in graph.transforms():
            ops = graph.program(order, flags)
            program = reversible(graph.width, ops, lib)
            verify_planes(program, vectors, truth)
        with self.assertRaises(ValueError):
            graph.program((1, 2, 0), (1, False, 0))
        with self.assertRaises(ValueError):
            Problem(3, ((0, 1), (1, 0)))

    def test_exact_uniform_baseline(self):
        scores = [2, 3, 5, 3, 2, 9, 7]
        brute = [min(t) for t in combinations(scores, 3)]
        report = ranking(scores, [1, 2, 3])
        self.assertEqual(report["regret"], 1)
        self.assertEqual(report["uniform_triples"], comb(len(scores), 3))
        self.assertAlmostEqual(report["uniform_mean_min"], float(Fraction(sum(brute), len(brute))))
        self.assertAlmostEqual(report["uniform_optimum_probability"], brute.count(2) / len(brute))

    def test_paired_ledger(self):
        data = parse(path_for("M9").read_bytes())["result"]["transfer"]
        matrix = parse(gzip.decompress((ROOT / "results/M9-ic.json.gz").read_bytes()))
        for key, case in data["cases"].items():
            self.assertEqual(len(case["raw"]), 385)
            self.assertEqual(case["selected_indices"], [313, 361, 381])
            for engine, result in case["scores"].items():
                scores = [case["programs"][r["program"]][engine]["work"] for r in case["raw"]]
                self.assertEqual(ranking(scores, case["selected_indices"])["minimizers"],
                                 result["minimizers"])
                if engine == "reversible":
                    continue
                for i, cells in matrix[key].items():
                    rows = cells[engine]
                    self.assertEqual(len(rows), 128)
                    self.assertTrue(all(r[3] - 2 * r[1] == 15 and sum(r[4:]) == r[1] for r in rows))
                    self.assertEqual(max(r[1] for r in rows), case["programs"][int(i)][engine]["work"])


class PhysicalSwitch(unittest.TestCase):
    def test_local_and_inverse(self):
        j = Junction()
        for b, p in product(range(2), repeat=2):
            start = j.start(b, p, (0, 1, 1))
            s, _ = j.step(start, "switch")
            self.assertEqual(s.routes, start.routes)
            self.assertEqual(s.edges != start.edges, bool(p))
            self.assertEqual(j.step(s, "switch", True)[0], start)
            left, tick = j.step(s, "L")
            self.assertEqual(tick, "AB"[p ^ b])
            self.assertEqual(left.routes.lanes[1], s.routes.lanes[1])
            self.assertNotIn("switch", j.enabled(left, True))
            self.assertEqual(j.step(left, "R")[0], j.step(j.step(s, "R")[0], "L")[0])
            # A different physical matching at entrance changes the pulse on the rail.
            alternate = replace(start, edges=rewire(start.edges, 1))
            self.assertNotEqual(j.step(j.step(alternate, "switch")[0], "L")[1], tick)
            # Subsequent local sites never read the remote entrance again.
            self.assertEqual(j.step(replace(s, edges=rewire(s.edges, 1)), "L")[1], tick)

    def test_statuses(self):
        data = parse(path_for("M9").read_bytes())["result"]["junctions"]
        self.assertEqual(data["no_buffer"]["refused"], 16)
        self.assertEqual(list(data["coupled"]["signals"].values()), [1, -1, -1, 1])
        j = Junction(capacity=0)
        start = j.start(0, 0, (1, 1, 0))
        with self.assertRaises(Cutoff):
            j.walks(start, limits={"states": 1, "transitions": 30})
        walk = j.walks(start)[0]
        self.assertTrue(walk.blocked)
        with self.assertRaises(CapacityError):
            j.step(walk.end, "pack")
        self.assertEqual(j.walks(walk.end, True)[0].end, start)

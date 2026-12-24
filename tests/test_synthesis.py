from copy import deepcopy
from fractions import Fraction
import gzip
from itertools import combinations, permutations, product
from pathlib import Path
import tempfile
import unittest

from stlocal.evidence import canonical, parse, path_for, verify
from stlocal.m8 import checkpoint, clock, render, reuse
from stlocal.protocol import ROOT, protocol
from stlocal.sensitivity import hit_probability, sensitivity, within_length


class SearchOrder(unittest.TestCase):
    def test_population_formula_against_subsets(self):
        for n in range(9):
            for wins, cap in product(range(n + 1), repeat=2):
                samples = list(combinations(range(n), cap))
                hits = sum(any(i < wins for i in sample) for sample in samples)
                self.assertEqual(hit_probability(n, wins, cap), Fraction(hits, len(samples)))
        for bad in ((1, 2, 1), (1, 0, 2), (1, -1, 0), (1, True, 0)):
            with self.assertRaises(ValueError):
                hit_probability(*bad)

    def test_length_order_against_literal_permutations(self):
        for codes in product((0, 1), repeat=5):
            orders = [p + q for p in permutations(codes[:2]) for q in permutations(codes[2:])]
            for cap in range(6):
                hits = sum(0 in word[:cap] for word in orders)
                self.assertEqual(within_length(bytes(codes), [2, 3], cap), Fraction(hits, 12))
        for tiers, cap in (([], 0), ([1], 1), ([1, 4], 6), ([0, 5], 2)):
            with self.assertRaises(ValueError):
                within_length(bytes(5), tiers, cap)

    def test_prefix_and_distributions(self):
        result = parse(path_for("M8").read_bytes())["result"]
        row = result["discovery"]["order_sensitivity"]
        self.assertTrue(row["post_hoc"])
        self.assertEqual((row["fixed_prefix"], row["examined"]), (21, 7778))
        self.assertAlmostEqual(row["uniform_expected"], 15.032449987)
        self.assertAlmostEqual(row["short_first_expected"], 22.310930951)
        self.assertEqual(row["per_task"]["binary_08"]["short_first"], 1)
        self.assertEqual(row["per_task"]["erase_A"]["uniform"], 0)
        search = parse(path_for("M2").read_bytes())["result"]
        ic = parse((ROOT / "experiments/ic-summary.json").read_bytes())
        with self.assertRaises(ValueError):
            sensitivity(search, ic["m4"]["by_task"], b"", 4)


class Publication(unittest.TestCase):
    def test_recreate_offline_report(self):
        verify("M8")
        doc = parse(path_for("M8").read_bytes())
        html = (ROOT / "docs/report.html").read_bytes()
        payload = html.split(b'id="measurements">', 1)[1].split(b"</script>", 1)[0]
        self.assertEqual(parse(payload), doc)
        self.assertNotIn(b"@@MEASUREMENTS@@", html)
        self.assertNotIn(b"<script src=", html)
        self.assertEqual(doc["result"]["clock"]["traces"], 1416)
        self.assertEqual(doc["result"]["clock"]["operators"], 1546)
        self.assertEqual(doc["result"]["reuse"]["streams"], 135)
        stats = doc["result"]["reuse"]["by_task"]["full_adder"]["16"]
        self.assertEqual(stats["resident"]["validation_events"], 1440)
        self.assertEqual(stats["per_task"]["component_lookups"], 112)
        reads = doc["result"]["reuse"]["resident_readout"]["full_adder"]["16"]
        self.assertEqual(reads["fifo"], {"first": 14, "last": 464, "end": 480})
        self.assertEqual(reads["lifo"], {"first": 13, "last": 463, "end": 480})
        escaped = render({"test": "</script><script>"})[ROOT / "docs/report.html"]
        self.assertNotIn(b"</script><script>", escaped)
        self.assertIn(b"\\u003c/script>", escaped)

    def test_changed_checkpoint_and_sidecar(self):
        stage = "M7"
        released = parse((ROOT / "experiments/checkpoints.json").read_bytes())[stage]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "M7.json"
            doc = parse(path_for(stage).read_bytes())
            path.write_bytes(canonical(doc))
            sidecar = next(iter(doc["raw_sha256"]))
            raw = gzip.decompress((path_for(stage).parent / sidecar).read_bytes())
            target = Path(temp) / sidecar
            target.write_bytes(gzip.compress(raw, mtime=42))
            self.assertEqual(checkpoint(stage, released, path), doc["result"])
            target.write_bytes(gzip.compress(raw + b"\n"))
            with self.assertRaisesRegex(ValueError, "raw evidence"):
                checkpoint(stage, released, path)
            doc["result"]["calibration"]["eigen"]["measurement"]["visibility"] = 0
            path.write_bytes(canonical(doc))
            with self.assertRaisesRegex(ValueError, "changed checkpoint"):
                checkpoint(stage, released, path)

    def test_inconsistent_data_cannot_be_pooled(self):
        cfg = protocol()
        m3 = parse(path_for("M3").read_bytes())["result"]
        duplicate = deepcopy(m3)
        duplicate["streams"][1] = duplicate["streams"][0]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            reuse(duplicate, cfg)
        m3["streams"][0]["resources"]["depth"] += 1
        with self.assertRaises(ValueError):
            reuse(m3, cfg)
        m6, m7 = [parse(path_for(stage).read_bytes())["result"] for stage in ("M6", "M7")]
        m7["routed"]["2-1/2"]["operators_checked_on_first_payload"] = 15
        with self.assertRaises(ValueError):
            clock(m6, m7, cfg)

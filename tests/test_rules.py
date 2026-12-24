"""Cross-check the entire search with vectorized integer basis-state maps."""
from gzip import decompress
from itertools import permutations, combinations
from unittest import TestCase

import numpy as np

from stlocal.evidence import parse, path_for
from stlocal.logic import Gate
from stlocal.m5 import expand, score


def independent_maps(pair):
    x = np.arange(8, dtype=np.uint8)
    masks = (4, 2, 1)
    maps = [x ^ k for k in masks]
    maps.extend(np.where(x & a, x ^ b, x) for a, b in permutations(masks, 2))
    for wiring in permutations(masks):
        a, b = [sum(w for i, w in enumerate(wiring) if v & masks[i]) for v in pair]
        image = x.copy()
        image[[a, b]] = [b, a]
        maps.append(image)
    return np.array(maps)


class Rules(TestCase):
    @classmethod
    def setUpClass(cls):
        path = path_for("M5")
        cls.r = parse(path.read_bytes())["result"]
        cls.raw = decompress((path.parent / "M5-probes.bin.gz").read_bytes())

    def test_basis(self):
        self.assertEqual(len(self.raw), 24299968)
        self.assertEqual([tuple(r["pair"]) for r in self.r["training"]],
                         list(combinations(range(8), 2)))
        for row in self.r["training"]:
            maps = independent_maps(row["pair"])
            level = np.arange(8, dtype=np.uint8)[None, :]
            levels = [level]
            for _ in range(4):
                level = maps[:, level].transpose(1, 0, 2).reshape(-1, 8)
                levels.append(level)
            candidates = np.concatenate(levels)
            for m in range(16):
                # Target bit is the low bit. Each mask bit has two target probes.
                truth = np.array([i ^ ((m >> (i // 2)) & 1) for i in range(8)])
                fail = candidates != truth
                code = np.where(fail.any(axis=1), fail.argmax(axis=1) + 1, 0).astype(np.uint8)
                start = row["offset"] + m * len(candidates)
                self.assertTrue(code.tobytes() == self.raw[start:start + len(candidates)])
                key = f"binary_{m:02d}"
                self.assertEqual(row["compatible"][key], int((code == 0).sum()))
                if 0 in code:
                    self.assertEqual(row["selected"][key]["rank"], int(code.argmin()))

    def test_selection_and_transfer(self):
        best = min(self.r["training"], key=score)
        self.assertEqual(score(best), (-16, 28, (1, 3)))
        self.assertEqual(len(self.r["ties"]), 6)
        self.assertEqual(self.r["expanded_no_fusion"], 44)
        maps = independent_maps(best["pair"])
        for pair in self.r["ties"]:
            self.assertEqual(set(map(bytes, maps)), set(map(bytes, independent_maps(pair))))
        for case in self.r["holdout"].values():
            self.assertEqual(case["status"], "passed")
            self.assertGreater(case["gates"], case["fixed_gates"])
        with self.assertRaises(ValueError):
            expand((Gate("T", (0, 1, 2), (0, 3)),))

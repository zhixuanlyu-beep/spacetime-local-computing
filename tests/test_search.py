"""Second implementation checks every M2 rejection and compatibility byte."""
from itertools import combinations, permutations
import gzip
import unittest

import numpy as np

from stlocal.evidence import parse, path_for
from stlocal.logic import Gate
from stlocal.m2 import certify
from stlocal.probe import inspect
from stlocal.search import Contract, contracts, integer, alphabet, word_at


def vector_levels(width):
    masks = [1 << i for i in reversed(range(width))]
    ops = [(0, m) for m in masks]
    ops.extend(permutations(masks, 2))
    ops.extend((a | b, c) for a, b in combinations(masks, 2) for c in masks if c not in (a, b))
    table = np.arange(1 << width, dtype=np.uint8).reshape(1, -1)
    yield table
    for _ in range(4):
        new = np.empty((len(table), len(ops), table.shape[1]), dtype=np.uint8)
        for i, (enable, target) in enumerate(ops):
            new[:, i, :] = table ^ (target * ((table & enable) == enable).astype(np.uint8))
        table = new.reshape(-1, table.shape[1])
        yield table


class Discovery(unittest.TestCase):
    def test_all_assignment_bytes(self):
        path = path_for("M2")
        report = parse(path.read_bytes())["result"]
        raw = gzip.decompress((path.parent / "M2-probes.bin.gz").read_bytes())
        offset = 0
        for width in range(1, 5):
            tasks = [task for task in contracts() if task.width == width]
            for t in tasks:
                r = report["catalog"][t.name]
                self.assertEqual(r["offset"], offset)
                offset += r["count"]
            base = 0
            for level in vector_levels(width):
                for t in tasks:
                    row = report["catalog"][t.name]
                    delta = np.zeros(len(level), dtype=np.uint8)
                    for i, (src, dst) in reversed(list(enumerate(t.cases(), 1))):
                        delta[level[:, integer(src)] != integer(dst)] = i
                    pos = row["offset"] + base
                    self.assertTrue(delta.tobytes() == raw[pos:pos + len(level)], t.name)
                base += len(level)
            self.assertEqual(base, report["catalog"][tasks[0].name]["count"])
        self.assertEqual(offset, len(raw))
        self.assertEqual(offset, 3732060)

    def test_selected_graphs(self):
        report = parse(path_for("M2").read_bytes())["result"]
        for t in contracts():
            r = report["catalog"][t.name]
            if t.family == "erase":
                self.assertEqual(r["compatible"], 0)
                self.assertEqual(len({dst for _, dst in t.cases()}), 1)
                continue
            entry = r["selected"]
            word = tuple(Gate.parse(g) for g in entry["word"])
            self.assertEqual(word_at(alphabet(t.width), entry["rank"]), word)
            self.assertEqual(len(certify(t, word)), len(entry["cases"]))
            self.assertLessEqual(len(word), 4)
        self.assertEqual(inspect("binary_08", 0)["probe"], 7)
        self.assertEqual(inspect("binary_08", 10)["outcome"], "verified")

    def test_bad_specs(self):
        for op in (lambda: Contract("binary", "B", "A", 0),
                   lambda: Contract("unary", "A", "B", True),
                   lambda: Contract("erase", "A", "A"),
                   lambda: word_at(alphabet(2), 341),
                   lambda: inspect("copy_A", -1)):
            with self.assertRaises(ValueError):
                op()

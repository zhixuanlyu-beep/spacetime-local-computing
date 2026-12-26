"""M22. Independent scalar, bit-plane and native boundary checks."""
from dataclasses import replace
import gzip
from hashlib import sha256
import unittest

from stlocal.components import load_library
from stlocal.edition import spec
from stlocal.evidence import canonical, parse, path_for
from stlocal.interaction import E, reduce_graph
from stlocal.logic import bit_rows
from stlocal.m22 import discovery_probe
from stlocal.net import Cutoff
from stlocal.paired import (BooleanIC, MASKS, candidates, decode, expected, load_batch, planes,
                            prepare, reference, reversible, valid_source)


class PairedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.library = load_library()
        cls.limits = spec("M22")["limits"]
        cls.word = (("xor", 0, 2), ("nand", 1, 3), ("and", 3, 4))

    def test_exhausted_grammar(self):
        for n, counts in ((2, (4, 32, 448)), (3, (12, 144, 2880))):
            for k, count in enumerate(counts, 1):
                words = list(candidates(n, k, MASKS))
                self.assertEqual(len(set(words)), count)
                for word in words:
                    self.assertEqual(planes(n, word), sum(reference(word, x) << i
                                     for i, x in enumerate(bit_rows(n))))

    def test_invalid_bindings_and_dead_code(self):
        for bad in ((), (("not", 0, 1),), (("and", 0, 0),), (("xor", 1, 0),),
                    (("or", 0, 3),), (("or", True, 2),), (("and", -1, 1),),
                    (("or", 0, 2), ("xor", 0, 1))):
            self.assertRaises(ValueError, reversible, 3, bad, self.library)
            self.assertRaises(ValueError, BooleanIC, 3, bad, "S")
        self.assertFalse(valid_source(3, (("or", 0, 2), ("xor", 0, 1))))
        self.assertRaises(ValueError, BooleanIC, 3, self.word, "P", "invalid")

    def test_retained_inputs_and_wired_continuation(self):
        for context in (None, "and", "xor"):
            rows = tuple(bit_rows(4+int(bool(context))))
            # (a xor c) AND NOT(b AND (a xor c)) = (a xor c) AND NOT b.
            truth = sum(((a ^ c) & (1-b)) << i for i, (a, b, c) in enumerate(bit_rows(3)))
            want = tuple(expected(3, truth, row, context) for row in rows)
            self.assertEqual(tuple(expected(3, truth, y, context, True) for y in want), rows)
            self.assertEqual(any(expected(3, truth, y, context) != row
                                 for row, y in zip(rows, want)), bool(context))
            for engine in self.limits["engines"]:
                device = prepare(3, self.word, rows, engine, self.library, context)
                for order, other in (("fifo", "lifo"), ("lifo", "fifo")):
                    if engine == "reversible":
                        start = load_batch(device, rows)
                        final, steps, audit = device.run(start, order)
                        self.assertEqual(decode(device, final), want)
                        self.assertEqual(len(steps), len(rows)*(device.ng + device.program.width))
                        self.assertEqual(audit["clean_returns"], device.program.scratch*len(rows))
                        self.assertEqual(device.run(final, other, True)[0], start)
                    else:
                        undo = BooleanIC(3, self.word, engine[-1], context, True)
                        for row, target in zip(rows, want):
                            run = device.run(row, policy=order)
                            self.assertEqual(run.outputs, target)
                            self.assertEqual(sum(run.census), run.interactions)
                            self.assertEqual(run.allocated, len(row) + 2*run.interactions)
                            self.assertEqual(undo.run(run.outputs, policy=other).outputs, row)

    def test_budget_is_a_failure(self):
        rows = tuple(bit_rows(4))
        for engine in self.limits["engines"]:
            for key in ("native_work", "native_space"):
                limits = {**self.limits, key: 1}
                result = discovery_probe(3, self.word, rows, (), engine, self.library, limits)
                self.assertEqual((result["status"], result["completed"]), ("limit", 0))
        circuit = BooleanIC(3, self.word, "P")
        self.assertRaises(ValueError, circuit.run, rows[0], policy="bad")
        self.assertRaises(Cutoff, circuit.run, rows[0], limit=0)
        self.assertRaises(Cutoff, circuit.run, rows[0], live_limit=0)

    def test_residual_or_aliased_ic_outputs(self):
        valid = [-1, 6, -1, -1, 9, -1, 1, -1, -1, 4, -1, -1]
        kinds = [-1, -1, E, E]
        self.assertEqual(reduce_graph(kinds, valid, 2).outputs, (0, 0))
        for value in (-1, 6):
            wires = valid.copy()
            wires[4] = value
            self.assertRaisesRegex(ValueError, "aliased", reduce_graph, kinds, wires, 2)
        self.assertRaisesRegex(ValueError, "garbage", reduce_graph,
                               kinds+[E], valid+[-1]*3, 2)

    def test_residual_or_malformed_stream(self):
        rows = tuple(bit_rows(4))
        device = prepare(3, self.word, rows, "reversible", self.library, None)
        self.assertGreater(device.program.scratch, 0)
        self.assertRaises(ValueError, load_batch, device, rows[:-1])
        self.assertRaises(ValueError, load_batch, device, (rows[0][:-1], rows[1]+(0,), *rows[2:]))
        source = load_batch(device, rows)
        self.assertRaises(ValueError, decode, device, source)
        end, _, _ = device.run(source, "fifo")
        for data in ((1,)+end.data[1:], end.data[:-1]):
            self.assertRaises(ValueError, decode, device, replace(end, data=data))
        self.assertRaisesRegex(ValueError, "dirty", device.run,
                               replace(source, data=(1,)+source.data[1:]), "fifo")

    def test_archive_coverage_and_service(self):
        filename = path_for("M22")
        records = parse(gzip.decompress(filename.with_name("M22-paired.json.gz").read_bytes()))
        result = parse(filename.read_bytes())["result"]
        self.assertTrue(result["same_finite_coverage"])
        self.assertFalse(result["coverage_advantage"])
        for name, block in records.items():
            n = int(name)
            dist = result["widths"][name]["discovery"]
            found = {}
            for rank, entry in enumerate(block["candidates"], 1):
                self.assertEqual(rank, entry["rank"])
                truth = entry["truth"]
                found.setdefault(truth, rank)
                rows = tuple(expected(n, truth, x) for x in bit_rows(n+1))
                for engine in self.limits["engines"]:
                    run = entry["engines"][engine]
                    self.assertEqual(len(run["costs"]), len(rows))
                    self.assertEqual(run["readout"], sha256(canonical(rows)).hexdigest())
            size = 1 << (1 << n)
            self.assertEqual([i for i in range(size) if i not in found], dist["uncovered"])
            self.assertEqual(len(found), 16 if n == 2 else 199)
            for engine in self.limits["engines"]:
                self.assertEqual(dist["first"][engine], [found.get(i) for i in range(size)])
                for prefix in dist["curve"]:
                    self.assertEqual(prefix["covered"][engine],
                                     sum(v <= prefix["cap"] for v in found.values()))
            self.assertEqual(len(block["batches"]), len(found)*3)
            for item in block["batches"].values():
                digests = set()
                for engine in self.limits["engines"]:
                    for order in self.limits["orders"]:
                        row = item["engines"][engine]["orders"][order]
                        digests.add(row["output_digest"])
                        if engine == "reversible":
                            self.assertEqual(row["work"], row["gate_events"] + row["returns"])
                            self.assertEqual(row["inverse_work"], row["work"])
                        else:
                            self.assertEqual(sum(row["rules"]), row["work"])
                self.assertEqual(len(digests), 1)

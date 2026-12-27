from copy import deepcopy
from dataclasses import replace
import gzip
from hashlib import sha256
from statistics import median
import unittest

from stlocal.boolean import checked_roles
from stlocal.components import load_library
from stlocal.edition import spec
from stlocal.evidence import parse
from stlocal.m40 import exported
from stlocal.numerator_probe import probe
from stlocal.observer_checks import propagate
from stlocal.observer_circuit import pack
from stlocal.protocol import ROOT
from stlocal.rail_compile import check_deposit, compile_readout
from stlocal.rail_polynomial import deposit, fit
from stlocal.rail_recode import CAPS, encodings, transform, variants
from stlocal.rail_study import PROTOCOL, RAW, REPORT, binding
from stlocal.signed_support import Bound, STYLES, domain, layout

KEY = "z/01/keep/none/joint"


class ReadoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.basis = exported("M42", "M42-switches.json.gz")["cases"][KEY]["basis"]
        cls.roles = checked_roles(load_library())
        cls.limits = spec("M47")["limits"]
        cls.plan = layout(cls.basis, 16, cls.limits)

    def test_supported_domains(self):
        broad, normalized, seen = [domain(self.plan, s, self.limits) for s in STYLES]
        self.assertEqual([len(broad[0]), len(normalized[0]), len(seen[0])], [729, 417, 121])
        self.assertEqual((broad[1], normalized[1], seen[1]), (0, 0, 36864))
        self.assertTrue(set(seen[0]) < set(normalized[0]) < set(broad[0]))
        self.assertEqual(self.plan.evaluate(22), (10, 2, 6, -2))
        self.assertIsNone(self.plan.target(22, True))
        self.assertIsNotNone(self.plan.target(22, False))
        self.assertNotIn(21, dict(seen[0]))
        self.assertEqual(self.plan.evaluate(21), (6, 6, 2, 2))

    def test_unreachable_but_normalized(self):
        r = compile_readout(self.basis, 16, "reachable", self.limits, self.roles)
        self.assertEqual((r.polynomial.writes, r.polynomial.prefixes, r.polynomial.gates), (460, 24, 508))
        # On this unpromised input the sparse formula returns different bits.
        p = r.graph.program
        start = [0]*p.width
        for j, x in enumerate(r.layout.variables):
            start[1+p.scratch+x] = (21 >> j) & 1
        prefix = p.gates[:r.graph.bill["old"]]
        out = propagate(prefix, range(len(prefix)), start, 1)
        self.assertEqual([pack(out[i:i+5]) for i in r.graph.public[::5]], [14, 6, 2, 10])
        self.assertEqual(propagate(prefix, reversed(range(len(prefix))), out, 1), tuple(start))

    def test_degree_and_missing_terms(self):
        table = tuple((i, int(i == 7)) for i in range(8))
        with self.assertRaisesRegex(Bound, "degree"):
            fit(table, 3, 1, 2, 10, 0)
        with self.assertRaisesRegex(Bound, "terms"):
            fit(table, 3, 1, 3, 7, 0)
        with self.assertRaisesRegex(ValueError, "malformed"):
            fit(((0, 1), (0, 0)), 3, 1, 3, 8, 0)
        p = fit(table, 3, 1, 3, 8, 0)
        self.assertEqual((p.gates, p.scratch), (3, 1))
        with self.assertRaises(ValueError):
            deposit(p, (1, 2, 3), (4,), (2,))

    def test_dirty_outputs_and_undo(self):
        one = probe("z/01/keep/none", "joint", "1000", 0x57203)
        self.assertEqual((one["gates"], one["temporary"], one["wires"]), (1096, 2, 161))
        self.assertEqual(one["numerators"], [[0, 8, 8, 0], [4]*4, [4]*4, [2, 2, 6, 6]])
        self.assertTrue(one["restored"])
        with self.assertRaises(ValueError):
            probe("z/02/keep/none", "g", "012")

    def test_untrusted_input_and_boundaries(self):
        bad = deepcopy(self.basis)
        bad["moves"][1][1] = bad["moves"][1][0]
        with self.assertRaises(ValueError):
            layout(bad, 16, self.limits)
        bad = deepcopy(self.basis)
        bad["pieces"][1][2] = 7
        with self.assertRaises(ValueError):
            layout(bad, 16, self.limits)
        for k, style in (("states", "reachable"), ("patterns", "simplex"), ("variables", "simplex"),
                         ("wires", "simplex"), ("events", "simplex")):
            with self.assertRaisesRegex(Bound, k):
                compile_readout(self.basis, 16, style, {**self.limits, k: 3}, self.roles)
        with self.assertRaises(ValueError):
            domain(self.plan, "reference", self.limits)

    def test_invertible_temporary_transforms(self):
        for target in encodings(self.plan).values():
            for bits in range(1 << len(self.plan.variables)):
                self.assertEqual(transform(target, transform(target, bits)), bits)
        designs = variants(self.basis, 16, "reachable", self.limits, self.roles)
        for option, gates, scratch in zip(CAPS, (266, 265), (2, 3), strict=True):
            built = designs[option]
            check_deposit(built, built.outer())
            self.assertEqual((built.recipe.gates, built.graph.program.scratch), (gates, scratch))
            with self.assertRaises(ArithmeticError):
                check_deposit(built, built.outer()[:-1])
            # A changed gate inside one of the two deposits is not tolerated.
            p = built.graph.program
            changed = replace(p, gates=p.gates[:-1]+(p.gates[-2],))
            with self.assertRaises(ArithmeticError):
                check_deposit(replace(built, graph=replace(built.graph, program=changed)), built.outer())

    def test_all_separate_bills_and_timings(self):
        binding()
        meta = parse(REPORT.read_bytes())
        raw = gzip.decompress(RAW.read_bytes())
        self.assertEqual(meta["raw_sha256"], sha256(raw).hexdigest())
        data = parse(raw)
        times = parse((ROOT/"benchmarks/M47-time.json").read_bytes())
        self.assertEqual(times["protocol"], PROTOCOL)
        self.assertEqual(times["cases"], sorted(data["cases"]))
        for name, rounds in times["samples"].items():
            self.assertEqual(len(rounds), 3)
            for trial in rounds:
                self.assertEqual(len(trial["each"]), 36)
                self.assertEqual(trial["total"], list(map(sum, zip(*trial["each"]))))
            self.assertEqual(times["median_per_batch"][name],
                             [median(t["total"][i] for t in rounds) for i in (0, 1)])
        for style, group in meta["groups"]["all"].items():
            for option, prices in group.items():
                vals = [case[style][option]["hardware"] for case in data["cases"].values()]
                for k in ("gates", "wires"):
                    self.assertEqual(prices["vs_same"]["candidate"][k], sum(x[k] for x in vals))

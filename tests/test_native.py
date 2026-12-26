"""M27 tests. Cross-check search spaces without trusting their compilers."""
import unittest

from stlocal.edition import spec
from stlocal.logic import Gate, bit_rows
from stlocal.m27 import campaign
from stlocal.native import NativeIC, reversible
from stlocal.native_probe import query
from stlocal.native_search import classify, probe
from stlocal.net import Cutoff
from stlocal.selectors import SUMMARY, expressions, lower
from stlocal.evidence import canonical, parse
from tools.check_cells import alternative, run
from tools.check_native import inputs, matchings, verify_panel
from tools.check_native_contexts import recover
from tools.check_selectors import verify


class NativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = spec("M27")
        cls.report, cls.archive = inputs()

    def test_independent_wiring_and_gate_enumeration(self):
        candidates = probes = served = 0
        for key, panel in self.report["panels"].items():
            w, mode = key.split("/")
            for engine, data in panel.items():
                size, observed, services = verify_panel(int(w), mode, engine, data,
                                                       self.archive[key][engine])
                candidates += size
                probes += size*(2 << int(w))
                served += services
                self.assertEqual(size, data["discovery"]["candidates"])
                self.assertEqual(observed-services, len(data["service"]["rejected"]))
        self.assertEqual((candidates, probes, served), (126884, 1778176, 237))

    def test_alternative_reducer_on_every_first_witness_and_failures(self):
        for key in self.archive:
            w, mode = key.split("/")
            for e in ("IC-S", "IC-P"):
                sampled, rows, differences = run(int(w), mode, e, self.archive[key][e], 499)
                self.assertGreaterEqual(sampled, len(self.archive[key][e]["first"]))
                self.assertEqual(rows, sampled*(2 << int(w)))
                self.assertEqual(differences, 0)

    def test_strict_within_domain_and_exact_counterexample(self):
        self.assertTrue(self.report["bounded"])
        expected = {"2/direct": (1, 1, 15), "2/wrapped": (4, 12, 16),
                    "3/direct": (1, 2, 60), "3/wrapped": (5, 32, 75)}
        for key, group in self.report["panels"].items():
            cap = str(self.report["decision"][key]["budget"])
            order = ["IC-P", "IC-S", "reversible"]
            self.assertEqual(tuple(group[e]["budget"][cap]["served"] for e in order), expected[key])
            for e, panel in group.items():
                self.assertEqual(sum(panel["discovery"]["verdicts"].values()),
                                 panel["discovery"]["candidates"])
                self.assertEqual(len(panel["budget"][cap]["shuffled"]), 32)
        compare = self.report["decision"]["3/wrapped"]["comparisons"]["IC-S"]
        self.assertEqual(compare["sets"]["served"]["ic_only"], [202])

    def test_typed_controls_and_independent_plane_checks(self):
        self.assertEqual(verify(), {"2/direct": (1885, 2, 6), "3/direct": (9155, 3, 8),
                                    "2/wrapped": (1885, 15, 16), "3/wrapped": (9155, 140, 140)})
        doc = parse(SUMMARY.read_bytes())
        controls = doc["panels"]["3/wrapped"]["IC-S"]["controls"]
        # Reorder the existing IC-S population without adding a single core.
        # These 130 descriptions fit the original two-cell budget.
        raw = {canonical(tree): j for j, tree in enumerate(matchings(5))}
        selected = []
        rows = self.archive["3/wrapped"]["IC-S"]["rows"]
        for rank, term in enumerate(expressions(5)):
            if rank == 130:
                break
            selected.append(raw[canonical(lower(term, "IC-S"))])
        self.assertEqual(len(set(selected)), 130)
        self.assertEqual(len({rows[i][0] for i in selected}-{None}), 32)
        a = controls["130"]
        self.assertEqual([a[k] for k in ("primary_ic", "primary_reversible", "observed")], [5, 17, 32])
        self.assertEqual(controls["9155"]["served"], 140)
        for engine in ("IC-S", "IC-P"):
            t = lower((0, 1, 2), engine)
            c = NativeIC(3, t, engine[-1], "wrapped")
            for x in bit_rows(4):
                self.assertEqual(alternative(c, x), list(x[:3])+[x[3] ^ (x[1] if x[0] else x[2])])

    def test_context_loss_and_replacements(self):
        diagnostic = recover()
        self.assertEqual(len(diagnostic), 5)
        for (n, _), entry in diagnostic.items():
            self.assertEqual(entry["original"], {"alone": 0, "and": 1 << n, "xor": 1 << n})
            self.assertEqual(entry["original"], entry["canonicalizing"])
            self.assertEqual(sum(entry["replacement"].values()), 0)
        self.assertEqual(diagnostic[2, 12]["rank"], 3583)
        self.assertEqual(diagnostic[3, 240]["rank"], 8794)

    def test_early_exit_budget_and_invalid_signals(self):
        x = tuple(bit_rows(3))
        caps = self.cfg["limits"]
        for field, code in (("per_probe_work", "T"), ("per_probe_space", "S")):
            row = probe(2, 0, "IC-S", "wrapped", x, dict(caps, **{field: 0}))
            self.assertEqual((row[0], row[1]), (None, code))
            self.assertEqual(row[3:5], [code*8, code*8])
        self.assertRaises(Cutoff, probe, 2, (), "reversible", "direct", x,
                          dict(caps, per_probe_space=1))
        self.assertEqual(classify(2, ["10101010", "00000000"]), (None, "orders"))
        self.assertEqual(classify(2, ["10101010"]*2), (15, "ok"))
        self.assertEqual(classify(2, ["00101010"]*2), (None, "target"))
        self.assertRaises(ValueError, classify, 2, ["0"]*2)
        self.assertRaises(ValueError, NativeIC, 2, 99, "S", "direct")
        self.assertRaises(ValueError, reversible, 2, (Gate("X", (3,)),), "direct")

    def test_small_end_to_end_without_results(self):
        config = spec("M27")
        config["limits"].update(core_cells=0, core_gates=0, budgets={"2": [1], "3": [1]}, shuffles=1)
        report, _ = campaign(config)
        self.assertFalse(report["bounded"])
        self.assertEqual(report["panels"]["3/wrapped"]["IC-S"]["service"]["served"],
                         [0, 170, 204, 240, 255])

    def test_cli_replays_physical_case_including_failure(self):
        case = query(2, 12, "direct", "and", "0001")["methods"]
        self.assertEqual(case["native/IC-S"]["example"]["actual"], (0, 0, 0, 0))
        self.assertEqual(case["native/reversible"]["example"]["actual"], (0, 0, 0, 1))
        mux = query(3, 202, "wrapped", "xor", "11111")["methods"]
        self.assertEqual([mux[k]["rank"] for k in ("selectors/IC-S", "native/IC-S",
                                                   "native/reversible")], [13, 1663, 9791])
        self.assertFalse(mux["native/reversible"]["within_budget"])
        for args in ((2, -1), (3, 256), (1, 0), (2, 3, "direct", "alone", "01")):
            self.assertRaises(ValueError, query, *args)

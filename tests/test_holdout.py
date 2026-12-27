from copy import deepcopy
from fractions import Fraction
import gzip
from hashlib import sha256
import unittest

from stlocal.edition import spec
from stlocal.evidence import parse, path_for
from stlocal.holdout_fit import attempt
from stlocal.holdout_probe import probe, sealed
from stlocal.holdout_reference import obstruction, phase_bins, phase_proof, table_for, weights
from stlocal.holdout_sensor import apparatus, challenge, configurations, normalized
from stlocal.m40 import exported
from stlocal.m48 import previous
from stlocal.magnitude import expand
from stlocal.magnitude_study import RAW, REPORT, binding
from stlocal.readout_machine import read
from stlocal.signed_support import Bound, layout

KEY = "tilted/20/off/joint"


class HoldoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = spec("M48")
        cls.batch = sealed()
        cls.record = parse(path_for("M48").read_bytes())["result"]
        cls.data = exported("M48", "M48-transfer.json.gz")
        cls.basis = cls.data["bases"][cls.batch[KEY]["plans"]["split"]["basis"]]

    def test_both_position_clocks_and_all_marginals(self):
        self.assertEqual(weights(self.cfg["clocks"]["adjacent"]), (1, 0, 1, 2))
        self.assertEqual(weights(self.cfg["clocks"]["tilted"]), (5, 1, 1, 1))
        for device in ("adjacent/20/keep", "tilted/20/off"):
            measure, clear = apparatus(device, self.cfg)
            for view in self.cfg["denominators"]:
                info, table = table_for(device+"/"+view, self.cfg)
                self.assertEqual(info["minimal"], len(table))
                for i in range(1, 64):
                    w = bin(i)[3:]
                    self.assertEqual(tuple(read(table, w)), measure(w, view))
                    self.assertEqual(measure(w, view), normalized(measure(w, "joint"), view))
            clear()
        with self.assertRaises(ValueError):
            normalized((1, 1, 0, 0), "clock")

    def test_stops_and_disjoint_roles(self):
        key = "tilted/23/keep/joint"
        guesses = self.batch[key]["learners"]
        self.assertEqual(guesses["plain_high"]["trial"]["limit"], "singular")
        self.assertEqual(guesses["repair_low"]["trial"]["limit"], "queries")
        self.assertEqual(guesses["repair_high"]["trial"]["queries"], 6929)
        self.assertEqual(self.data["cases"][key]["grades"]["repair_high"]["rank"], 69)
        self.assertEqual(self.batch[key]["plans"]["unsplit"]["status"], "orbit")
        large = self.batch["tilted/23/off/joint"]["plans"]["unsplit"]
        self.assertEqual((large["status"], large["wires"]), ("budget", 1766))
        stopped, samples = attempt(lambda w: (1, 0), self.cfg["limits"], 2, True)
        self.assertEqual(stopped["trial"]["limit"], "queries")
        self.assertEqual([k for k, v in samples], ["", "0"])

    def test_challenge_and_corruption(self):
        sensor, clear = challenge()
        for word in ("", "0000", "11010110", "0"*63, "01"*80):
            self.assertEqual(sensor(word, "p"), phase_bins(word))
        clear()
        o = obstruction(8)
        self.assertEqual((o["first_over"], o["zeros"][4]), (4, (49, 576)))
        self.assertEqual([sum(row) for row in o["zeros"]], [5**i for i in range(13)])
        trial = deepcopy(self.batch["rational/p"]["learners"]["repair_high"]["trial"])
        self.assertEqual(phase_proof(trial)["minor"], [2, 25])
        trial["model"]["inverse"][0][0][1][0] += 1
        self.assertEqual(phase_proof(trial), {"result": "wrong", "equation": "action0"})
        result = probe("rational/p", "0"*80)
        self.assertEqual(result["denominators"][-1], 5**80)
        self.assertIsNone(result["circuit"])
        with self.assertRaisesRegex(ValueError, "precision"):
            probe("rational/p", "0", "split")

    def test_overlap_and_exact_coverage(self):
        finite = {k+"/"+v for k in configurations(self.cfg) for v in self.cfg["denominators"]}
        self.assertEqual(set(self.batch), finite | {"rational/p"})
        old = {k for r in previous().values() for k in r}
        earlier = exported("M37", "M37-circuits.json.gz")["views"]
        for view, rows in earlier.items():
            for row in rows.values():
                self.assertTrue({k+"/"+view for k in row["settings"]} <= old)
        for group, expected in [("finite", [31, 40, 31, 48]), ("novel_behaviors", [24, 31, 24, 37])]:
            results = self.record["groups"][group]["learners"]
            self.assertEqual([results[k]["exact_reversible"] for k in self.cfg["learners"]], expected)
        self.assertEqual(len({self.data["cases"][k]["behavior"] for k in self.record["novel"]}), 37)
        self.assertFalse(any(self.data["cases"][k]["prior"] for k in self.record["novel"]))

    def test_translation_and_limits(self):
        limits = spec("M47")["limits"]
        with self.assertRaisesRegex(Bound, "not ternary"):
            layout(self.basis, 32, limits)
        for method in ("binary", "one_hot"):
            lifted = expand(self.basis, method)
            with self.assertRaisesRegex(Bound, "variables"):
                layout(lifted, 32, limits)
            device = layout(lifted, 32, dict(limits, variables=18))
            self.assertEqual(len(device.variables), 18)
            values = [Fraction()]*len(self.basis["initial"])
            for (i, _), number in zip(lifted["rows"], lifted["initial"], strict=True):
                values[i] += Fraction(*number)
            self.assertEqual(values, [Fraction(*r) for r in self.basis["initial"]])
        bad = deepcopy(self.basis)
        bad["moves"][0][1] = bad["moves"][0][0]
        with self.assertRaisesRegex(ValueError, "action"):
            expand(bad, "binary")
        with self.assertRaisesRegex(ValueError, "unknown"):
            expand(self.basis, "guess")

    def test_pair_of_end_to_end_replays(self):
        for method in ("binary", "one_hot", "split"):
            r = probe(KEY, "1011", method=method, mask=0xfac)
            self.assertEqual(r["probability_ratios"][-1], (0, 3, 0, 1))
            self.assertTrue(r["model_restored"] and r["circuit"]["restored"])
            self.assertEqual(r["circuit"]["post_grade"], method != "split")
        with self.assertRaisesRegex(ValueError, "not ternary"):
            probe(KEY, "1", "recoded")
        self.assertTrue(probe("adjacent/20/keep/g", "010")["circuit"]["restored"])
        with self.assertRaises(ValueError):
            probe(KEY, "12")
        with self.assertRaises(ValueError):
            probe("rational/p", "1", mask=1)

    def test_supplement_binding_and_rollup(self):
        _, novel = binding()
        info = parse(REPORT.read_bytes())
        body = gzip.decompress(RAW.read_bytes())
        self.assertEqual(sha256(body).hexdigest(), info["raw_sha256"])
        self.assertEqual(len(parse(body)["cases"]), 18)
        self.assertEqual(novel, self.record["novel"])
        panel = info["groups"]["finite"]
        self.assertEqual(panel["binary16"]["stops_and_passes"], {"executed": 15, "variables": 3})
        prices = panel["binary24"]["deployed"]
        self.assertEqual(prices["wins"], 48)
        self.assertEqual(prices["candidate"], {"gates": 17118, "wires": 2856})


if __name__ == "__main__":
    unittest.main()

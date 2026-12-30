"""Small live runs and independent checks on the learned M64 readouts."""
from collections import defaultdict
import gzip
from hashlib import sha256
from itertools import product
import subprocess
import sys
import unittest

from stlocal.access_fringe import fringes
from stlocal.access_law import advance, decoder, initial, interval, symbolic
from stlocal.access_trial import PRIMARY, RAW, SUMMARY
from stlocal.access_vectors import density, pure, step, vectors
from stlocal.edition import spec
from stlocal.evidence import parse
from stlocal.m64 import lessons
from stlocal.protocol import ROOT
from stlocal.readout_gates import compile_word, execute, plan
from stlocal.readout_search import candidates, certificate, correct, learn, parity


class Learning(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = spec("M64")
        cls.learned = lessons(cls.cfg, None)
        raw = gzip.decompress((ROOT/"results/M64-readout.json.gz").read_bytes())
        if sha256(raw).hexdigest() != PRIMARY:
            raise ValueError("unexpected primary observations")
        cls.source = parse(raw)["source"]

    def test_discovery_without_hidden_state(self):
        costs = candidates(1, "local_z")
        self.assertEqual(costs, ((1, "IIZ"), (1, "IZI"), (2, "IZZ")))
        observed = {"IIZ": [1, 1], "IZI": [2, 0]}
        run = learn(costs, observed.__getitem__, 0, 7)
        self.assertEqual(run["answer"], ["IZI", 1])
        self.assertEqual((run["preparations"], run["permits"], run["probe_gates"]), (4, 28, 4))
        for invalid in ("III", "", "IXQ"):
            with self.assertRaises(ValueError):
                compile_word(invalid, 0)
        with self.assertRaises(ValueError):
            candidates(1, "mystery")

    def test_nonclassical_word_and_dirty_successor(self):
        rows = self.source["distant"]["2/1"]
        pair = [row["reads"][3]["vector"] for row in rows]
        self.assertEqual(certificate(pair, 2, "local_z", 4)["access"], "identical")
        answer = self.learned["tasks"]["2/1/4"]["lessons"]["local"]["runs"]["exact"]["answer"]
        self.assertEqual(answer, ["IIYZ", 1])
        self.assertTrue(correct(pair, answer))
        self.assertFalse(correct(pair, ["IIYZ", 0]))
        self.assertEqual(plan(*answer)["depth"], 5)
        self.assertEqual(sum(execute(v, answer, a) for a, v in enumerate(pair)), 32)
        with self.assertRaises(ArithmeticError):
            execute(pair[0], answer, 1)

    def test_hidden_local_pair_and_false_positive(self):
        rows = self.source["longer"]["1/3"]
        v = [row["reads"][5]["vector"] for row in rows]
        cert = certificate(v, 1, "local", 6)
        self.assertEqual(cert["matrix"][0], cert["matrix"][1])
        self.assertEqual([row["reads"][6]["p2"] for row in rows], [0, 2])
        entry = self.learned["tasks"]["1/3/6"]["lessons"]
        self.assertIsNone(entry["local"]["runs"]["exact"]["answer"])
        word, _ = entry["local"]["runs"]["4"]["answer"]
        self.assertEqual([parity(vec, word) for vec in v], [1, 1])
        self.assertEqual(certificate(v, 1, "full", 6)["access"], "orthogonal")
        self.assertTrue(correct(v, entry["full"]["runs"]["exact"]["answer"]))

    def test_supplement_with_physical_inverse(self):
        material = gzip.decompress(RAW.read_bytes())
        self.assertEqual(sha256(material).hexdigest(), parse(SUMMARY.read_bytes())["sha256"])
        subset = {k: self.learned["tasks"][k] for k in ("2/1/24", "2/1/4")}
        fresh, totals = fringes(self.cfg, {"tasks": subset}, self.source)
        archive = parse(material)["fringe"]
        for key in subset:
            self.assertEqual(archive[key]["trials"], fresh[key]["trials"])
        self.assertEqual(totals["apparatus"], 32)
        self.assertEqual(totals["changed_standard"], 0)
        self.assertEqual(totals["changed_complement"], 4)
        self.assertEqual(totals["local_displaced"], 2)

    def test_independent_archive(self):
        cmd = [sys.executable, str(ROOT/"tools/check_decoder.py")]
        self.assertIn("M64 independent readout OK", subprocess.check_output(cmd, text=True))


class AccessLaw(unittest.TestCase):
    def test_zero_memory_law_and_period_extension(self):
        for r, u in product((1, 2, 3, 4, 5, 6, 7, 8, 15, 128), range(4)):
            t = interval(r, u)
            self.assertEqual(symbolic(r, u)["hidden"], [t, 2*t])
            self.assertIsNone(decoder(r, u, 10**12*t))
            self.assertIsNotNone(decoder(r, u, 10**12*t+1))
        for args in ((0, 0, 2), (1, -1, 2), (1, 2, 0), (True, 2, 1)):
            with self.assertRaises(ValueError):
                decoder(*args)

    def test_direction_is_not_certainty(self):
        self.assertEqual(vectors(2, 2, "plus")["flipped"], [2, 6])
        self.assertEqual(vectors(2, 1, "mixed")["exceptions"], [2, 3, 5, 8, 9, 11])
        self.assertEqual(vectors(2, 1, "zero")["exceptions"], [])
        self.assertEqual(advance(initial(2), 2, 2).local(2), ("IZII", 0))

    def test_uniform_mixture_matches_explicit_separate_inputs(self):
        # Do not sum independent initial memory amplitudes coherently.
        r, u = 3, 1
        for a in (0, 1):
            states = [{(t, b, j): amp for (t, b, _), amp in pure(r, u, a, False).items()}
                      for j in range(1 << r)]
            for _ in range(8):
                states = [step(v, r, u) for v in states]
                ref = density(states[0], True)
                explicit = defaultdict(complex)
                for state in states:
                    for ij, z in density(state, False).items():
                        explicit[ij] += complex(*z)
                for b, i, j in product(range(2), range(8), range(8)):
                    self.assertEqual(explicit[b, i, j], complex(*ref.get((b, i ^ j), (0, 0))))

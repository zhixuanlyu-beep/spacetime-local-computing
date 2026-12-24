from dataclasses import replace
from itertools import product
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from stlocal.edition import spec
from stlocal.evidence import parse, path_for
from stlocal.feedback import Feedback, Wave, propagate
from stlocal.interference import split, prepare, evolve, PHASES
from stlocal.junction import rewire


class OpticalLoop(TestCase):
    def test_exact_wave_and_independent_optics(self):
        seed = Wave.source()
        np.testing.assert_allclose(seed.mix().array(), prepare("eigen"))
        for word, q, status in product(("AAB", "BBA", "AB", "ABA"), range(4),
                                       ("clear", "mark", "erase")):
            out = propagate(seed, word, q, status)
            self.assertEqual(propagate(out, word[::-1], q, status, True), seed)
            numeric = evolve(prepare("eigen"), ("M" if status != "clear" else "") + word
                             + ("M" if status == "erase" else ""))
            numeric[1] *= PHASES[q]
            np.testing.assert_allclose(out.array(), split(numeric), atol=1e-12)
            self.assertEqual(out.denominator_squared, 16)
        with self.assertRaises(ValueError):
            Wave(seed.amplitudes, 1)

    def test_handoff_without_probabilities_or_log(self):
        for setting in spec("M10")["cases"].values():
            size = sum(setting[:2])
            for b, p in product(range(2), repeat=2):
                machine = Feedback(*setting)
                start = machine.start(b, p, (0,)*size, (1,)*size)
                with patch.object(Wave, "array", side_effect=AssertionError("numeric oracle")):
                    end = machine.run(start)[0]
                    self.assertEqual(Feedback(*setting).reverse(end)[0], start)
                if len(end.first.field.ports()) == 2:
                    self.assertEqual(end.second, start.second)
                else:
                    self.assertIsNotNone(end.second.outgoing)

    def test_false_history_is_not_repaired(self):
        f = Feedback(2, 1, 1, "clear", True)
        a = f.start(1, 0, (1, 0, 1), (0, 1, 1))
        end, _ = f.run(a)
        self.assertEqual(end.second.outgoing, 1)
        # If a saved copy of the old matching existed, an incorrect terminal
        # matching might be silently corrected during inversion.
        bad = replace(end, edges=rewire(end.edges, 1))
        restored, _ = Feedback(2, 1, 1, "clear", True).reverse(bad)
        self.assertNotEqual(restored, a)

    def test_interventions(self):
        m = parse(path_for("M10").read_bytes())["result"]
        self.assertEqual(m["attempted"], 2240)
        self.assertEqual(m["completed"] + m["needs_coherence"], m["attempted"])
        for k, expected in (("coupled", 256), ("cut", 0), ("erased", 256)):
            self.assertEqual(m["effects"][k]["changed_second_routing"], expected)
        self.assertEqual(m["settings"]["coupled"]["match_histogram"], [256, 0])
        self.assertEqual(m["settings"]["opposite"]["match_histogram"], [0, 256])
        self.assertEqual(m["settings"]["marked"]["completed"], 0)
        self.assertEqual(m["settings"]["equal"]["completed"], 0)
        self.assertEqual(m["settings"]["equal_aligned"]["completed"], 64)

"""Independent mode reference, counterexamples, limits and a 513-state witness."""
from itertools import product
import unittest

from stlocal.active import estimate, learn
from stlocal.active_batch import sensor
from stlocal.active_grade import grade, identity
from stlocal.edition import spec
from stlocal.learn_terminal import normalized
from stlocal.packet import Device
from stlocal.spectral_observer import canon, reference
from tools.sector_model import combined
from tools.check_active import replay


class VerificationTests(unittest.TestCase):
    def test_mode_gauge_is_independent(self):
        first = {(1, 0): (2, -1), (0, 0): (2, 1)}
        rotated = {k: (a+3*b, b-3*a) for k, (a, b) in first.items()}
        self.assertEqual(canon(first), canon(rotated))
        with self.assertRaises(ValueError):
            canon({(0, 0): (0, 0)})

    def test_controlled_pair_and_both_bases(self):
        pair = (Device("z", 0, "keep"), Device("z", 2, "keep"))
        self.assertEqual(reference(pair, 1, ("p",)), {"limit": 1})
        views = ("joint", "p", "g")
        ref = reference(pair, 8192, views)
        read, clear = sensor(pair)
        for view in views:
            table = ref["tables"][view]
            sizes, match = combined("z/02/keep/none", view, {"sector": 8192, "product": 8192})
            self.assertEqual(identity(view, table), identity(view, match))
            self.assertEqual(sizes["states"], len(table))
            for w in product("01", repeat=5):
                word = "".join(w)
                self.assertEqual(estimate(table, word), normalized(read(word), view))
        clear()

    def test_witness_replay_and_budget(self):
        limits = dict(spec("M38")["limits"], states=3)
        meter = lambda w: (len(w) % 4,)
        result = learn(meter, limits, "fixed3")
        bank = {}
        key = replay(meter, result, "fixed3", None, limits, bank)
        self.assertEqual(bank[key]["count"], 4)
        self.assertEqual(grade(result, [[(0,), 0, 0]])["result"], "limit")
        self.assertEqual(grade(result, None)["result"], "open")
        result["transcript"] = "corrupt"
        with self.assertRaises(ValueError):
            replay(meter, result, "fixed3", None, limits, {})

    def test_observation_distinction(self):
        # A query error is checked against a specific reachable pair.
        table = [((0, 1), 0, 1), ((1, 0), 1, 0)]
        result = grade({"machine": [((0, 1), 0, 0)], "training_errors": 0}, table)
        self.assertEqual(result["word"], "1")
        self.assertNotEqual(result["predicted"], result["expected"])

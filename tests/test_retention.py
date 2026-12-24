from dataclasses import replace
from itertools import product
import unittest

from stlocal.components import load_library
from stlocal.edition import spec
from stlocal.m14 import automata
from stlocal.motifs import Job, recipes, workload, workflow_census
from stlocal.resident import Resident
from stlocal.retention import Service, serve, turn
from stlocal.selection import selected


class RetentionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = spec("M14")
        cls.library = load_library()
        cls.catalog = recipes(cls.cfg, cls.library)

    def test_local_control_is_a_permutation(self):
        periods = self.cfg["training"]["periods"]
        self.assertEqual(automata(periods), 12 * sum(1+3*(p-1) for p in periods))
        self.assertEqual(turn(None, 0, 4), (0, 1))
        self.assertIsNone(turn((0, 3), 0, 4))
        self.assertEqual(turn((0, 3), 2, 4), (0, 3))
        self.assertEqual(turn((0, 1), 0, 4, False), (0, 1))
        with self.assertRaises(ValueError):
            turn((1, 1), 0, 4)

    def test_sealed_training_and_corrupt_layout(self):
        cfg, lib, cat, data, digest = selected()
        self.assertEqual(data["selection"], {"period": 64, "frozen": [0, 1]})
        self.assertEqual(data["certification"]["probes"], 96)
        with self.assertRaises(ValueError):
            cat[0].verify(Resident(cat[1].program, 1))
        with self.assertRaises(ValueError):
            replace(cat[0], paths=()).verify(Resident(cat[0].program, 1))

    def test_motif_composition_and_all_dirty_targets(self):
        for shape, width in [("fork", 6), ("cascade", 7)]:
            self.assertEqual(workflow_census(shape, [[4, 3, 5]], self.catalog), 2**(width+1))
        with self.assertRaises(ValueError):
            Job("pair", (-1, 0), (0,)*5, 0)

    def test_reuses_an_actual_graph_and_recreates_it_on_cleanup(self):
        s = Service(self.catalog, self.library, "local", 2, ())
        s.request(0, (0, 1, 0), 1, 0, False)
        handle = s.cells[0].device
        s.request(2, (0, 1, 0), 1, 1, False)
        self.assertIs(s.cells[0].device, handle)
        s.request(0, (0, 1, 0), 1, 2, False)
        self.assertIsNone(s.cells[0])
        before = s.stats["builds"]
        s.finish((Job("pair", (0, 2), (0,)*5, 0),))
        self.assertEqual(s.stats["builds"], before+1)
        self.assertEqual(s.stats["builds"], s.stats["recycles"])

    def test_equal_outputs_paid_fault_and_scan(self):
        jobs = workload("fork", ((0, 1, 0), (4, 3, 5)), 2, 8)
        answers = [j.expected(self.catalog) for j in jobs]
        for strategy, inject in product(self.cfg["strategies"], (True, False)):
            seed = 17 if strategy == "random" else None
            m, log = serve(jobs, self.catalog, self.library, strategy, 4, (0, 1), seed, inject=inject)
            self.assertEqual(log["outputs"], answers)
            self.assertEqual(m["work"], sum(m["events"].values()))
            self.assertEqual(m["residual_bits"], 0)
            self.assertEqual(m["refusals"], 3 if inject else 0)
            self.assertEqual(m["refusals"], m["events"].get("retry", 0))
            self.assertEqual(m["builds"], m["recycles"])
            self.assertLessEqual(m["last_ready"], m["work"] - m["cleanup_work"])
            if strategy in ("local", "random"):
                self.assertEqual(m["events"]["controller"], 2*m["calls"])
                self.assertLessEqual(m["peak"]["graphs"], 3)
            if strategy == "random":
                self.assertEqual(m["events"]["coin"], 2*m["entropy_bits"])

"""M67. Local activation, coherent reuse and exact control resources."""
import unittest

from stlocal.reader_bank import Bank, assemble, compile_tree, library, tape_shift
from stlocal.reader_dynamics import run
from stlocal.reader_ring import one, Permits, Apparatus
from stlocal.reader_timing import assess
from tools.check_station import audit


class ReaderStation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = assemble(3, {t["scope"][0]+1: t["tree"] for t in library()["whole"]})

    def test_forbid_particle_and_rotation_of_latch(self):
        for word in ("XIIII", "IXIII", "IYIII", "IIZI"):
            with self.assertRaises(ValueError):
                compile_tree({"word": [word, 0]}, 3)

    def test_coherence_disappears_and_returns(self):
        rows, counts = run(self.shared, 1, 0, 1, 48)
        self.assertEqual(counts["calls"], 16)
        self.assertEqual(counts["exact_states"], 48)
        self.assertEqual([r["fidelity"] for r in rows[9:13]], [[1, 2]]*3+[[1, 1]])
        self.assertEqual([r["distance"] for r in rows[9:13]], [[1, 4]]*2+[[0, 1]]*2)
        self.assertTrue(all(r["dirty"] == [0, 1] for r in rows))

    def test_never_validate_only_an_endpoint(self):
        bank = self.shared
        early = Bank(3, tape_shift(bank.table), bank.lanes)
        rows, _ = run(early, 1, 1, 0, 48, verify=False)
        self.assertIs(rows[0]["action"], False)
        self.assertIs(rows[-1]["action"], False)
        self.assertIs(rows[-1]["exact"], True)
        self.assertEqual(rows[8]["fidelity"], [5, 8])
        self.assertEqual(rows[8]["z"], [1, 4])
        with self.assertRaises(ArithmeticError):
            run(early, 1, 1, 0, 1)

    def test_options_and_invalid_timing_states(self):
        for name, state, scratch, ticks in (("individual", 192, 0, 305), ("pulse", 24, 0, 144),
                                             ("residues", 11, 1, 146), ("binary", 5, 4, 230)):
            result = assess(name, self.shared)
            self.assertEqual([result["bill"][k] for k in ("state", "scratch", "forward")],
                             [state, scratch, ticks])
            if state < 24:
                self.assertEqual(result["other"]["invalid"], (1 << state)-24)

    def test_opposite_control_and_no_marker(self):
        device = Apparatus(Permits(3, 4, 0))
        layout = [3, 4, 0, "1"]
        for absent in (False, True):
            for order in (False, True):
                expected = run(self.shared, 1, 1, 0, 10, 0, 1, frames=True)[0]
                record = one(layout, device, self.shared, 1, 3, order, 10, expected, 0, 1, absent)
                self.assertEqual(len(record["stops"]), 0 if absent else 10)
                if not absent:
                    self.assertTrue(all(v["read"]["z"] == [1, 1] for v in record["stops"]))

    def test_recompute_from_source_columns(self):
        self.assertEqual(audit(), {"gate_schedules": 476, "ledger": 4608, "coherent": 3072,
                                   "physical": 1092, "timer_transitions": 96,
                                   "error_then_restoration": 100})

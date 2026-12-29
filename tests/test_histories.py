"""Checks for finite storage, measurement disturbance and history codes."""
from copy import deepcopy
import unittest

from stlocal.batch import prerequisites
from stlocal.edition import spec
from stlocal.evidence import check, parse, path_for
from stlocal.history_probe import probe
from stlocal.m19 import archive
from stlocal.m53 import census
from stlocal.protocol import ROOT
from stlocal.record_effects import I, ZERO, prefixes, reduced, total
from stlocal.record_fifo import audit, classes, data_bit, exchange, mark, move, traffic, word
from stlocal.record_return import Codebook, Returns
from stlocal.record_witness import witness
from stlocal.return_study import study
from tools.check_history import verify
from tools.check_returns import extension


class Storage(unittest.TestCase):
    def test_vacancy_is_not_data(self):
        flags = mark(0)
        self.assertEqual(word(flags, 0), 0)
        with self.assertRaises(BufferError):
            mark(flags)
        free = move(flags, 0, 1)
        self.assertEqual(mark(free), 3)
        with self.assertRaises(BufferError):
            move(free, 0, 1)
        self.assertEqual(move(free, 0, 1, True), flags)
        self.assertEqual(mark(flags, True), 0)
        with self.assertRaises(ArithmeticError):
            word(free, data_bit(0))

    def test_transfer_both_values_and_spectator(self):
        for flags in range(4):
            for edge in range(5):
                a, b = data_bit(edge), data_bit(edge+1)
                spectators = 31 | 64
                v = spectators + a*(flags & 1)+b*(flags >> 1)
                out = exchange(v, edge)
                self.assertEqual(out, spectators + a*(flags >> 1)+b*(flags & 1))
                self.assertEqual(exchange(out, edge), v)

    def test_capacity_and_cost(self):
        for c in range(9):
            d = audit(c)
            self.assertEqual(d["flags"], 1 << (c+1))
            self.assertEqual(d["first_refusal"], c+2)
            self.assertEqual(d["hops_to_full"], c*(c+1)//2)
            for eager in (True, False):
                self.assertTrue(traffic(c, c, eager).summary()["D_free"])
                self.assertFalse(traffic(c, c+1, eager).summary()["D_free"])
                with self.assertRaises(BufferError):
                    traffic(c, c+2, eager)
        self.assertNotEqual(traffic(8, 8, True).before, traffic(8, 8, False).before)
        self.assertEqual(classes(8), {"length": 8, "latest": 2, "parity": 2, "both": 4, "full": 256})

    def test_local_clear_retains_environment(self):
        data = witness()
        self.assertEqual(data["exported"]["D"], [0, 1])
        self.assertEqual(data["exported"]["external"], [1, 2])
        self.assertEqual(data["returned"]["rho"], data["discarded_rho_only"])
        self.assertEqual(data["returned"]["rho"][2], 0)
        self.assertEqual(data["unwritten"]["rho"][2], 1)

    def test_negative_effect_and_missing_prefix(self):
        self.assertEqual(total([ZERO, I]), I)
        with self.assertRaises(ArithmeticError):
            reduced([2, 2, 1, 0, 2])
        with self.assertRaises(ArithmeticError):
            prefixes([{"histories": {"0": I}}, {"histories": {"3": I}}])


class HistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.geometry = spec("M53")["geometry"]
        cls.archived = archive("M53-histories.json.gz")
        cls.result = parse(path_for("M53").read_bytes())["result"]

    def test_reconstruct_and_compare(self):
        self.assertEqual(prerequisites("M53"), {"M52"})
        self.assertEqual(verify(self.archived, self.geometry), 4608)
        for key, value in census(self.archived, 8).items():
            check(value, self.result[key])
        bad = deepcopy(self.archived)
        bad["2/4/0/7"]["effects"]["k1/0"]["fresh"][0]["left"] = I
        with self.assertRaisesRegex(ValueError, "incorrect marginal"):
            verify(bad, self.geometry)

    def test_disturbance_and_parity(self):
        data = probe(2, 4, 4, 6, 8, "k1", 0, 3)
        self.assertEqual(data["measurements"][-1]["left"],
                         {"xor": "55/64", "echo": "55/64", "fresh": "21/64"})
        self.assertEqual(probe(2, 5, 20, 7, 8, "k1", 0, 0)["measurements"][-1]["odd"],
                         {"xor": "1", "fresh": "1/2"})

    def test_full_history_and_delayed_observation(self):
        sample = probe(2, 4, 0, 7, 8, "z", 0, 0, rank=54)
        self.assertEqual((sample["history"], sample["probability"]), ("10101010", "1/16"))
        self.assertEqual(sample["encoded"], (0, 54))
        self.assertEqual(sample["decoded"], (170, 0))
        with self.assertRaises(ValueError):
            probe(2, 4, 0, 7, 8, "z", 0, 0, history="11111111")
        self.assertEqual(probe(2, 4, 0, 7, 1024, "z", 0, 0, code=True)["rank_bits"], 712)

    def test_capacity_after_orthogonalization(self):
        d = Returns.chain(4, 0, 2)
        self.assertEqual([Codebook(d, j).size for j in range(1, 9)], [2, 3, 5, 8, 13, 21, 34, 55])
        self.assertEqual(d.matrix(3, 2, "z", 0), ZERO)
        self.assertEqual(d.matrix(0, 1, "z", 0), [1, 1, 0, 1, 2])
        with self.assertRaises(ValueError):
            Codebook(d, 8).unrank(55)
        countdown = Returns.chain(4, 2, 2)
        self.assertEqual(countdown.meeting(), 1)
        self.assertEqual(countdown.samples(), (1,))

    def test_geometry_and_all_record_effects(self):
        self.assertEqual(extension(4, 7)["sites"], 512)
        got = study()
        check(got, parse((ROOT/"benchmarks/M53-return.json").read_bytes()))
        self.assertEqual(got["counts"]["nonzero"], 13080)
        self.assertEqual(got["counts"]["basis_pairs"], 135168)

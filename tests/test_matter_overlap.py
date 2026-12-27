"""Exact orbit closure and counterexamples outside the equal-length rule."""
from itertools import product
import unittest

from stlocal.chamber_field import Setting, apply, operator, prepare
from stlocal.chamber_law import instructions
from stlocal.evidence import canonical, parse
from stlocal.matter_mixer import overlap
from stlocal.matter_overlap import (SAVED, ZERO, act, analysis, compare, cycle, mode_columns,
                                    protocol, schedule, spikes, update, word_for)
from tools.check_overlap import verify


class MatterOrbit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = parse(SAVED.read_bytes())
        cls.example = cls.data["tables"]["1/off/none"]
        cls.words = [instructions(h) for h in range(2)]

    def test_supplement_regenerates_and_keeps_prior_digest(self):
        self.assertEqual(parse(canonical(analysis())), self.data)
        self.assertEqual(self.data["sample_checks"], 82944)
        self.assertTrue(self.data["arbitrary"] and self.data["spikes"])

    def test_independent_signed_group_calculation(self):
        checks = [verify(k, v) for k, v in self.data["tables"].items()]
        self.assertEqual([len(checks), max(x for x, _, _ in checks), sum(n for _, n, _ in checks)],
                         [72, 128, 57144])

    def test_stream_and_direct_amplitudes(self):
        for name, clock in product(("0/off/none", "1/keep/none", "3/erase/matter",
                                    "2/off/straight", "1/off/feedback"), ("z", "k1")):
            q, mark, cut = name.split("/")
            mode = Setting(int(q), mark, cut)
            full = [operator(self.words, mode, i) for i in range(2)]
            gates = schedule(full, mode, protocol()["limits"])
            for a, b in (("0000", "1001"), ("0010", "1000"), ("", ""),
                         ("10110100011101010", "11110111000100000")):
                left = right = prepare(clock)
                for x, y in zip(a, b, strict=True):
                    left = apply(full[int(x)], left)
                    right = apply(full[int(y)], right)
                self.assertEqual(compare(gates, iter(a), iter(b), clock), overlap(left, right))

    def test_why_the_domain_matters(self):
        full = operator(self.words, Setting(0), 0)
        initial = prepare("k1")
        # Different lengths leave a relative common evolution which cannot be cancelled.
        scaled = {v: (2*x, 2*y) for v, (x, y) in initial.items()}
        self.assertEqual(overlap(scaled, apply(full, initial)), (-1, -1, 2))
        for a, b, mode in (("0", "01", "z"), ("", "", "unknown"), ("x", "0", "z")):
            with self.assertRaises(ValueError):
                compare(self.example["gates"], a, b, mode)

    def test_generators_recur_without_erasing_relative_phase(self):
        gates = self.example["gates"]
        self.assertEqual(compare(gates, "0000", "1001", "k1"), (-1, 0, 1))
        self.assertEqual(compare(gates, "0000", "1001", "z"), (-1, 0, 2))
        self.assertEqual(word_for((2, 1, 1), 4), "0010010001")
        for item in gates:
            self.assertEqual(update(update(ZERO, item), item), ZERO)
        self.assertEqual(act((1, 1, 1), 1), (0, 3))
        periodic = spikes(gates)
        for clock, pairs in periodic.items():
            self.assertLessEqual({g for g, _ in pairs},
                                 {tuple(g) for g, _ in self.example["spectra"][clock]})

    def test_bounds_and_translation_failure(self):
        mode = Setting(1)
        fields = [operator(self.words, mode, i) for i in range(2)]
        with self.assertRaises(OverflowError):
            cycle(mode_columns(fields[0], 1), (2, 0, 0), 0)
        with self.assertRaises(OverflowError):
            schedule(fields, mode, {"per_mode": 256, "joint_period": 1})
        broken = list(fields[1])
        broken[4] = ()
        with self.assertRaises(ValueError):
            mode_columns(broken, 1)


if __name__ == "__main__":
    unittest.main()

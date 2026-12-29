"""Calibration checks independent of the continuous interval partition."""
from fractions import Fraction
from functools import lru_cache
from math import comb
from unittest import TestCase

from stlocal.evidence import parse
from stlocal.question_probe import interrogate
from stlocal.shot_game import SCALE, UNIT, Sampler, counts, mass, outcomes
from stlocal.shot_study import REPORT, load
from tools import check_shots


class Shots(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg, cls.observer = load()
        cls.report = parse(REPORT.read_bytes())

    def test_integer_and_open_endpoints(self):
        m = 27*SCALE//512
        row = [0, m, SCALE//2, SCALE//2+2*m, SCALE]
        cells = list(outcomes(row, 31, m))
        for n in [1, 2, 7, 16, 512, 912]:
            for k in range(n+1):
                alive = sum(1 << i for i, v in enumerate(row) if abs(v*n-k*SCALE) < m*n)
                selected = [mask for a, b, mask in cells if counts(a, b, n)[0] <= k <= counts(a, b, n)[1]]
                self.assertEqual(selected, [alive] if alive else [])

    def test_binomial_all_counts(self):
        for p in [0, 100, 1064, 8192, 15999, 17801, SCALE]:
            for n in [1, 3, 12, 17]:
                exact = [comb(n, k)*p**k*(SCALE-p)**(n-k) for k in range(n+1)]
                for j in range(n+1):
                    self.assertEqual(mass(p, n, 0, j), sum(exact[:j+1]))
                got = [k for k, _, _ in check_shots.weights(p, n)]
                want = [k for k, x in enumerate(exact) if x and 512*abs(k*SCALE-p*n) < n*SCALE*27]
                self.assertEqual(sorted(got), want)

    def test_direct_counts_on_a_known_label(self):
        obs, who, budget = self.observer, 37, 10

        def direct(n):
            @lru_cache(None)
            def exact(node, alive, step):
                if node.bit_count() == 1:
                    return Fraction(1)
                q = (obs.initial[step] if step < 3 else
                     obs.questions[obs.choices[budget]["actions"][f"{node:x}/{budget-step}"]])
                p = Fraction(obs.table[q][who])
                score = Fraction()
                for k in range(n+1):
                    f = Fraction(k, n)
                    if abs(f-p)*2 >= obs.gap:
                        continue
                    retained = sum(1 << i for i, ident in enumerate(obs.ids) if alive >> i & 1
                                   and 2*abs(f-Fraction(obs.table[q][ident])) < obs.gap)
                    child = next(z for z in obs.maximal(q, node) if retained & z == retained)
                    score += comb(n, k)*p**k*(1-p)**(n-k)*exact(child, retained, step+1)
                return score
            return exact(obs.full, obs.full, 0)

        game = Sampler(obs, budget)
        for n in [3, 16, 27]:
            val = direct(n)*UNIT
            a, b = game.bounds(obs.ids.index(who), n)
            self.assertLessEqual(a, val)
            self.assertLessEqual(val, b)

    def test_universal_minima_and_reversals(self):
        self.assertEqual(check_shots.verify(), {9: 912, 10: 921, 11: 927})
        for key, result in self.report["policies"].items():
            game = Sampler(self.observer, int(key))
            for row, offset in [("minimum", 0), ("next", 1)]:
                detail = result[row]
                n = result["minimum"]["n"]+offset
                a, b = game.bounds(self.observer.ids.index(detail["worst"]), n)
                self.assertEqual(a, detail["lower"])
                self.assertEqual(100*b < 99*UNIT, bool(offset))

    def test_sampled_transcript_is_reproducible(self):
        from stlocal.edition import spec
        from stlocal.question_study import frozen
        book = frozen(spec("M55"))
        data = interrogate(book, target=37, adaptive=9, samples=912, seed=17)
        self.assertEqual(data["simulation"]["copies"], 8208)
        self.assertIn("37", data["labels"])
        self.assertEqual(interrogate(book, replies=dict(data["transcript"]), adaptive=9)["labels"],
                         data["labels"])
        with self.assertRaises(ValueError):
            interrogate(book, target=37, samples=0, adaptive=9)

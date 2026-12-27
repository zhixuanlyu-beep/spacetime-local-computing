from itertools import product
import unittest

from stlocal.chamber_field import norm
from stlocal.evidence import parse, path_for
from stlocal.m19 import archive
from stlocal.matter_mixer import (POLICIES, forecast, measure, mix, observe, overlap,
                                 primitive, record, records, rotate, route)
from stlocal.mixer_probe import probe


class MaterialMixer(unittest.TestCase):
    def test_number_conservation_and_phase_sensitive_inverse(self):
        a = {0: (1, -2), 2: (1, 4), 67: (1, 3)}
        b = {0: (-1, 2), 1: (2, 4)}
        for q in range(4):
            left, right = mix(a, b, q)
            self.assertEqual(norm(left)+norm(right), 2*(norm(a)+norm(b)))
            self.assertEqual(mix(left, right, q, inverse=True), (a, b))
        with self.assertRaises(ArithmeticError):
            mix({0: (1, 1)}, {}, 0, inverse=True)
        with self.assertRaises(ValueError):
            mix(a, b, 4)

    def test_orientations_and_nonreal_coherence(self):
        x = {0: (1, 0), 1: (1, 0)}
        y = {0: (0, 1), 1: (1, 0)}
        gamma = overlap(x, y)
        self.assertEqual(gamma, (1, 1, 2))
        self.assertEqual(overlap(y, x), (1, -1, 2))
        for sign, phi, r in product((-1, 1), range(4), range(4)):
            self.assertEqual(measure(x, y, sign, phi, r), forecast(gamma, sign, True, phi, r))
        self.assertNotEqual(measure(x, y, 1, 1, 1), measure(x, y, -1, 1, 1))
        with self.assertRaises(ValueError):
            overlap({}, {})
        with self.assertRaises(ValueError):
            overlap(x, {0: (1, 0)})

    def test_labels_are_reversible_even_on_dirty_memory(self):
        for a, b in ((2, 3), (3, 2)):
            for origin, policy in product(range(5), POLICIES):
                ops = route(origin, a, b, policy)
                for edge, seed in product(range(5), range(32)):
                    tagged = record(edge, seed, ops)
                    self.assertEqual(record(edge, tagged, reversed(ops)), seed)
                if policy == "relay":
                    self.assertEqual(sum(step[0] == "swap" for step in ops),
                                     min(abs(origin-j) for j in (a, b)))
                    self.assertEqual(records(origin, a, b, policy)["tags"], (0, 0))
        with self.assertRaises(ValueError):
            route(0, 0, 4, "relay")
        with self.assertRaises(ValueError):
            route(1, 0, 1, "unknown")
        with self.assertRaises(ValueError):
            record(0, 1, (("discard", 0),))

    def test_visible_but_not_clean(self):
        table = {p: records(2, 2, 3, p) for p in POLICIES}
        self.assertFalse(table["local"]["clean"])
        self.assertEqual(table["local"]["tags"], (4, 4))
        a = {0: (2, 0)}
        data = observe(a, rotate(a, 2), 1, table)
        self.assertEqual(data["local"], data["none"])
        self.assertEqual(data["none"][1], (0, 1))
        self.assertEqual(data["relay"][3], (1, 1))
        self.assertEqual(set(data["keep"]), {(1, 2)})
        self.assertEqual(primitive(a, rotate(a, 1)), (((0, 1, 0),), ((0, 0, 1),)))

    def test_real_geometry_and_live_probe(self):
        res = probe()
        self.assertEqual(res["sample_words"], ["1000", "0010"])
        self.assertEqual(res["arrivals"], [3, 4])
        reading = res["mixer"]["left"]
        self.assertEqual(reading["none"], ["1/2", "3/4", "1/2", "1/4"])
        self.assertEqual(reading["relay"], reading["none"])
        self.assertEqual(reading["local"], ["1/2"]*4)
        self.assertEqual(probe(pair=1)["status"], "orthogonal fields")
        self.assertEqual(probe(pair=2)["status"], "not adjacent")
        self.assertEqual(probe(pair=8)["mixer"]["left"]["relay"][1], "1")
        self.assertFalse(probe(6, 7, 1365)["adjacent_pairs"])
        with self.assertRaises(ValueError):
            probe(word=512)
        with self.assertRaises(ValueError):
            probe(t=2)

    def test_inventory_and_classification(self):
        d = parse(path_for("M45").read_bytes())["result"]
        data = archive("M45-mixers.json.gz")
        self.assertEqual([len(data["cases"]), d["trials"]], [40, 5760])
        self.assertEqual(d["distinct_readouts"], len(data["readouts"]))
        for cohort, visible in (("prior", 413), ("new", 453)):
            sample = d["groups"][cohort]
            self.assertEqual(sample["intact"]["visible"], visible)
            self.assertEqual(sample["gates"]["never_adjacent"], 1)
            for field in ("all", "intact"):
                stats = sample[field]
                self.assertEqual(stats["cuts"], stats["adjacent"]+stats["blocked"])
                self.assertEqual(stats["adjacent"], stats["visible"]+stats["orthogonal"])
                self.assertEqual(stats["visible"], stats["partial"]+stats["perfect"])
                self.assertEqual(stats["visible"], stats["relay_only"]+stats["local_visible"])
        self.assertTrue(d["pass"])


if __name__ == "__main__":
    unittest.main()

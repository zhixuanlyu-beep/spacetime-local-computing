"""M66. Test the limits separately from the particular program language."""
import unittest

from stlocal.hint_certificates import extend
from stlocal.hint_probe import query
from stlocal.hint_solver import color, cover
from stlocal.m19 import archive
from stlocal.m66 import ARCHIVE
from stlocal.shared_access import observers, products, vector
from tools.check_advice import audit, catalogue


class Advice(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = archive(ARCHIVE)

    def test_two_different_kinds_of_failure(self):
        records = self.records["3"]
        branch = query(records, [9, 33, 57, 81])
        self.assertIsNone(branch["local_conflict"])
        self.assertEqual(branch["decision"]["flag"], ["IIIIZ", 1])
        self.assertEqual([x["word"][0] for x in branch["decision"]["children"]],
                         ["IZYYI", "IZXXI"])
        collision = query(records, [0, 1])
        self.assertEqual(collision["privileged_conflict"]["trace_product"], "1/2")
        self.assertEqual(collision["individually_hidden"], [])
        self.assertIsNone(collision["decision"])
        hidden = query(records, [11])
        self.assertEqual(hidden["individually_hidden"], [[0, 12]])
        self.assertIsNone(hidden["privileged_conflict"])
        with self.assertRaises(ValueError):
            query(records, [])

    def test_directed_overlap_and_last_fresh_bit(self):
        for u in range(4):
            stream = list(observers(4, u, 10))
            self.assertIn(("IZIIIZ", 0), stream[4]["words"])
            for m, record in enumerate(stream[:6], 1):
                for gap in range(1, 5):
                    a, b = record["pair"], stream[m+gap-1]["pair"]
                    self.assertEqual(products(a[1], b[0])[1], 1 << (2*m+2))
                    self.assertEqual(products(b[1], a[0])[1], 0)

    def test_missing_or_flipped_eigenword_is_detected(self):
        item = self.records["2"]["contexts"][3]
        self.assertEqual(item["m"], 4)
        row = list(observers(2, 1, 4))[-1]
        states = [{i: (a, b) for i, a, b in vector(v, 2)} for v in row["pair"]]
        data = {"flags": sorted(row["flags"]), "words": sorted(row["words"]), "m": 4}
        catalogue(data, states, 2)
        with self.assertRaises(ValueError):
            catalogue({**data, "words": data["words"][1:]}, states, 2)
        with self.assertRaises(ValueError):
            catalogue({**data, "words": [(p, f ^ 1) for p, f in data["words"]]}, states, 2)

    def test_not_every_pairwise_language_compatibility_extends(self):
        universe = [{"a", "b"}, {"a", "c"}, {"b", "c"}]
        self.assertEqual(cover(universe, budget=0)["bounds"], [1, 2])
        self.assertEqual(cover(universe)["bounds"], [2, 2])
        self.assertEqual(cover([])["tags"], [])
        with self.assertRaises(ValueError):
            cover([set()])

    def test_color_lower_bound_and_cutoff(self):
        edges = [(1 << ((i-1) % 5)) | (1 << ((i+1) % 5)) for i in range(5)]
        self.assertEqual(color(edges, budget=0)["bounds"], [2, 3])
        self.assertEqual(color(edges)["bounds"], [3, 3])
        self.assertEqual(extend(edges, [0, 1], 2)[0], "impossible")
        self.assertEqual(extend(edges, [0, 1], 3)[0], "feasible")
        self.assertEqual(color([])["bounds"], [0, 0])

    def test_independent_reconstruction(self):
        self.assertEqual(audit(), {"contexts": 672, "directed": 64512, "groups": 33619,
                                   "partitions": 388, "trees": 3045, "branched": 2896})

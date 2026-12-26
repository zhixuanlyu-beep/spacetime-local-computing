"""Two-cell projection, padding, and failed decode regression tests."""
import json
import unittest

from stlocal.continuation import check_first
from stlocal.edition import spec
from stlocal.interaction import G
from stlocal.logic import bit_rows
from stlocal.native_search import probe
from tools.check_priorities import check_service
from tools.check_support import columns, isolate, prediction, project, rename, triple, witnesses


class SupportTests(unittest.TestCase):
    def test_families(self):
        for n in (2, 3, 4, 5, 7):
            self.assertEqual(len(prediction(n, "wrapped", "IC-S")), n**3+n+2)
            self.assertEqual(prediction(n, "direct", "IC-P"), {0})
            direct = prediction(n, "direct", "IC-S")
            self.assertEqual(direct, prediction(n, "wrapped", "IC-P"))
            self.assertEqual(len(direct), n+2)
        self.assertNotIn(columns(4)[0] ^ columns(4)[1], prediction(4, "wrapped", "IC-S"))

    def test_terminals_and_distinct_selectors(self):
        pairs = list(witnesses(5, "wrapped", "IC-S", {}))
        self.assertEqual(len(pairs), 132)
        self.assertEqual({t for t, _ in pairs}, prediction(5, "wrapped", "IC-S"))
        self.assertEqual(len({tree for _, tree in pairs}), len(pairs))
        self.assertEqual(triple(6, [5, 1, 5]), [0, 1, 5])
        with self.assertRaises(ValueError):
            triple(6, [2, 3, 4, 5])

    def test_padding_keeps_relative_order_and_constants(self):
        tree = (G, 1, 2, (G, 0, 3, 6))
        narrow = rename(tree, {0: 0, 2: 1, 3: 2, 6: 4})
        inputs = tuple(bit_rows(6))
        limits = spec("M27")["limits"]
        for engine in ("IC-S", "IC-P"):
            small = probe(3, narrow, engine, "wrapped", tuple(bit_rows(4)), limits)
            large = probe(5, tree, engine, "wrapped", inputs, limits)
            reference = {narrow: small}
            self.assertEqual(project(5, tree, large, reference, inputs), 0)
            idle = isolate(engine[-1])
            for j in (5, 6):
                self.assertLessEqual(large[j][1], small[j][1]+2*idle["work"])
                self.assertLessEqual(large[j][2], small[j][2]+2*idle["space"])
            if engine == "IC-S":
                corrupt = large.copy()
                corrupt[3] = "X"+large[3][1:]
                with self.assertRaises(ArithmeticError):
                    project(5, tree, corrupt, reference, inputs)

    def test_unreadable_forward_has_no_inverse(self):
        tree = (G, 0, (G, 2, 2, 0), 1)
        item = check_first(2, "direct", "IC-P", tree, 0, spec("M35"), spec("M27")["limits"])
        tree, item = json.loads(json.dumps((tree, item)))
        self.assertTrue(item["cases"]["and"][0]["no_inverse"])
        self.assertEqual(check_service(2, "direct", "IC-P", tree, item), 56)
        item["cases"]["and"][0]["no_inverse"] = []
        with self.assertRaises(ValueError):
            check_service(2, "direct", "IC-P", tree, item)

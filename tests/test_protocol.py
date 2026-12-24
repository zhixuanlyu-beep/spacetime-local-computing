import math
import unittest

from stlocal.protocol import ROOT, protocol


class PreRegistration(unittest.TestCase):
    def test_domains(self):
        p = protocol()
        self.assertEqual(sum(p["discovery"]["contracts"].values()), 36)
        self.assertEqual(math.comb(p["rules"]["states"], 2), p["rules"]["swaps"])
        self.assertEqual(math.comb(sum(p["quantum"]["orders"]), 2), 15)
        self.assertEqual([2 ** (2 + 4 * (n - 1)) for n in p["chain_sizes"]], [64, 1024])
        self.assertEqual(len(p["ic"]["blobs"]), 3)
        for ref in ("main", "research"):
            self.assertRegex(p["ic"][ref], "^[0-9a-f]{40}$")

    def test_detached_view(self):
        p = protocol()
        p["limits"].clear()
        self.assertEqual(protocol()["limits"]["states"], 4096)
        self.assertTrue((ROOT / "docs/PROTOCOL.md").is_file())

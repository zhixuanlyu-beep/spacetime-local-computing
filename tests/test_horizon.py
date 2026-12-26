"""M25 shortest-length and synthesis checks independent of the offline page."""
from collections import Counter
import unittest

from stlocal.edition import spec
from stlocal.evidence import canonical, parse, path_for
from stlocal.horizon import extend, shortest
from stlocal.m19 import archive
from stlocal.m25 import render
from stlocal.paired import planes, valid_source
from tools.check_horizon import brute


class HorizonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = spec("M25")["search"]
        cls.doc = parse(path_for("M25").read_bytes())
        cls.data = cls.doc["result"]
        cls.extra = archive("M25-length.json.gz")

    def test_minimum_lengths_without_quotient(self):
        words, result = shortest(self.cfg)
        lengths, generated, live = brute()
        self.assertEqual(generated[4], 691200)
        self.assertEqual(live[4], 85248)
        self.assertEqual(lengths, {t: len(word) for t, word in words.items()})
        self.assertEqual(Counter(lengths.values()), {1: 12, 2: 59, 3: 128, 4: 57})
        self.assertEqual(result["stop"], "all")
        self.assertEqual(result["missing"], [])
        self.assertEqual(canonical({str(k): v for k, v in words.items()}),
                         canonical(self.extra["witnesses"]))
        self.assertFalse(result["layers"][-1]["traversed_layer"])

    def test_truncated_layers_reported(self):
        for cap in ("edge_cap", "state_cap"):
            found, result = shortest({**self.cfg, cap: 8})
            self.assertEqual(result["stop"], cap)
            self.assertTrue(result["missing"])
            self.assertEqual(set(result["missing"]), set(range(256))-found.keys())
        found, truncated = shortest({**self.cfg, "max_length": 3})
        self.assertEqual(truncated["stop"], "length")
        self.assertEqual(len(found), 199)
        self.assertEqual(truncated["missing"],
                         parse(path_for("M22").read_bytes())["result"]["widths"]["3"]["discovery"]["uncovered"])
        self.assertRaises(ValueError, extend, "unknown", 0, 1, 255)

    def test_physical_batches_and_inverse_control(self):
        old = parse(path_for("M22").read_bytes())["result"]
        trials = self.data["length"]["service"]
        self.assertFalse(trials["failures"])
        self.assertEqual(len(self.extra["service"]), 171)
        for engine, stats in trials["engines"].items():
            self.assertEqual((stats["batches"], stats["rows"]), (171, 4560))
            self.assertEqual(stats["wrong_order_failures"], 1252)
            self.assertGreater(stats["diagnostic_inverse_work"], 0)
            self.assertEqual(engine in ("IC-S", "IC-P", "reversible"), True)
        for width, tables in self.data["tables"].items():
            n = int(width)
            self.assertEqual(len(tables), 1 << (1 << n))
            for t, record in enumerate(tables):
                word = record["program"]
                self.assertTrue(valid_source(n, word))
                self.assertEqual(planes(n, word), t)
                self.assertEqual(record["rank"], old["widths"][width]["discovery"]["first"]["IC-S"][t])
                self.assertEqual(record["rank"] is None, len(word) == 4)
                for context, (s, p, g) in enumerate(record["service"]):
                    rows = 1 << (n+1+int(context > 0))
                    self.assertEqual(s[2], rows)
                    self.assertEqual(p[2], rows)
                    self.assertEqual(g[0], rows*g[2])

    def test_limits_and_transfer_controls(self):
        data = self.data
        self.assertEqual(data["pricing"]["passed"], [4, 2, 2, 2, 2, 0, 0])
        for k, case in data["pricing"]["series"].items():
            if k == "common_parts/31/packed":
                self.assertEqual([case[i][0][1]-case[i][0][0] for i in (1, 4)], [2012, 41])
        rows = data["transfer"]["cases"]
        self.assertEqual(len(rows), 64)
        self.assertEqual(sum(r[4]<r[3] for r in rows if r[0] == "formula"), 12)
        self.assertEqual(sum(r[4]!=r[3] for r in rows if r[0] != "formula"), 0)
        r = data["transfer"]["formula_payback"]
        self.assertEqual((r["external_proxy"]-r["fixed_gain"])//r["gain_per_call"]+1, 5299)

    def test_index_and_incident_totals(self):
        cuts, optical = self.data["cuts"], self.data["optics"]
        self.assertEqual(len(cuts["left"])*len(cuts["right"]), 20020)
        self.assertEqual(cuts["retained"], (cuts["family"]-1).bit_length())
        self.assertEqual(optical["two_ports"], {"original": 174, "expanded": 126})
        self.assertEqual(optical["record"]["dephased_return"], 1/1024)
        for key, sample in optical["samples"].items():
            bit, wire, q = map(int, key.split("/"))
            self.assertEqual(sample["first"], [4 if bit else 2, 2])
            self.assertEqual(sample["echo"]["coherent"], sample["echo"]["erase"])
            self.assertEqual(sample["echo"]["keep"]["return"], sample["echo"]["dephase"]["return"])
            self.assertEqual(sample["echo"]["coherent"]["visibility"], float(wire*(q % 2)))

    def test_publication_slot_and_embedded_json(self):
        html, = render(self.doc).values()
        self.assertNotIn(b"@@DATA@@", html)
        token = b'<script type="application/json" id="evidence">'
        self.assertEqual(html.count(token), 1)
        self.assertEqual(parse(html.split(token)[1].split(b"</script>")[0]), self.doc)
        escaped, = render({"untrusted": "</script>"}).values()
        self.assertIn(b"\\u003c/script>", escaped)

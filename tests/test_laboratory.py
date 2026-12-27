"""Offline fifth-campaign reader. Fast contract checks, including corrupted inputs."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from stlocal import batch, lab_circuit as lab, m44
from stlocal.edition import spec
from stlocal.evidence import canonical, parse, path_for
from stlocal.m19 import archive
from stlocal.protocol import ROOT


class Laboratory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = spec("M44")
        cls.doc = parse(path_for("M44").read_bytes())
        cls.book = cls.doc["result"]["book"]
        cls.audit = archive("M44-audit.json.gz")

    def test_inventory(self):
        self.assertEqual(batch.prerequisites("M44"), {f"M{i}" for i in range(1, 44)})
        self.assertEqual(self.doc["result"]["coverage"], {
            "chamber": 648, "marginals": 17280, "observers": 36, "programs": 23,
            "replays": 432, "orders": 18, "bills": 216})
        for key in ("checkpoints", "supplements", "registrations"):
            self.assertEqual(self.doc["result"][key], self.cfg[key])
        m44.registrations(self.cfg)
        self.assertEqual(sha256(canonical(self.audit)).hexdigest(),
                         self.doc["raw_sha256"]["M44-audit.json.gz"])
        self.assertEqual(len(self.audit["coherent"]), 1440)
        self.assertEqual(len(self.audit["controls"]), 36)

    def test_offline_and_safe_insertion(self):
        path = ROOT/"docs/laboratory.html"
        html = path.read_bytes()
        self.assertEqual(m44.render(self.doc), {path: html})
        marker = b'<script type="application/json" id="data">'
        self.assertEqual(html.count(marker), 1)
        self.assertEqual(parse(html.split(marker)[1].split(b"</script>")[0]), self.book)
        self.assertIn(b"default-src 'none'", html)
        self.assertTrue(html.endswith(b"</html>\n"))
        for forbidden in (b"@@DATA@@", b"<script src=", b"fetch(", b"XMLHttpRequest"):
            self.assertNotIn(forbidden, html)
        injected = {"result": {"book": "</script><img>"}}
        self.assertNotIn(b"</script><img>", m44.render(injected)[path])
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"stlocal").mkdir()
            with patch.object(m44, "ROOT", root):
                for count in (0, 2):
                    (root/"stlocal/laboratory.template.html").write_bytes(b"@@DATA@@"*count)
                    with self.assertRaises(ValueError):
                        m44.render(injected)

    def test_chord_variants_keep_full_joint_distribution(self):
        book = self.book["chamber"]

        def readings(key):
            return list(map(int, book["rows"][book["paths"][key]]))

        for trace in book["rows"]:
            self.assertEqual(len(trace), 72)
            for j in range(0, 72, 6):
                self.assertEqual(sum(map(int, trace[j+2:j+6])), 8)
        case = "first/k1/1/off/none"
        self.assertEqual(book["live"][case], [5, 437, 438])
        self.assertEqual(readings(case)[1::6], [int(ch)*8 for ch in "111110100110"])
        for key in book["paths"]:
            if key.startswith("coherent/"):
                a, b = (readings(key.replace("coherent", pos)) for pos in ("first", "other"))
                self.assertEqual([2*x for x in readings(key)],
                                 [x+y for x, y in zip(a, b, strict=True)])
            if "/erase/" in key:
                self.assertEqual(readings(key), readings(key.replace("/erase/", "/off/")))
        for p in ([1, 3], [-1, 8], [1, 0], [9, 8]):
            with self.assertRaises(ValueError):
                m44.eighths({"values": [[p, [0, 1], [[1, 4]]*4]]}, 1)
        with self.assertRaises(ValueError):
            m44.eighths({"values": [[[0, 1], [0, 1], [[1, 8]]*4]]}, 1)

    def test_full_circuit_payload_and_controls(self):
        source = archive("M42-switches.json.gz")
        observed, samples = lab.observers(source, parse(path_for("M42").read_bytes())["result"],
                                          self.cfg["observer"])
        self.assertEqual(observed, self.book["circuit"])
        self.assertEqual(samples, self.audit["controls"])
        key = "z/01/keep/none/joint"
        self.assertEqual(samples[key]["1000"], [[16, 0, 0, 0], [0, 8, 8, 0], [4]*4, [4]*4, [2, 2, 6, 6]])
        self.assertTrue(observed["cases"][key]["oversize"])
        self.assertEqual(sum(row["oversize"] for row in observed["cases"].values()), 4)
        self.assertEqual(sum(row["parts"]["readout"] for row in observed["cases"].values()), 33504)
        for name, program in source["programs"].items():
            gates = lab.moves(observed["programs"][name])
            decoded = [["CX", a, z] if b == 255 else ["CCX", a, b, z] for a, b, z in gates]
            self.assertEqual(decoded, program["word"])

    def test_corrupt_circuits(self):
        for g in (["CX", 1, 1], ["CX", 1, 3], ["CCX", 0, -1, 2], ["CCX", 0, 1], ["X", 0]):
            with self.assertRaises(ValueError):
                lab.encode_word({"width": 3, "word": [g]})
        with self.assertRaises(ValueError):
            lab.moves("AQI=")
        with self.assertRaises(ValueError):
            lab.probabilities([1, 0, 2, 0], "g", 8)
        with self.assertRaises(ValueError):
            lab.probabilities([0]*4, "p", 8)
        desc = self.book["circuit"]["cases"]["z/01/keep/none/joint"]
        action = [[(i, 1) for i in range(len(desc["state"]))]]*2
        with self.assertRaises(ValueError):
            lab.replay("bad/joint", desc, [(0, 255, 1)], action, lambda _: [1, 0, 0, 0], "1", 0)

    def test_failed_first_cannot_be_replaced(self):
        rows = [[7, "", 0, "", "", [j], [2]] for j in (2, 1)]
        services = {"1": {"failed": ["or_last"]}, "2": {"failed": []}}
        self.assertEqual(m44.prefix(rows, services, [1, 2]), ([0, 4, 7], {7: [1, 1, False]}))
        self.assertEqual(m44.prefix(rows, services, [2, 1]), ([0, 3, 7], {7: [1, 2, True]}))
        row = self.audit["prefix"]["wrapped/IC-S/ports"]
        self.assertEqual(row["fixed/64"], [64, 196352, 59, 59])
        self.assertEqual(row["work/64"][::3], [62, 58])
        self.assertEqual(row["end/all"][2:], [70, 70])

    def test_costs_cover_both_scopes_and_real_forward_hits(self):
        rows = self.book["reuse"]
        self.assertEqual(len(rows), 216)
        self.assertEqual(rows["formula/unseen/62/1/learned/ready"][:2], [97013, 67264])
        self.assertEqual(rows["formula/unseen/62/1/learned/paid"][:2], [457553, 69440])
        self.assertEqual(len({k for k in rows if "/unseen/" in k and k.endswith("/1/learned/ready")}), 9)
        for key, item in rows.items():
            self.assertEqual(item[0], sum(item[10:14]))
            self.assertEqual(item[-1], item[5] > 0 and item[0] < item[4])
            self.assertEqual(item[-1], self.audit["invoices"][key][-1])
        with self.assertRaises(ValueError):
            m44.service_cost({"events": {"retain": 2}, "service": 1, "parent": 0, "base": 1})


if __name__ == "__main__":
    unittest.main()

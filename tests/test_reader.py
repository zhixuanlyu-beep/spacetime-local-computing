import gzip
import io
from contextlib import redirect_stderr, redirect_stdout
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from stlocal.edition import spec
from stlocal.evidence import canonical, parse, path_for
from stlocal.lab import clocks, main, synthesize
from stlocal.m19 import checkpoint, render
from stlocal.protocol import ROOT


class LabTests(unittest.TestCase):
    def test_parity_and_dirty_target(self):
        for target in (0, 1):
            row = synthesize(3, 0x96, "111", target)
            self.assertEqual(row["chosen"], "anf")
            self.assertEqual(row["verified"]["anf"]["gates"], 3)
            self.assertTrue(all(v["trials"] == 16 for v in row["verified"].values()))
            sample = row["sample"]
            self.assertEqual(sample["function"], 1)
            self.assertEqual(sample["input_frame"], sample["restored_frame"])
            self.assertEqual(sample["output_frame"], (1, 1, 1, 1 ^ target))

    def test_constant_empty_and_big_table(self):
        self.assertEqual(synthesize(1, 0)["program"], [])
        row = synthesize(7, 1 << 127, "1111111")
        self.assertEqual(row["sample"]["output_frame"][-1], 1)
        self.assertEqual(row["compile"]["orders"], 5040)
        self.assertEqual(row["verified"]["best_order"]["trials"], 256)

    def test_dictionary_hit_and_miss(self):
        for truth, found in ((0xa8ffffa8, True), (0, False)):
            row = synthesize(5, truth, include_dictionary=True)
            summary = row["dictionary"]
            self.assertEqual(summary["candidates"], 12960)
            self.assertEqual(summary["matches"] > 0, found)
            self.assertEqual(summary["first"] is not None, found)
            self.assertEqual("dictionary" in row["verified"], found)
            self.assertIn("anf", row["verified"])

    def test_reject_bad_lab_input(self):
        for args in [(0, 0), (8, 0), (True, 1), (1, 4), (2, -1), (3, 0, "12a"),
                     (2, 0, "1"), (2, 0, "00", 2), (4, 0, None, 0, True)]:
            with self.assertRaises(ValueError):
                synthesize(*args)
        for local, phase in (("0004", 0), ("000", 2), ("0000", 1)):
            with self.assertRaises(ValueError):
                clocks(local, False, phase, True, False)
        for args in (["synth", "3", "0x100"], ["clock", "--phase", "1"]):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as failed:
                main(args)
            self.assertEqual(failed.exception.code, 2)

    def test_cli_json(self):
        out = io.StringIO()
        with redirect_stdout(out):
            main(["synth", "3", "0150", "--target", "1", "--input", "111"])
        self.assertEqual(parse(out.getvalue())["table_hex"], "96")
        out = io.StringIO()
        with redirect_stdout(out):
            main(["clock", "--gray", "--phase", "pi", "--disconnect", "--right-first"])
        data = parse(out.getvalue())
        self.assertEqual(data["result"]["ticks"], [[4, 2], [4, 2]])
        self.assertTrue(data["exact_recovery"])


class ReaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document = parse(path_for("M19").read_bytes())
        cls.data = cls.document["result"]

    def test_publication_is_bound_and_offline(self):
        path = ROOT / "docs/explorer.html"
        page = path.read_bytes()
        self.assertEqual(render(self.document)[path], page)
        prefix = b'<script type="application/json" id="data">'
        self.assertEqual(page.count(prefix), 1)
        self.assertEqual(parse(page.split(prefix)[1].split(b"</script>")[0]), self.document)
        for forbidden in (b"@@DATA@@", b"<script src=", b"fetch(", b"XMLHttpRequest"):
            self.assertNotIn(forbidden, page)
        self.assertIn(b"default-src 'none'", page)
        injected = render({"value": "</script><script>1</script>"})[path]
        self.assertNotIn(b"</script><script>1", injected)
        self.assertEqual(self.data["sources"], spec("M19")["checkpoints"])

    def test_altered_source_and_sidecar(self):
        entry = self.data["sources"]["M18"]
        with self.assertRaises(ValueError):
            checkpoint("M18", dict(entry, sha256="0"*64))
        with TemporaryDirectory() as directory:
            copy = Path(directory) / "M18.json"
            copy.write_bytes(path_for("M18").read_bytes())
            (copy.parent / "M18-causal.json.gz").write_bytes(gzip.compress(b"[]"))
            with patch("stlocal.m19.path_for", return_value=copy), self.assertRaises(ValueError):
                checkpoint("M18", entry)

    def test_all_deployments_and_placement_reversal(self):
        table = self.data["series"]
        self.assertEqual(len(table), 30)
        for methods in table.values():
            self.assertEqual(set(methods), {"parts", "fused", "portfolio"})
            self.assertTrue(all(len(v) == 7 for v in methods.values()))
        rows = table["shared/256/31"]
        differences = [min(a[0], b[0])-parts[0] for parts, a, b in
                       zip(rows["parts"], rows["fused"], rows["portfolio"], strict=True)]
        self.assertEqual(differences[:5], [15637, -31970, 15637, 15637, -31970])
        self.assertEqual(differences[5], 13400)

    def test_every_exposure_and_signal(self):
        scenes = self.data["exposures"]
        self.assertEqual(len(scenes), 16)
        for p, phase, link, right in product((0, 1), (0, 2), (0, 1), (0, 1)):
            audit = clocks("00"+str(p)+"0", True, phase, bool(link), bool(right))
            obj = scenes[f"{p}/{phase}/{link}/{right}"]
            self.assertEqual(obj["ports"], [audit["result"][k+"_port"] for k in ("first", "second")])
            for k, frames in enumerate(obj["trace"]):
                self.assertEqual(frames[0][:4], [None, 0, 0, 0])
                self.assertEqual(frames[-1][1:4], [*audit["result"]["ticks"][k], 2])
                self.assertEqual([f[0] for f in frames[1:]], list(audit["fired_positions"][k]))
                self.assertTrue(all(len(f[4]) == 4 and len(f[7]) == 3 for f in frames))

    def test_disjoint_models_keep_their_controls(self):
        self.assertEqual(len(self.data["synthesis"]), 75)
        self.assertEqual(sum("dictionary" in x["m"] for x in self.data["synthesis"].values()), 45)
        self.assertEqual(len(self.data["observers"]), 180)
        self.assertEqual(len(self.data["graph_probe"]), 12)
        self.assertEqual(self.data["observers"]["equal/move/1/2"][:4], [0, 0, 1, 1])
        self.assertEqual(self.data["observers"]["equal/overbook/1/2"][-1], "occupied")
        self.assertEqual(self.data["optics"]["1/3"]["eigen"]["reading"]["probabilities"], [0, .5, 1, .5])
        self.assertFalse(self.data["bad_tag"]["tags_only_inverse"])
        self.assertEqual(canonical(self.data["overview"]["builds"]["whole_wins"]), b"13")

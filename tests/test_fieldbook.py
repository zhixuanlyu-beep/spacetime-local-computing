"""M31 publication, audit failures and host-only dependency scheduling."""
from concurrent.futures import Future
from contextlib import redirect_stdout
import gzip
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from stlocal import batch, m31
from stlocal.edition import spec
from stlocal.evidence import STAGES, canonical, parse, path_for
from stlocal.protocol import ROOT
from tools import check_forced


def read(name):
    blob = (ROOT / "benchmarks" / name).read_bytes()
    return parse(gzip.decompress(blob) if name.endswith(".gz") else blob)


class FieldbookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = parse(path_for("M31").read_bytes())
        cls.book = cls.doc["result"]["book"]
        cls.cfg = spec("M31")

    def test_reconstruct_all_views_and_audit_without_running_selectors(self):
        sources = {key: m31.checkpoint(key, self.cfg["checkpoints"][key])
                   for key in ("M26", "M27", "M28")}
        reader, audit = m31.build_reader(sources, read("M27-selectors.json"),
                                         read("M27-selectors.json.gz"), read("M28-packing.json"))
        self.assertEqual(reader, self.book)
        name = "M31-audit.json.gz"
        raw = gzip.decompress((ROOT/"results"/name).read_bytes())
        self.assertEqual(sha256(raw).hexdigest(), self.doc["raw_sha256"][name])
        self.assertEqual(raw, canonical(audit))
        self.assertEqual(len(audit["ring"]), 2688)
        self.assertEqual(audit["native"]["3/wrapped"]["130"], [17, 5, 5, 32, 32])
        self.assertEqual(audit["native"]["3/wrapped"]["9155"], [75, 32, 5, 140, 140])

    def test_digest_fence(self):
        self.assertEqual(self.doc["result"]["coverage"],
                         dict(rings=2688, clocks=960, origins=20020, deployment=108, native=4))
        for key in ("checkpoints", "supplements"):
            self.assertEqual(self.doc["result"][key], self.cfg[key])
        for name, digest in self.cfg["supplements"].items():
            self.assertEqual(sha256(canonical(read(name))).hexdigest(), digest)
        with self.assertRaises(ValueError):
            m31.checkpoint("M30", self.cfg["checkpoints"]["M29"])

    def test_embedded_book_is_offline_and_cannot_close_the_script(self):
        path = ROOT/"docs/fieldbook.html"
        html = path.read_bytes()
        self.assertEqual(m31.render(self.doc), {path: html})
        marker = b'<script type="application/json" id="data">'
        self.assertEqual(html.count(marker), 1)
        self.assertEqual(parse(html.split(marker)[1].split(b"</script>")[0]), self.book)
        self.assertTrue(html.endswith(b"</html>\n"))
        self.assertIn(b"default-src 'none'", html)
        for forbidden in (b"@@DATA@@", b"<script src=", b"fetch(", b"XMLHttpRequest"):
            self.assertNotIn(forbidden, html)
        payload = {"result": {"book": "</script><script>inject()"}}
        self.assertNotIn(b"</script><script>inject()", m31.render(payload)[path])
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"stlocal").mkdir()
            with patch.object(m31, "ROOT", root):
                for n in (0, 2):
                    (root/"stlocal/fieldbook.template.html").write_bytes(b"@@DATA@@"*n)
                    with self.assertRaises(ValueError):
                        m31.render(payload)

    def test_rings_keep_both_priorities_and_partial_attempts(self):
        pairs = [pair for panel in self.book["ring"].values() for pair in panel]
        self.assertEqual(sum("!" in a for a, b in pairs), 142)
        self.assertTrue(all(("!" in a) == ("!" in b) for a, b in pairs))
        self.assertEqual(sum("!" in a and a != b for a, b in pairs), 121)
        # Retrospective diagnostic. Once there is no reverse edge left,
        # the attempted return has exactly one source until the rejection.
        for radius, panel in self.book["ring"].items():
            r = int(radius)
            path = [*range(1, r+1), *range(-r, -1)]
            forced = "".join(chr(65+x+r) for x in path) + "!" + chr(65+r-1)
            for a, b in panel:
                if "!" in a:
                    self.assertEqual([a.split(".")[-1], b.split(".")[-1]], [forced, forced])
        pair = self.book["ring"]["3"][8+5]
        self.assertNotEqual(*pair)
        for code in pair:
            self.assertEqual([len(seg.split("!")[0]) for seg in code.split(".")], [11, 7, 5])
            self.assertTrue(code.endswith("!C"))

    def test_post_hoc_unique_source_and_rejected_step(self):
        rows = m31.archive("M30-rings.json.gz")
        checked = check_forced.inspect(rows)
        self.assertEqual(sum(t["attempts"] for t in checked.values()), 302)
        self.assertEqual(sum(t["different_earlier"] for t in checked.values()), 257)
        self.assertEqual(sum(t["forced_events"] for t in checked.values()), 3894)
        case = next(r for r in rows["exhaustive"] if r["measured"]["status"] == "cycle")
        case["measured"]["returns"][-1]["rejected"][1] = 1
        with self.assertRaisesRegex(ValueError, "recorded refusal"):
            check_forced.inspect(rows)

    def test_all_phase_cases_conserve_probability_and_exhibit_aliasing(self):
        panels = self.book["clock"]
        self.assertEqual(len(panels), 240)
        for row in panels.values():
            self.assertEqual(len(row["joint"]), 4)
            for joint in row["joint"]:
                self.assertEqual(sum(joint), 4)
                self.assertTrue(all(0 <= x <= 4 for x in joint))
        self.assertEqual(panels["6/1/connected"]["joint"][0], [0, 0, 4, 0])
        self.assertEqual(panels["12/1/connected"]["ticks"][0], [24, 12])
        self.assertEqual(panels["12/2/connected"]["ticks"][0], [12, 12])
        self.assertEqual(panels["12/1/connected"]["joint"], panels["12/2/connected"]["joint"])
        self.assertEqual(panels["6/1/cut_clock"]["ticks"], panels["6/1/connected"]["ticks"])
        self.assertNotEqual(panels["6/1/cut_clock"]["joint"], panels["6/1/connected"]["joint"])

    def test_witnesses_and_record_widths(self):
        src = self.book["observer"]
        words = [a | (b << 14) for a in src["left"] for b in src["right"]]
        self.assertEqual(len(set(words)), 20020)
        sites = (*range(-16, -2), *range(2, 8))
        for view, rows in src["views"].items():
            for r, row in enumerate(rows):
                self.assertEqual(row["bits"], (row["largest"]-1).bit_length())
                if row["witness"]:
                    a, b = row["witness"]
                    self.assertNotEqual(words[a], words[b])
                    for j, x in enumerate(sites):
                        if abs(x) <= r+(view == "incident"):
                            self.assertFalse((words[a]^words[b]) & (1 << j))
        self.assertEqual(src["echo"]["raw"]["bit"], [29, 50])
        self.assertEqual(src["echo"]["ranked"]["bit"], [1, 2])
        self.assertEqual(src["plans"]["split"]["gates"], 21518)

    def test_service_failures_are_signed_and_missing_entries_are_distinct(self):
        data = self.book["native"]
        negative = [x for p in data.values() for col in p["rank"] for x in col if x < 0]
        self.assertEqual(len(negative), 5)
        self.assertEqual([c[12] for c in data["2/direct"]["rank"]], [6, -1720, 0, 0, 0])
        self.assertEqual([c[202] for c in data["3/wrapped"]["rank"]], [9791, 1663, 0, 13, 13])
        sample = [(None,), (0,), (1,), (0,)]
        passed = {"served": [0], "rejected": {"1": True}}
        self.assertEqual(m31.ranks(sample, passed, 3), [2, -3, 0])
        with self.assertRaises(ValueError):
            m31.ranks(sample, {"served": [0], "rejected": {}}, 3)
        with self.assertRaises(ValueError):
            m31.ranks(sample, {"served": [0, 1], "rejected": {"1": True}}, 3)

    def test_deployment_decision_needs_real_learned_hits(self):
        costs = self.book["fees"]
        self.assertEqual(costs["formula/unseen/31/1/all"], [80821, 69664, 62704, 80403, 0, False, 80755])
        self.assertEqual(len(costs), 108)
        for work, _, whole, alt, hits, passes, ban in costs.values():
            self.assertEqual(passes, bool(hits) and work < min(whole, alt, ban))
        self.assertTrue(all(not t[5] for t in costs.values()))
        altered = parse(path_for("M26").read_bytes())["result"]
        group = altered["cohorts"]["formula"]["outcomes"]["unseen"]
        group["budgets"]["31"]["prices"]["1"]["all"]["passes"] = True
        with self.assertRaises(ValueError):
            m31.fees(altered)


class BatchTests(unittest.TestCase):
    def test_process_pool_respects_selected_dependencies(self):
        seen = []

        def submit(fn, mode, stage):
            self.assertEqual(mode, "run")
            self.assertTrue(batch.prerequisites(stage) <= set(seen))
            self.assertNotIn(stage, seen)
            seen.append(stage)
            f = Future()
            f.set_result(stage)
            return f

        with patch.object(batch, "ProcessPoolExecutor") as executor, redirect_stdout(StringIO()):
            executor.return_value.__enter__.return_value.submit.side_effect = submit
            batch.batch("run", STAGES[::-1], 3)
            self.assertEqual(executor.call_args.kwargs["max_workers"], 3)
        self.assertCountEqual(seen, STAGES)
        # A synthesis must follow its own sources. Later campaigns can
        # introduce other stages whose completion is independent of it.
        for end in (31, 44):
            position = seen.index(f"M{end}")
            self.assertTrue({f"M{i}" for i in range(1, end)} <= set(seen[:position]))

    def test_invalid_batch_and_worker_failures(self):
        for args in (("verify", ["bad"], 1), ("verify", ["M1"], True),
                     ("verify", STAGES, -1), ("read", STAGES, 3)):
            with self.assertRaises(ValueError):
                batch.batch(*args)
        with patch.object(batch, "ProcessPoolExecutor") as executor, redirect_stdout(StringIO()):
            failure = Future()
            failure.set_exception(ValueError("worker error"))
            executor.return_value.__enter__.return_value.submit.return_value = failure
            with self.assertRaisesRegex(ValueError, "worker error"):
                batch.batch("verify", ["M2", "M3"], 2)
            with patch.dict(batch.REQUIRES, {2: (3,), 3: (2,)}):
                with self.assertRaisesRegex(ValueError, "cyclic"):
                    batch.batch("run", ["M2", "M3"], 2)

    def test_default_order_and_duplicates_preserved(self):
        for workers in (1, 4):
            with patch.object(batch, "verify") as verify, redirect_stdout(StringIO()):
                batch.batch("verify", ["M2", "M1", "M2"], workers)
            self.assertEqual([c.args for c in verify.call_args_list], [("M2",), ("M1",), ("M2",)])

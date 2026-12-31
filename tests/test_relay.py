"""M65. Recompute cross-links, paid intervals and negative cases in a clean checkout."""
from copy import deepcopy
import unittest

from stlocal.batch import prerequisites
from stlocal.evidence import parse, path_for, publications
from stlocal.m19 import archive
from stlocal.m65 import ARCHIVE
from stlocal.protocol import ROOT
from stlocal.relay_records import pulse, stream
from stlocal.relay_service import path_cost, service
from tools.check_eighth import audit


class Relay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = archive(ARCHIVE)
        cls.book = data["book"]
        cls.audit = data["audit"]
        cls.doc = parse(path_for("M65").read_bytes())

    def test_sealed_archives_and_page(self):
        self.assertEqual(prerequisites("M65"), {f"M{i}" for i in range(1, 65)})
        self.assertEqual(audit(), dict(frozen=42, events=7016, pulses=3840, writes=2592, rows=57600,
                                       windows=30240, streams=504, fringes=576, choices=5760, delivered=688))
        path = ROOT/"docs/relay.html"
        source = path.read_bytes()
        self.assertEqual(publications("M65", self.doc), {path: source})
        with self.assertRaises(ValueError):
            publications("M65", self.doc, {ARCHIVE: b'{"book": {}}'})
        for forbidden in (b"@@DATA@@", b"fetch(", b"https://", b"http://", b"localStorage", b"eval("):
            self.assertNotIn(forbidden, source)

    def test_one_step_and_long_term_are_distinct(self):
        def fast(word, n):
            case = self.book["stream"]["rise/"+word]["series"][0]
            return case["log"][case["stops"][n]][7]

        self.assertEqual([fast(word, 4) for word in ("011", "110")], [4, 5])
        self.assertEqual([fast(word, 56) for word in ("011", "110", "101")], [63, 63, 72])
        pulses = self.book["pulse"]["0"]
        self.assertEqual([s.count("1") for s in pulses["moved"]], [84, 78])
        self.assertEqual(pulses["response"]["k1/1"]["normal"], [2, 1])
        self.assertEqual(pulses["response"]["k1/1"]["tag"], [1, 1])

    def test_reject_corrupted_handoff(self):
        src = archive("M59-streams.json.gz")
        _, _, turns = stream(src, parse(path_for("M59").read_bytes())["result"])
        raw = archive("M60-common.json.gz")
        report = parse(path_for("M60").read_bytes())["result"]
        turns[0, "101"][0] = "0"*9
        with self.assertRaises(ValueError):
            pulse(raw, report, turns)
        broken = deepcopy(self.book["consumer"]["terms"]["nested"])
        self.assertEqual(broken, [0, [4, 2, 5], 5])
        item = archive("M62-demand.json.gz")["IC-P"]["services"]["14"]["nested"]
        self.assertEqual(service(broken, 204, item), 0xF0F0)
        item["trials"][4][0][2] += 1
        with self.assertRaises(ValueError):
            service(broken, 204, item)

    def test_paid_reset_and_window_count(self):
        matrix = {str(p): [[(j-i)*2+(j-i)**2 for j in range(i+1, 21)] for i in range(20)]
                  for p in (0, 1)}
        self.assertEqual(path_cost(matrix), (107, 420))
        matrix["0"][0].pop()
        with self.assertRaises(ArithmeticError):
            path_cost(matrix)
        item = self.book["switching"]["cases"]["first/uniform/124/single/rapid"]
        self.assertEqual(item["prices"]["switch"][0]-item["prices"]["one"][0], 46542)
        self.assertEqual(item["oracle"], 210041)

    def test_invisibility_and_disturbance(self):
        self.assertEqual(self.audit["observer"]["cross_reads"], 204)
        self.assertEqual(self.audit["decoder"]["counts"]["delivered"], 688)
        cases = self.book["decoder"]["tasks"]
        for item in cases.values():
            local = item["select"]["local"]
            self.assertEqual(local["access"] == "identical", item["next"] == [0, 2])
            for a, row in enumerate(item["fringe"]):
                self.assertEqual(row["none"], row["erased"])
                self.assertEqual(row["none"][3], 2*a)
                self.assertEqual(row["retained"], [1]*4)
        self.assertIs(cases["1/3/6"]["select"]["local"]["4"][1], False)
        self.assertIsNone(cases["2/1/6"]["select"]["local"]["exact"][1])

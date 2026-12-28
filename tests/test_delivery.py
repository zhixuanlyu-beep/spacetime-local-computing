"""M49 first witnesses, dirty consumers, local identities and paired invoices."""
import json
import unittest

from stlocal.delivery_capture import first
from stlocal.delivery_chain import Accumulator, ChainIC
from stlocal.delivery_cost import afford, charges, meter
from stlocal.delivery_domain import select_rank, selector_program
from stlocal.delivery_probe import probe, replay
from stlocal.delivery_trials import desired, inputs, successor
from stlocal.edition import spec
from stlocal.frame_cost import oracle
from stlocal.frame_rules import check_case, contract, rooted, tables, work
from stlocal.interaction import G
from stlocal.m49 import archive
from stlocal.protocol import ROOT
from tools.check_delivery_pair import report


class TestDelivery(unittest.TestCase):
    def test_repeat_cannot_replace_first(self):
        data = {"1": {"observation": [9]}, "2": {"observation": [None]},
                "3": {"observation": [9]}}
        self.assertEqual(first([2, 3, 1], data), {"9": [2, 3]})
        subject = archive()["selectors/wrapped/IC-S"]
        self.assertEqual(subject["orders"]["ports"]["first"][str(0xa088)], [223, 533])
        self.assertLess(select_rank((0, 1, (2, 3, 3)), 4), select_rank((0, 1, (2, 4, 5)), 4))
        invalid = {"rows": {"1": {"observation": [None, "X", 1, "X", "X", [1, 1, 1], [1, 1, 1]]}}}
        with self.assertRaisesRegex(ValueError, "wrong discovery rank"):
            charges(invalid, {"first": {"0": [1, 1]}, "ids": [1]}, {})

    def test_no_partial_credit(self):
        rows = [{"probe": {"work": 0}},
                {"probe": {"work": 5}, "validation": {"work": 11}, "service": {"work": 7}},
                {"probe": {"work": 2}}]
        curve = meter(rows, "service")
        self.assertEqual(curve, [0, 0, 23, 25])
        for cap, phase, paid in ((1, "probe", 1), (7, "validation", 2), (16, "service", 0)):
            receipt = afford(rows, curve, cap, "service")
            self.assertEqual(receipt["count"], 1)
            self.assertEqual((receipt["blocked"]["phase"], receipt["blocked"]["paid_in_phase"]),
                             (phase, paid))
            self.assertEqual(receipt["partial"]+receipt["spent"], cap)
        self.assertEqual(afford(rows, curve, 23, "service")["count"], 2)
        self.assertTrue(afford(rows, curve, 26, "service")["censored"])
        with self.assertRaises(ValueError):
            afford(rows, curve, -1, "service")

    def test_dynamic_tape(self):
        context = successor(spec("M49"))
        seen = list(inputs(context["streams"]))
        self.assertEqual(len(set(seen)), 32)
        for x in seen:
            final = desired(0xa088, x)
            self.assertEqual(x, desired(0xa088, final, True))
        # A repeated forward pass happens to work on this first example.
        # Keep an explicit witness that detects a missing inverse as well.
        self.assertTrue(all(desired(0xa088, desired(0xa088, x)) == x for x in seen))
        self.assertEqual(sum(desired(0xf0cc, desired(0xf0cc, x)) != x for x in seen), 8)
        program = selector_program(4, ((0, 1, 2), 3, 4))
        machine = Accumulator(program, 4)
        for x in seen[::7]:
            start = machine.load(x)
            end, go, _ = machine.run(start, "fifo")
            initial, back, _ = machine.run(end, "lifo", True)
            self.assertEqual(machine.outputs(end), desired(0xa088, x))
            self.assertEqual(initial, start)
            self.assertEqual(len(go), len(back))
        for tape in ([], [16], [1]*17):
            with self.assertRaises(ValueError):
                replay("selectors/wrapped/reversible", program, 0xa088, tape, 0)

    def test_replay_and_counterexample(self):
        for engine in ("IC-S", "IC-P", "reversible"):
            test = probe("selectors/wrapped/"+engine)
            self.assertEqual((test["rank"], test["id"]), (223, 533))
            self.assertTrue(all(r["restored"] and r["forward_ok"] for r in test["orders"].values()))
        r = probe("raw/direct/IC-S", tail=4550, tape=(0,), seed=1)
        self.assertEqual(r["expected"], (0, 0, 1))
        self.assertTrue(r["isolated"])
        for run in r["orders"].values():
            self.assertEqual(run["final_state"], (0, 0, 0))
            self.assertFalse(run["restored"])
        with self.assertRaises(ValueError):
            ChainIC(4, 7, "S", "direct", 1)

    def test_frames(self):
        laws = work(tables(100000))
        for rep, surcharge, saving in (("S", 9088, 1008), ("P", 15424, 1440)):
            f, p, v, s = oracle(laws[rep])(((0, 1, 2), 3, 4))
            self.assertEqual((f, v-4*p, v-s), (0xa088, surcharge, saving))
        with self.assertRaisesRegex(ArithmeticError, "component"):
            rooted(((G,), (-1, 2, 1)))
        with self.assertRaisesRegex(ArithmeticError, "bare cycle"):
            contract(((G, G), (3, 5, 4, 0, 2, 1)), (0, 1))
        with self.assertRaisesRegex(ValueError, "frame state limit"):
            check_case("P", "select", (0, 1, 1), 1)

    def test_matched_archive(self):
        got = report()
        self.assertEqual(got, json.loads((ROOT / "benchmarks/M49-cross.json").read_bytes()))
        self.assertEqual(sum(x["checked"] for x in got["interfaces"].values()), 2740)
        self.assertEqual(got["timed_points"], 54)

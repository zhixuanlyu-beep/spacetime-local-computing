from dataclasses import replace
from itertools import product
import unittest

from stlocal.causal_clock import background
from stlocal.coherent import apply, audit, norm2
from stlocal.cut_memory import Boundary, Window
from stlocal.cut_unitary import BASIS, SOURCE, columns, diagnostics, fixed_reference, motion, validate
from stlocal.evidence import parse, path_for
from stlocal.lab import echo_case
from stlocal.m19 import archive
from stlocal.m23 import prelim
from stlocal.m24 import archived_failures, gold, repeated, retry_input
from stlocal.quantum_graph import Images, Wide, compile_cut, undo


class QuantumGraphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = Window(2)
        cls.seed = background(20, (0, 0, 1, 0), (0, 2, 2))
        cls.circuit = compile_cut(cls.seed, cls.w, guard=True)

    def test_both_port_images_recover_without_graph_index(self):
        c = self.circuit
        self.assertTrue(c.first.travel.end.active)
        self.assertEqual(c.first.report()["ticks"], [4, 2])
        for signal in (0, 1):
            end = c.continuations[signal].travel.end
            self.assertEqual(end.active, not signal)
            self.assertEqual(sum(a[1] == "d" for a, _ in end.edges()), 2*(1-signal))
            restored, middle, _, _ = undo(end, self.w, c.register, signal)
            self.assertEqual(restored, self.seed)
            self.assertEqual(middle, c.first.travel.end)
            self.assertRaises(ValueError, undo, end, self.w, 1 << 10, signal)
        self.assertEqual(c.first.travel.gray_sizes, (2, 3))
        self.assertNotEqual(c.first.travel.order, c.first.travel.alternate)

    def test_definite_and_coherent_cases(self):
        for wire, q in product((True, False), range(4)):
            direct, reverse = self.circuit.layouts(wire)
            d = diagnostics(direct, reverse, q)
            if q % 2:
                self.assertEqual(d["first_port"], [.5, .5])
                self.assertEqual(d["first_visibility_squared"], 1.)
            else:
                gold(self.seed, self.circuit, wire, q)
                self.assertEqual(d["first_visibility_squared"], 0.)
            sweep = d["echo"]
            if wire and q % 2:
                self.assertEqual(sweep["coherent"]["return"], (1., .5, 0., .5))
                self.assertEqual(sweep["dephase"]["return"], (.5,)*4)
                self.assertEqual(sweep["keep"]["return"], (.5,)*4)
                self.assertEqual(sweep["keep"]["joint_blank"], (.25,)*4)
                self.assertEqual(sweep["erase"], sweep["coherent"])
            else:
                for value in sweep.values():
                    self.assertEqual(value["return"], (1.,)*4)
        self.assertEqual(repeated(self.circuit, 1), {"scheduler_pairs": 4, "once": 1., "added": 16.})

    def test_arbitrary_dirty_tags_join_without_path_measurement(self):
        direct, reverse = self.circuit.layouts(True)
        source = {(15, 8, 1): 1, (1, 7, 0): 1j, (5, 12, 1): -2, (4, 3, 1): -1j}
        for flag in (True, False):
            fw = columns(direct, 1, flag)
            inv = columns(reverse, 1, flag, True)
            out = apply(fw, source)
            self.assertEqual(norm2(out), 16*norm2(source))
            self.assertEqual(apply(inv, out), {ket: 16*v for ket, v in source.items()})
            self.assertEqual(len(fw), 512)
        self.assertEqual(norm2(apply(columns(direct, 1), SOURCE)), 256)

    def test_malformed_operator_and_record_loss_detected(self):
        a, b = self.circuit.layouts(True)
        self.assertRaises(ValueError, validate, a, replace(b, second=b.second[:1]))
        self.assertRaises(ValueError, validate, a, replace(b, first=(0,)*16))
        self.assertRaises(ValueError, motion, (-1,))
        f = dict(columns(a, 1))
        g = columns(b, 1, False, True)
        f[0, 0, 0] = {}
        self.assertRaises(ValueError, audit, f, g, BASIS, 4)
        f[0, 0, 0] = {(19, 0, 0): 1}
        self.assertRaises(ValueError, audit, f, g, BASIS, 4)
        images = Images()
        images.insert(self.seed, self.circuit)
        other = prelim(self.seed, self.w, 1)
        different = compile_cut(other, self.w)
        self.assertNotEqual(self.circuit.register, different.register)
        self.assertRaises(ValueError, images.insert, self.seed, self.circuit)
        self.assertRaisesRegex(ValueError, "collided", images.insert, other,
                               replace(different, register=self.circuit.register))
        self.assertEqual(images.check()["inputs"], 1)
        images.insert(other, different)
        self.assertEqual(images.check()["inputs"], 2)

    def test_physical_image_inventory(self):
        doc = parse(path_for("M24").read_bytes())["result"]
        data = archive("M24-images.json.gz")["primary"]
        self.assertEqual(doc["primary"]["dimension_per_control"], 1 << 20)
        self.assertEqual(doc["primary"]["m18_exact"], 8192)
        self.assertEqual(len(data["graphs"]), 25)
        for signal in range(2):
            labels = [(e["graph_ids"][signal], e["record"]) for e in data["rows"]]
            self.assertEqual(len(set(labels)), 2048)
            self.assertEqual(len({g for g, _ in labels}), (17, 8)[signal])
            for g, _ in labels:
                self.assertIn(g, range(len(data["graphs"])))
        for echo, expected in (("size_echo", 2), ("record_echo", 1024)):
            r = doc["primary"][echo]
            self.assertEqual(r["dephased_return"], 1/expected)
            self.assertEqual(r["phase_on_odd"], [1., .5, 0., .5])

    def test_all_two_port_incidents_accounted_for(self):
        failures = {(g, i): row for g, i, row in archived_failures()}
        results = archive("M24-images.json.gz")["incidents"]
        self.assertEqual(len(results), 300)
        self.assertEqual(set(failures), {(r["group"], r["index"]) for r in results})
        large = []
        for record in results:
            trials = record["trials"]
            self.assertEqual(trials[-1]["status"], "complete")
            self.assertEqual(len(trials[-1]["paths"]), 3)
            if len(trials) == 2:
                self.assertEqual(trials[0]["status"], "escape")
                self.assertEqual([r["bits"] for r in trials], [8, 20])
                large.append(record)
        self.assertEqual(len(large), 126)
        item = large[0]
        group = item["group"]
        start, window = retry_input(group, failures[group, item["index"]])
        self.assertRaises(Boundary, compile_cut, start, window)
        bigger = Wide(1, "full")
        self.assertEqual(bigger.k, window.k)
        compiled = compile_cut(start, bigger, guard=True)
        self.assertEqual(diagnostics(*compiled.layouts(True), item["phase"])["active"], [.5, .5])

    def test_clock_label_reference_and_live_command(self):
        self.assertEqual(fixed_reference(), 1280)
        obj = echo_case("0010", True, 1, 3, 0, True, True)
        self.assertEqual([b["probability"] for b in obj["branches"]], [.5, .5])
        self.assertEqual(obj["diagnostics"]["echo"]["coherent"]["visibility"], 1.)
        self.assertEqual(echo_case("0000", False, 2, 0, 1, False)["diagnostics"]["active"], [1., 0.])
        for args in (("001", True, 2, 0, 1, True), ("0010", False, 1, 16, 1, False)):
            self.assertRaises(ValueError, echo_case, *args)

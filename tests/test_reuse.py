from dataclasses import replace
from itertools import product
from unittest import TestCase

from stlocal.components import assemble, Builder, load_library, reference
from stlocal.evidence import parse, path_for
from stlocal.logic import Gate
from stlocal.net import Cutoff
from stlocal.resident import Resident


class Reuse(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.library = load_library()

    def test_immutable_evidence(self):
        self.assertEqual(len(self.library), 34)
        archive = parse(path_for("M2").read_bytes())
        archive["result"]["catalog"]["copy_B"]["selected"]["scope"] = "all-contexts"
        with self.assertRaises(ValueError):
            load_library(archive)
        with self.assertRaises(TypeError):
            self.library["copy_A"] = None
        self.assertNotIn("erase_A", self.library)

    def test_typed_wiring(self):
        b = Builder(2, self.library)
        with self.assertRaises(ValueError):
            b.add("copy_B", 0, 1)
        tag, value = b.add("unary_AB_2", 0)
        for f in (lambda: b.add("copy_A", value), lambda: b.finish(tag),
                  lambda: b.add("copy_B", value, tag), lambda: b.add("binary_08", 1, 1)):
            with self.assertRaises(ValueError):
                f()

    def test_stream_schedules(self):
        for task in ("shared_and", "pair_and", "full_adder"):
            program = assemble(task, self.library)
            machine = Resident(program, 8)
            xs = tuple(product((0, 1), repeat=3))[::-1]
            start = machine.load(xs)
            first = None
            for policy in ("fifo", "lifo", "seed17"):
                end, fw, audit = machine.run(start, policy)
                self.assertEqual(end, first or end)
                first = end
                self.assertEqual(audit["clean_returns"], program.scratch * 8)
                self.assertEqual(machine.outputs(end), tuple(reference(task, x) for x in xs))
                self.assertEqual(machine.run(end, "seed17", True)[0], start)
                self.assertEqual(machine.replay(end, fw[::-1], True), start)
                self.assertEqual(len(fw), len(set(fw)))
                self.assertTrue(all(n <= len(fw) for n in audit["readout"]))

    def test_detect_dirty_workspace_and_false_events(self):
        p = assemble("full_adder", self.library)
        bad = replace(p, gates=p.gates + (Gate("X", (p.inputs,)),))
        machine = Resident(bad, 2)
        start = machine.load(((0, 0, 0), (0, 1, 1)))
        with self.assertRaisesRegex(ValueError, "dirty"):
            machine.run(start, "fifo")
        with self.assertRaises(Cutoff):
            machine.run(start, "fifo", limit=1)
        with self.assertRaises(ValueError):
            machine.replay(start, [(1, 0)])
        with self.assertRaises(ValueError):
            machine.replay(start, [])
        wrong = replace(start, cursor=(False,) + start.cursor[1:])
        for fn in (lambda: machine.run(start, "fifo", limit=True),
                   lambda: machine.run(start, "fifo", inverse=0),
                   lambda: machine.run(wrong, "fifo")):
            with self.assertRaises(ValueError):
                fn()

from collections import Counter
from hashlib import sha256
import gzip
import unittest

from stlocal.chamber import Ring
from stlocal.chamber_field import Setting
from stlocal.coherent_pulse import general_step, step
from stlocal.evidence import check, parse
from stlocal.issuer_checks import POLICIES, inspect, issue, kind
from stlocal.issuer_probe import probe
from stlocal.issuer_study import PROTOCOL, REPORT, RAW, trial
from stlocal.local_issuer import Issuer, Tokens
from stlocal.m19 import archive
from stlocal.protocol import ROOT
from stlocal.pulse_checks import collision, grams, prefix_pair
from stlocal.pulse_ideals import explore
from stlocal.pulse_order import SHARED, inverse_order, precedence, stream_order
from stlocal.pulse_runs import fringes, superpose


class PulseTests(unittest.TestCase):
    def test_naive_wait_merges_inputs(self):
        bad = collision()
        self.assertEqual(bad["black"], [25, 26])
        self.assertEqual(bad["norm_squared_plus_minus"]["naive"], [2, 0])
        self.assertEqual(bad["norm_squared_plus_minus"]["two_way"], [1, 1])

    def test_indefinite_switch_really_waits(self):
        r = Ring(2, 2)
        mode = Setting(0)
        start = r.entrance(2, (0,))
        first, d = step(r, {start: superpose("z")}, (r.a.fast, SHARED), 0, mode, expect=1)
        self.assertEqual((len(first), d), (2, 1))
        a = (r.a.middle, 1)
        b = (r.a.middle, 0)
        left, _ = step(r, first, a, 0, mode, expect=1)
        right, _ = step(r, first, b, 0, mode, expect=1)
        self.assertEqual(len(first.keys() & left.keys()), 1)
        self.assertEqual(step(r, left, b, 0, mode), step(r, right, a, 0, mode))
        self.assertEqual(step(r, left, a, 0, mode, expect=-1)[0], first)
        with self.assertRaises(ValueError):
            step(r, first, (r.slow[-1], 0), 0, mode)

    def test_shared_h_with_an_off_schedule_wait(self):
        r = Ring(2, 2)
        mode, pulse = Setting(0), (r.a.fast, SHARED)
        wait, fire = r.entrance(0, (0,)), r.entrance(2, (0,))
        state = {(wait, 0): (1, 0, 0, 0), (fire, 0): (0, 0, 1, 0)}
        out, n = general_step(r, state, 0, pulse, 0, mode)
        self.assertEqual((len(out), n, out[wait, 0]), (3, 1, (2, 0, 0, 0)))
        self.assertEqual([v for (c, _), v in out.items() if c != wait], [(0, 0, 0, 1)]*2)
        self.assertEqual(general_step(r, out, n, pulse, 0, mode), (state, 0))
        with self.assertRaisesRegex(ValueError, "basis columns"):
            step(r, {wait: {0: (1, 0)}, fire: {0: (0, 1)}}, pulse, 0, mode)

    def test_full_coherent_composition_without_common_scaling(self):
        r = Ring(3, 4)
        mode = Setting(3)
        initial = {(r.entrance(w, (w % 2, 0, 1)), v): (v+1, w, -1, v % 2)
                   for w in (0, 4, 14, 23) for v in range(32)}
        state, n = initial, 0
        path, undo, _ = stream_order(r, r.entrance(0), 1, 2, False)
        # Different entrances need not admit this same order. Use the
        # reverse pulse list here, not an independent topological sort.
        for x, _, sel in path+path[::-1]:
            state, n = general_step(r, state, n, (x, sel), 1, mode)
        self.assertEqual((state, n), (initial, 0))
        self.assertNotEqual(path[::-1], undo)

    def test_prefix_grams_and_record(self):
        self.assertEqual(len(grams()), 304)
        with self.assertRaises(ValueError):
            prefix_pair(Setting(3), 0, (6, 7))
        trace = fringes()["0"]
        self.assertEqual(trace["off"], trace["erase"])
        self.assertEqual([v[0] for v in trace["off"]], [32, 16, 0, 16])
        self.assertEqual([v[0] for v in trace["keep"]], [16]*4)


class IssuerTests(unittest.TestCase):
    def test_smallest_ideals(self):
        r = Ring(2, 2)
        init = r.entrance(0)
        a = explore(r, init, 0, 500)
        b = inspect(r, init, 0, 500)
        self.assertEqual((a["ideals"], a["unequal"], a["halves"]), (142, 91, 35))
        self.assertEqual((b["ideals"], b["arcs"]), (142, a["arcs"]))
        self.assertEqual((a["single"], a["orders"]), ([121933, 16387], 52159968))
        with self.assertRaises(OverflowError):
            inspect(r, init, 0, 20)

    def test_prefix_must_be_closed(self):
        r = Ring(2, 2)
        before = precedence(r, r.entrance(0), 1)
        with self.assertRaises(ValueError):
            inverse_order(before, {(0, 1, SHARED)})

    def test_one_counter_and_initial_token_word(self):
        for s, t, w, b in ((2, 2, 3, 0), (3, 5, 21, 1), (5, 7, 0, 1)):
            r = Ring(s, t)
            init, machine = r.entrance(w), Issuer(r, b)
            for policy in POLICIES:
                path, undo, frames = issue(machine, init, 4, policy)
                seen = Counter()
                for e, token in zip(path, frames, strict=True):
                    seen[kind(e)] += 1
                    self.assertEqual(machine.recover(init, token, seen[0, SHARED]), seen)
                self.assertEqual(set(path), set(undo))
                self.assertEqual(machine.width, r.n+7)
            with self.assertRaises(ValueError):
                machine.recover(init, Tokens(0, (0, 2, 6)), 0)
            with self.assertRaises(ValueError):
                machine.recover(init, Tokens(1 << machine.width, (0, 0, 0)), 1)

    def test_boundary_ambiguity(self):
        r = Ring(2, 2)
        initial, machine = r.entrance(0), Issuer(r, 0)
        tokens = machine.entrance(initial)
        recovered = [machine.recover(initial, tokens, k) for k in (0, 1, 2)]
        self.assertEqual([sum(c.values()) for c in recovered], [0, 23, 46])

    def test_invocation_orders(self):
        args = (5, 6, 0, 1, "z", 1, 12)
        a, b = [probe(*args, p, None) for p in ("first", "defer")]
        self.assertEqual((a["work"], b["work"]), (498, 502))
        self.assertNotEqual(a["end"], b["end"])
        self.assertEqual(a["arrivals"], b["arrivals"])
        self.assertEqual(a["path1_probabilities"], b["path1_probabilities"])
        self.assertEqual(a["actual_waits"], 120)

    def test_supplement_bound_to_source_and_primary(self):
        self.assertEqual(sha256((ROOT/"experiments/m46_local.json").read_bytes()).hexdigest(), PROTOCOL)
        registered = parse(REPORT.read_bytes())
        raw = gzip.decompress(RAW.read_bytes())
        self.assertEqual(registered["raw_sha256"], sha256(raw).hexdigest())
        self.assertEqual(registered["protocol"], PROTOCOL)
        old = archive("M46-pulses.json.gz")["streams"]
        prep = [("k1", 0), ("z", 1)]
        ref = {f"{c}/{q}": old[f"5/6/0/1/{c}/{q}"] for c, q in prep}
        result = trial(Ring(5, 6), 0, 1, 12, prep, ref)
        check(result, parse(raw)["larger"]["5/6/0/1"])

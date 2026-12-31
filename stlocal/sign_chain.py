"""M70. Retained signs, consecutive consumers and actual-output return."""
from collections import Counter
import sys

from .delivery_chain import Accumulator
from .delivery_trials import gate_pair, ic_pair
from .evidence import check
from .interaction import D, E, G
from .logic import bits_of
from .native import NativeIC, leaves
from .native_search import POLICIES
from .resident import Resident
from .scope_service import connect, service
from .sign_material import ordered

TESTS = ("tap", "right", "chain")


class SignTape(Accumulator):
    """Retain the same y,z cells through three incoming 4-bit addresses."""
    def __init__(self, core):
        Resident.__init__(self, connect(core, "tap").program, 3)
        self.size = self.program.scratch+4*self.count+2


class SignIC(NativeIC):
    """Literal wires from each core/consumer pair into the next pair."""
    def __init__(self, tree, rep, inverse=False):
        self.rep = rep
        self.outputs = 14
        self.kinds = [-1]*self.outputs
        self.wires = [-1]*(3*self.outputs)
        self.inputs = []
        tape = [[self.literal(None) for _ in range(4)] for _ in range(3)]
        y, z = self.literal(None), self.literal(None)
        exports = [None]*3
        uses = Counter(leaves(tree))
        for t in (range(2, -1, -1) if inverse else range(3)):
            banks = [self.fan(p, 1+uses[i]) for i, p in enumerate(tape[t])]
            exports[t] = [bank.popleft() for bank in banks]
            banks.append(self.fan(y, uses[4]+int(inverse)))

            def emit(node):
                if node is None:
                    return self.cell(E)
                if type(node) is int:
                    return banks[node].popleft() if node < 5 else self.literal(node-5)
                kind, port, left, right = node
                if kind not in (G, D) or port not in range(3):
                    raise ValueError("invalid native cell")
                p = self.cell(kind)
                a, b = (p+i for i in range(3) if i != port)
                self.link(a, emit(left))
                self.link(b, emit(right))
                return p+port

            result = emit(tree)
            if inverse:
                # Undo z with the actual incoming y' before removing f.
                y, control = result, banks[4].popleft()
            else:
                y, control = self.fan(result, 2)
            z = self.xor(z, control)
            if any(banks):
                raise ValueError("unconsumed wire")
        links = [v for group in exports for v in group]+[y, z]
        for i, p in enumerate(links):
            self.decode(p, 3*i+1)
        self.validate()


def encode(row):
    if row is None or isinstance(row, str):
        return row
    return sum(v << (len(row)-i-1) for i, v in enumerate(row))


def tape_input(x, y, z):
    return (0,)*4+bits_of(x, 4)*2+(y, z)


def chain(engine, core, truth, limits):
    if engine == "reversible":
        machine = SignTape(core)
        pair = gate_pair
        space = machine.resources()
        if space["data_bits"]+space["cursor_bits"] > limits["service_space"]:
            raise ArithmeticError("tape space")
    else:
        machine = tuple(SignIC(core, engine[-1], inv) for inv in (False, True))
        pair = ic_pair
        space = {"initial": [len(q.kinds)-q.outputs for q in machine]}
    bill, trials, cost, bad, first = Counter(), [], [], 0, None
    for i in range(32):
        x, y = divmod(i, 2)
        group = []
        for z in range(2):
            row = tape_input(x, y, z)
            u, v = y, z
            for addr in (0, x, x):
                u ^= truth >> addr & 1
                v ^= u
            want = row[:-2]+(u, v)
            for d, other in zip(POLICIES, POLICIES[::-1], strict=True):
                a, b = bill["forward"], bill["reverse"]
                actual, back = pair(machine, row, d, other, limits, bill)
                if (actual, back) != (want, row):
                    bad |= 1 << i
                    if first is None:
                        first = {"input": encode(row), "expected": encode(want), "policy": d,
                                 "actual": encode(actual), "recovered": encode(back)}
                group.append([encode(actual), encode(back), bill["forward"]-a, bill["reverse"]-b])
        trials.append(group)
        cost.append(sum(f+r for _, _, f, r in group))
    if pair is ic_pair:
        space["peak"] = [bill["forward_peak"], bill["reverse_peak"]]
    check(sum(cost), bill["forward"]+bill["reverse"])
    return {"trials": trials, "cost": cost, "bad": bad, "space": space, "first": first}


def physical(cfg, solo):
    records, summary = {}, {}
    for engine, suite in solo["engines"].items():
        total, group = Counter(), []
        for form, rec in zip(ordered(cfg), suite, strict=True):
            core, truth = form.lower(engine), rec["solo"]["truth"]
            check(truth, form.truth())
            tests = {name: service(engine, core, truth, name, cfg["limits"])
                     for name in TESTS[:2]}
            tests["chain"] = chain(engine, core, truth, cfg["limits"])
            group.append(tests)
            total["solo"] += 1
            total["passed_all"] += int(not any(v["bad"] for v in tests.values()))
            for name, v in tests.items():
                total[name] += int(not v["bad"])
                total[name+"_bad_rows"] += v["bad"].bit_count()
                for rows in v["trials"]:
                    for out, back, f, r in rows:
                        total["forward_calls"] += 1
                        total["return_calls"] += int(back is not None)
                        total["undecoded"] += int(isinstance(out, str))
                        total["work"] += f+r
        records[engine], summary[engine] = group, dict(total)
        print("M70", engine, dict(total), file=sys.stderr, flush=True)
    return records, summary


def coherent_program(form, signs):
    """One schedule for the whole superposition, with a CZ at the ready port.

    Compute and reverse on each orthogonal x. A and its hidden partners are
    spectators except for the intervening diagonal CZ_{source,Y}.
    """
    machine = connect(form.program(), "tap")
    common = None
    eigen = {}
    for x in sorted(signs):
        start = machine.load((bits_of(x, 4),))
        final, fw, _ = machine.run(start, "fifo")
        y, z = machine.outputs(final)[0]
        # With source bit a=0 the factor is +1. With a=1 it is (-1)^Y.
        eigen[x] = y
        back, rev, _ = machine.run(final, "lifo", True)
        if start != back or (y, z) != (signs[x],)*2:
            raise ArithmeticError("coherent port uncomputation")
        if common is None:
            common = [fw, rev]
        if common != [fw, rev]:
            raise ArithmeticError("a quantum branch controlled the schedule")
    return eigen, common

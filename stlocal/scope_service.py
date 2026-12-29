"""M56. Fresh connected IC networks and resident reversible consumers."""
from collections import Counter
from functools import lru_cache

from .components import Program
from .delivery_trials import ic_run
from .interaction import E, G, D
from .logic import Gate, bits_of
from .native import NativeIC, leaves
from .native_search import POLICIES
from .net import Cutoff
from .resident import Resident, State


class ServiceIC(NativeIC):
    """Decode the value only after the registered consumer has been connected."""

    def __init__(self, tree, rep, name, inverse=False, dual=False, *, consumer=None):
        self.rep = rep
        self.outputs = 6
        self.kinds = [-1]*self.outputs
        self.wires = [-1]*(3*self.outputs)
        self.inputs = []
        data = [self.literal(None) for _ in range(6)]
        uses = Counter(leaves(tree))
        reads = (Counter({"tap": (), "left": (0,), "right": (0,), "choose": (1, 3)}[name])
                 if consumer is None else consumer.reads)
        banks = [self.fan(data[i], 1+uses[i]+reads[i]) for i in range(4)]
        exports = [b.popleft() for b in banks]
        banks.append(self.fan(data[4], uses[4]+int(inverse)))

        def emit(expr):
            if expr is None:
                return self.cell(E)
            if type(expr) is int:
                return banks[expr].popleft() if expr < 5 else self.literal(expr-5)
            kind, port, left, right = expr
            if kind not in (G, D) or port not in range(3):
                raise ValueError("invalid native connector")
            c = self.cell(kind)
            first, second = (c+i for i in range(3) if i != port)
            self.link(first, emit(left))
            self.link(second, emit(right))
            return c+port

        y = emit(tree)
        if inverse:
            control = banks[4].popleft()
        else:
            y, control = self.fan(y, 2)
        if consumer is not None:
            if dual:
                raise ValueError("specify the complete consumer at once")
            term = consumer.emit(self, banks, control)
        elif dual:
            if name not in ("left", "right"):
                raise ValueError("no dual wiring for this consumer")
            source = banks[0].popleft()
            if name == "left":
                source = self.mux(source, self.literal(0), self.literal(1))
            term = self.mux(control, source, self.literal(0))
        elif name == "tap":
            term = control
        elif name == "left":
            term = self.mux(banks[0].popleft(), self.literal(0), control)
        elif name == "right":
            term = self.mux(banks[0].popleft(), control, self.literal(0))
        else:
            term = self.mux(control, banks[1].popleft(), banks[3].popleft())
        z = self.xor(data[5], term)
        if any(banks):
            raise ValueError("unconsumed wire")
        for i, end in enumerate([*exports, y, z]):
            self.decode(end, 3*i+1)
        self.validate()


def connect(core, name, dual=False):
    y, z = core.width-1, core.width
    controlled = Gate("CCX", (0, y, z))
    tails = {"tap": (Gate("CX", (y, z)),),
             "left": (Gate("CX", (y, z)), controlled),
             "right": (controlled,),
             "choose": (Gate("CX", (3, z)), Gate("CCX", (y, 1, z)), Gate("CCX", (y, 3, z)))}
    if dual:
        controlled = Gate("CCX", (y, 0, z))
        tails = {"left": (controlled, Gate("CX", (y, z))), "right": (controlled,)}
    return Resident(Program(4, core.scratch, 2, core.gates+tails[name], ()), 1)


def expected(truth, name, row):
    x, y, z = row[:4], row[4], row[5]
    address = sum(b << (3-j) for j, b in enumerate(x))
    new = y ^ (truth >> address & 1)
    effect = {"tap": new, "left": new if x[0] == 0 else 0, "right": new if x[0] else 0,
              "choose": x[1] if new else x[3]}[name]
    return x+(new, z ^ effect)


@lru_cache(None)
def code(data):
    return data if isinstance(data, str) or data is None else sum(b << (5-i) for i, b in enumerate(data))


def gates(machine, row, direction, other, limits):
    size = machine.program.scratch
    start = State((0,)*size+row, (0,)*machine.program.width)
    end, events, _ = machine.run(start, direction, limit=limits["service_work"])
    back, undo, _ = machine.run(end, other, True, limit=limits["service_work"])
    if back != start or any(end.data[:size]):
        raise ArithmeticError("dirty gate recovery")
    return [code(end.data[size:]), code(back.data[size:]), len(events), len(undo)]


def interaction(machines, row, direction, other, limits, bill):
    # Keep real output, including on a wrong answer. An undecodable terminal
    # state has no start for the fresh, functionally inverse IC program.
    a, b = machines
    fw, rev = bill["forward"], bill["reverse"]
    out = ic_run(a, row, direction, limits, bill, "forward")
    back = None if isinstance(out, str) else ic_run(b, out, other, limits, bill, "reverse")
    return [code(out), code(back), bill["forward"]-fw, bill["reverse"]-rev]


def service(engine, candidate, truth, name, limits, *, dual=False):
    machine = (connect(candidate, name, dual) if engine == "reversible" else
               tuple(ServiceIC(candidate, engine[-1], name, inv, dual) for inv in (False, True)))
    return exercise(machine, lambda row: expected(truth, name, row), limits)


def exercise(machine, target, limits):
    """Exercise all 32 groups with both z values, schedules and actual-output returns."""
    resident = isinstance(machine, Resident)
    bill = Counter()
    if resident:
        space = machine.resources()
        if space["data_bits"]+space["cursor_bits"] > limits["service_space"]:
            raise Cutoff("resident service space")
    else:
        space = {"initial": [len(net.kinds)-net.outputs for net in machine]}
    trials, work, bad, first = [], [], 0, None
    for i in range(32):
        group = []
        for z in (0, 1):
            slot = (i << 1)+z
            row = bits_of(slot, 6)
            goal = code(target(row))
            for direction, other in zip(POLICIES, POLICIES[::-1], strict=True):
                if resident:
                    observed = gates(machine, row, direction, other, limits)
                else:
                    observed = interaction(machine, row, direction, other, limits, bill)
                if observed[:2] != [goal, slot]:
                    bad |= 1 << i
                    if first is None:
                        first = {"input": slot, "policy": direction, "expected": goal,
                                 "actual": observed[0], "recovered": observed[1]}
                group.append(observed)
        trials.append(group)
        work.append(sum(fwd+rev for _, _, fwd, rev in group))
    if not resident:
        space["peak"] = [bill["forward_peak"], bill["reverse_peak"]]
        if sum(work) != bill["forward"]+bill["reverse"]:
            raise ArithmeticError("missed IC charges")
    return {"trials": trials, "cost": work, "bad": bad, "space": space, "first": first}

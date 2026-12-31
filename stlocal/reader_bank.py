"""M67. Compile a promised decision tree into a reversible read/use/return path.

Logical port numbers are R (newest first), D, a hole for B, c, z, then the
work bits. The hole makes projection from archived M66 vectors explicit.
No station gate can touch B. The dispatch tape contains classical bits.
"""
from dataclasses import dataclass
from functools import cache
import gzip
from hashlib import sha256

from .edition import spec
from .evidence import canonical, check, parse
from .logic import Gate
from .net import Net
from .protocol import ROOT
from .readout_gates import INVERSE, compile_word

LIBRARY = "1b5d71633b079a5505c7715deeca1eff1437c8cd2360c482d3e39a83d01bd6f8"
PERIOD = 24


def library():
    data = (ROOT/"experiments/m67_bank.json").read_bytes()
    check(sha256(data).hexdigest(), LIBRARY)
    return parse(data)


def primary():
    cfg = spec("M67")
    data = gzip.decompress((ROOT/"results/M66-advice.json.gz").read_bytes())
    check(sha256(data).hexdigest(), cfg["primary"])
    return parse(data)


def adjoint(body):
    return tuple((INVERSE[g], *ports) for g, *ports in reversed(body))


def parity(code, r, target):
    word, flip = code
    if len(word) != r+2 or word[:2] not in ("II", "IZ"):
        raise ValueError("requires only D in Z and the available R ports")
    # Discard the M64 successor, relocate only the output, preserve its order.
    return tuple((g, *(target if i == r+2 else i for i in ports))
                 for g, *ports in compile_word(word, flip)[:-1])


def compute(tree, r, y):
    if "word" in tree:
        return parity(tree["word"], r, y)
    flag, tmp = y+1, y+2
    start = parity(tree["flag"], r, flag)
    body = start
    if len(tree["children"]) != 2:
        raise ValueError("expected a binary decision")
    for side, child in enumerate(tree["children"]):
        sub = compute(child, r, tmp)
        neg = () if side else (("X", flag),)
        body += sub+neg+(("CCX", flag, tmp, y),)+neg+adjoint(sub)
    return body+adjoint(start)


def compile_tree(tree, r):
    c, z, y = r+2, r+3, r+4
    read = compute(tree, r, y)
    body = read+(("CCX", y, c, z),)+adjoint(read)
    if any(r+1 in g[1:] or len(g) > 4 for g in body):
        raise ArithmeticError("unavailable port")
    return body


@cache
def orders(body):
    """Data dependencies alone also permit schedules other than serial order."""
    gates = tuple(Gate(g if g in ("CX", "CCX") else "X", tuple(p)) for g, *p in body)
    net = Net(max(max(g.ports) for g in gates)+1, gates)
    rest = net.load((0,)*net.width)
    result = []
    for first, second in (("fifo", "lifo"), ("lifo", "fifo")):
        step = net.run(rest, first)
        back = net.run(step.final, second, backward=True)
        if back.final != rest:
            raise ArithmeticError("gate tokens did not return")
        result.append((step.order, back.order))
    return result, net.depth, net.width


def tape_shift(tape, back=False):
    """Slot zero is nearest the bank. Undo via the opposite adjacent swaps."""
    line = range(PERIOD-1)
    ports = list(tape)
    for k, slot in enumerate(ports):
        for j in (reversed(line) if back else line):
            if (slot >> j) & 3 in (1, 2):
                slot ^= 3 << j
        ports[k] = slot
    return tuple(ports)


@dataclass(frozen=True)
class Bank:
    r: int
    table: tuple
    lanes: tuple

    @property
    def width(self):
        return max(max(g[1:]) for body in self.lanes for g in body)+1

    @property
    def record(self):
        return (("CX", self.r, self.r-1),)+tuple(
            ("SWAP", i, i-1) for i in range(self.r-1, 0, -1))

    def costs(self):
        # Every idle gate still consumes the serial permit and passes its tokens.
        program = sum(map(len, self.lanes))
        swaps = (PERIOD-1)*len(self.lanes)
        steps = len(self.record)+program+swaps
        uses = (sum(len(g)-1 for g in self.record) +
                sum(len(g) for lane in self.lanes for g in lane)+2*swaps)
        return {"timing_bits": len(self.lanes)*PERIOD, "scratch": self.width-self.r-4,
                "data_including_cz": self.width-1, "programs": len(self.lanes),
                "gated": program, "record": len(self.record), "rotation": swaps,
                "steps": steps, "serial_edges": steps+1, "data_port_uses": uses,
                "maximum_data_plus_controls": max(len(g)+1 for lane in self.lanes for g in lane)}

    def dispatch(self, tape, back=False):
        # At no point is a program looked up by date. Each adjacent front bit
        # traverses the complete line of gates on its own lane, then returns.
        lanes = range(len(self.lanes))
        for k in (reversed(lanes) if back else lanes):
            live = bool(tape[k] & 1)
            path = self.lanes[k]
            for gate in (reversed(path) if back else path):
                yield gate, live


def assemble(r, schedule):
    """External loader. Deduplicate identical readers before wiring lanes."""
    tags, table, lanes = {}, [], []
    for m, tree in sorted(schedule.items()):
        if not 1 <= m <= PERIOD:
            raise ValueError("slot outside the period")
        key = canonical(tree)
        if key not in tags:
            tags[key] = len(table)
            table.append(0)
            lanes.append(compile_tree(tree, r))
        table[tags[key]] |= 1 << (m-1)
    if not lanes:
        raise ValueError("blank control needs a specified resident circuit")
    return Bank(r, tuple(table), tuple(lanes))


def banks(lib, reference):
    shared = {v["scope"][0]+1: v["tree"] for v in lib["whole"]}
    check(sorted(shared), [1, 2, 3, 4, 10, 13, 14, 15])
    base = assemble(3, shared)
    out = {"shared": base, "single": assemble(3, {10: shared[10]}),
           "early": Bank(3, tape_shift(base.table), base.lanes),
           "blank": Bank(3, (0,)*len(base.table), base.lanes)}
    for u in range(4):
        out[f"known{u}"] = assemble(3, {v["m"]: {"word": v["words"][0]}
                                         for v in reference["3"]["contexts"]
                                         if v["u"] == u and v["words"]})
    return out


def select(loader, mode, u):
    if mode in ("known", "wrong"):
        return loader["known"+str((u+int(mode == "wrong")) % 4)]
    return loader[mode]

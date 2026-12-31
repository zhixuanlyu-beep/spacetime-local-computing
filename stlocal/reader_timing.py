"""M67 supplement. Independent, finite, reversible phase sources for one fixed bank."""
from collections import Counter

from .evidence import check

COUNTERS = {"individual": (192, 0), "pulse": (24, 0),
            "residues": (11, 1), "binary": (5, 4)}


def clock(kind, phase, bank):
    if not 0 <= phase < 24:
        raise ValueError("invalid phase")
    if kind == "individual":
        return sum((((lane >> phase) | (lane << (24-phase))) & ((1 << 24)-1)) << (24*i)
                   for i, lane in enumerate(bank.table))
    if kind == "pulse":
        return 1 << phase
    if kind == "residues":
        return (1 << (phase % 8)) | (1 << (8+phase % 3))
    if kind == "binary":
        return (phase % 8) | ((1+phase % 3) << 3)
    raise ValueError("unknown phase source")


def shift(first, length, ascending=False):
    edge = list(range(first, first+length-1))
    return [("SWAP", i, i+1) for i in (edge if ascending else reversed(edge))]


def trigger(kind, lane, index, bank):
    """Return a compile-time address and its local reversible selector."""
    if kind == "individual":
        return lane*24, []
    if kind == "pulse":
        return index, []
    if kind == "residues":
        return 11, [("CCX", index % 8, 8+index % 3, 11)]
    if kind != "binary":
        raise ValueError("unknown phase source")
    pattern = clock(kind, index, bank)
    prefix = [("X", i) for i in range(5) if not (pattern >> i & 1)]
    prefix.extend([("CCX", 0, 1, 5), ("CCX", 5, 2, 6), ("CCX", 6, 3, 7), ("CCX", 7, 4, 8)])
    return 8, prefix


def compile_timing(kind, bank):
    """One serialized step per data gate or timing gate, including idle passes."""
    check(len(bank.table), 8)
    program = [("record", j) for j in range(len(bank.record))]
    for lane, mask in enumerate(bank.table):
        if mask.bit_count() != 1:
            raise ValueError("shared readers here occur once per period")
        wire, setup = trigger(kind, lane, mask.bit_length()-1, bank)
        program.extend(setup)
        program.extend(("pass", wire, lane, j) for j in range(len(bank.lanes[lane])))
        program.extend(reversed(setup))
    selection = len(program)-len(bank.record)-sum(map(len, bank.lanes))
    if kind == "individual":
        motion = sum((shift(24*j, 24, True) for j in range(8)), [])
    elif kind == "pulse":
        motion = shift(0, 24)
    elif kind == "residues":
        motion = shift(0, 8)+shift(8, 3)
    else:
        motion = [("CCX", 0, 1, 2), ("CX", 0, 1), ("X", 0), ("CX", 3, 4), ("CX", 4, 3)]
    program.extend(motion)
    state, scratch = COUNTERS[kind]
    price = {"state": state, "scratch": scratch, "selection": selection, "motion": len(motion),
             "forward": len(program), "reverse": len(program), "serial_edges": len(program)+1,
             "ports": sum(len(rule)-1 for rule in program if rule[0] not in ("record", "pass"))
                      +bank.costs()["data_port_uses"]-2*bank.costs()["rotation"]}
    return program, price


def update(value, op):
    gate, *ports = op
    if gate in ("pass", "record"):
        return value
    if gate == "SWAP":
        mask = (1 << ports[0]) | (1 << ports[1])
        return value ^ mask if (value & mask).bit_count() == 1 else value
    if gate not in ("X", "CX", "CCX") or len(set(ports)) != len(ports):
        raise ValueError("not a classical timing gate")
    if all((value >> p) & 1 for p in ports[:-1]):
        value ^= 1 << ports[-1]
    return value


def walk(value, program):
    path, active = [value], []
    for op in program:
        if op[0] == "pass" and (value >> op[1]) & 1:
            active.append(op[2:])
        value = update(value, op)
        path.append(value)
    reverse = []
    for op, expected in zip(reversed(program), reversed(path[:-1]), strict=True):
        if op[0] == "pass" and (value >> op[1]) & 1:
            reverse.append(op[2:])
        value = update(value, op)
        if value != expected:
            raise ArithmeticError("control inversion failed at an intermediate edge")
    if reverse != active[::-1]:
        raise ArithmeticError("forward and inverse reader mismatch")
    return path[-1], active


def assess(kind, bank):
    sequence, price = compile_timing(kind, bank)
    codes = [clock(kind, t, bank) for t in range(24)]
    check(len(set(codes)), 24)
    signals = []
    for t, code in enumerate(codes):
        nxt, active = walk(code, sequence)
        check(nxt, codes[(t+1) % 24])
        expected = [i for i, lane in enumerate(bank.table) if (lane >> t) & 1]
        check(active, [(i, j) for i in expected for j in range(len(bank.lanes[i]))])
        signals.append(expected)
    if any(signals[d:]+signals[:d] == signals for d in range(1, 24)):
        raise ArithmeticError("nonprimitive itinerary")
    extra = Counter()
    if kind in ("binary", "residues"):
        seen = set()
        for code in range(1 << price["state"]):
            nxt, active = walk(code, sequence)
            if nxt >= 1 << price["state"] or nxt in seen:
                raise ArithmeticError("dirty timing scratch or nonpermutation")
            seen.add(nxt)
            if code not in codes:
                enabled = set(i for i, _ in active)
                extra.update(invalid=1, extra_lanes=int(len(enabled) > 1),
                             none=int(len(enabled) == 0), one=int(len(enabled) == 1))
                check(nxt in codes, False)
        check(len(seen), 1 << price["state"])
    return {"gates": sequence, "bill": price, "orbit": codes, "signals": signals, "other": dict(extra)}

"""M39. Compile four mode tables without constructing the mixed transition table.

All fields are little endian. A shared scratch bank can be reused between
the two readouts and the mode transitions. A public accumulator only appears
as an XOR target. A cache, when requested, is part of the persistent state.
"""
from dataclasses import dataclass
from math import lcm

from .boolean import update
from .components import Program
from .observer_circuit import compile_device, deposit, encode, low_bits, pack
from .observer_probe import inverse_columns


def add_bit(control, target, work):
    """Add one control bit into a little-endian word, modulo 2**len(target).

    While descending, erase each carry *before* changing the bit which
    generated it. Carries enter and leave clean. No overflow bit is stored.
    """
    if not target or len(work) < len(target)-1:
        raise ValueError("insufficient increment storage")
    c = (control,) + tuple(work[:len(target)-1])
    if len(set(c+tuple(target))) != 2*len(target):
        raise ValueError("aliased carry or addend")
    forward = [update((c[i], y), c[i+1]) for i, y in enumerate(target[:-1])]
    gates = [*forward, update((c[-1],), target[-1])]
    for i in reversed(range(len(forward))):
        gates.extend((forward[i], update((c[i],), target[i])))
    return tuple(gates)


def accumulate(source, dest, work):
    if not source or len(source) > len(dest) or set(source) & set(dest):
        raise ValueError("bad sum widths or aliasing")
    if (set(source) | set(dest)) & set(work) or len(set(source)) != len(source):
        raise ValueError("bad arithmetic workspace")
    return tuple(g for j, x in enumerate(source) for g in add_bit(x, dest[j:], work))


def chunks(wires, size):
    if size <= 0 or len(wires) % size:
        raise ValueError("partial register")
    return tuple(wires[j:j+size] for j in range(0, len(wires), size))


def numerators(bins, den):
    total = sum(bins)
    if (total <= 0 or any(type(v) is not int or v < 0 or v*den % total for v in bins)):
        raise ValueError("invalid mode weight")
    return tuple(v*den//total for v in bins)


@dataclass(frozen=True)
class Layout:
    style: str
    mode_den: int
    states: tuple
    caches: tuple
    public: tuple
    scratch: int
    bins: int

    @property
    def den(self):
        return 4*self.mode_den

    @property
    def stored(self):
        return sum(map(len, self.states))+sum(map(len, self.caches))

    @property
    def width(self):
        return 1+self.scratch+self.stored+len(self.public)


def layout(tables, style):
    if style not in ("cache", "recompute") or len(tables) != 4 or not all(tables):
        raise ValueError("four nonempty mode tables and a storage choice required")
    bins = len(tables[0][0][0])
    for table in tables:
        inverse_columns(table)
        if not bins or any(len(row[0]) != bins for row in table):
            raise ValueError("mismatched observables")
    den = lcm(*(sum(row[0]) for table in tables for row in table))
    if den < 1:
        raise ValueError("zero denominator")
    n, m = den.bit_length(), (4*den).bit_length()
    widths = [(len(t)-1).bit_length() for t in tables]
    k = max(widths)
    # Mode transitions use at most k bank bits and k-1 conjunction bits.
    # Cache can sum one bin at a time. Recompute decodes all bins at once.
    scratch = max(0, 2*k-1, 2*m-1 if style == "cache"
                  else bins*(m+n)+max(m-1, k-2))
    start = 1+scratch

    def reserve(size):
        nonlocal start
        start += size
        return tuple(range(start-size, start))

    states = tuple(reserve(w) for w in widths)
    caches = tuple(reserve(bins*n if style == "cache" else 0) for _ in tables)
    return Layout(style, den, states, caches, reserve(bins*m), scratch, bins)


def readout(tables, lanes):
    """Compute, XOR into public wires and uncompute. No state transition."""
    n, m = lanes.mode_den.bit_length(), lanes.den.bit_length()
    work = tuple(range(1, 1+lanes.scratch))
    result = []
    arithmetic = decoding = 0
    if lanes.style == "cache":
        total, temp = work[:m], work[m:]
        for j, target in enumerate(chunks(lanes.public, m)):
            add = tuple(g for source in lanes.caches
                        for g in accumulate(source[j*n:j*n+n], total, temp))
            arithmetic += len(add)
            result.extend(add)
            result.extend(update((a,), b) for a, b in zip(total, target, strict=True))
            result.extend(reversed(add))
    else:
        width = lanes.bins*m
        total, source = work[:width], work[width:width+lanes.bins*n]
        temp = work[width+len(source):]
        add = tuple(g for x, y in zip(chunks(source, n), chunks(total, m), strict=True)
                    for g in accumulate(x, y, temp))
        compute = []
        for t, state in zip(tables, lanes.states, strict=True):
            values = [encode(row[0], lanes.mode_den) for row in t]+[0]*((1 << len(state))-len(t))
            get = deposit(state, source, temp, values, True)
            compute.extend((*get, *add, *reversed(get)))
            decoding += len(get)
            arithmetic += len(add)
        result.extend(compute)
        result.extend(update((a,), b) for a, b in zip(total, lanes.public, strict=True))
        result.extend(reversed(compute))
    cleanup = arithmetic+2*decoding
    if len(result) != 2*cleanup+len(lanes.public):
        raise ArithmeticError("readout ledger")
    # Each step invokes this readout twice. Count every inverse operation.
    return tuple(result), {"add": 2*arithmetic, "decode": 2*decoding,
                           "erase_decode": 2*decoding, "xor": 2*len(lanes.public),
                           "undo_sum_block": 2*cleanup}


def local_step(table, cache, den, roles):
    if cache:
        return compile_device(table, den, roles)
    # A constant readout has zero XOR difference on every row, including
    # padding. No gate touches the dummy accumulator, which can be dropped.
    return compile_device([((1,), a, b) for _, a, b in table], 1, roles)


@dataclass(frozen=True)
class Bundle:
    tables: tuple
    lanes: Layout
    program: Program
    bill: dict

    def successor(self, states, drive):
        return tuple(t[i][1+drive] if i < len(t) else i
                     for t, i in zip(self.tables, states, strict=True))

    def reading(self, states):
        parts = [numerators(t[i][0], self.lanes.mode_den) if i < len(t) else (0,)*self.lanes.bins
                 for t, i in zip(self.tables, states, strict=True)]
        return tuple(sum(column) for column in zip(*parts, strict=True))

    def public_word(self, states):
        return pack(tuple(b for a in self.reading(states) for b in low_bits(a, self.lanes.den.bit_length())))

    def frame(self, states, drive, dirty):
        l = self.lanes
        data = [drive]+[0]*l.scratch
        for x, bits in zip(states, l.states, strict=True):
            data.extend(low_bits(x, len(bits)))
        if l.style == "cache":
            for t, i, wires in zip(self.tables, states, l.caches, strict=True):
                value = encode(t[i][0], l.mode_den) if i < len(t) else 0
                data.extend(low_bits(value, len(wires)))
        return (*data, *low_bits(dirty, len(l.public)))

    def after(self, states, drive, dirty):
        dest = self.successor(states, drive)
        return self.frame(dest, drive, dirty ^ self.public_word(states) ^ self.public_word(dest))


def compile_bundle(tables, style, roles):
    lanes = layout(tables, style)
    observe, bill = readout(tables, lanes)
    steps, costs = [], []
    for t, state, cache in zip(tables, lanes.states, lanes.caches, strict=True):
        local = local_step(t, bool(cache), lanes.mode_den, roles).program
        if local.scratch > lanes.scratch:
            raise ValueError("transition overlaps stored bits")
        ports = tuple(range(1+local.scratch))+state+cache
        steps.extend(g.mapped(ports) for g in local.gates)
        costs.append(len(local.gates))
    gates = observe+tuple(steps)+observe
    if sum(bill.values())+sum(costs) != len(gates):
        raise ArithmeticError("inconsistent decomposition")
    program = Program(1, lanes.scratch, lanes.stored+len(lanes.public),
                      gates, tuple(roles[g.kind] for g in gates))
    return Bundle(tuple(tables), lanes, program, {**bill, "mode_steps": costs})

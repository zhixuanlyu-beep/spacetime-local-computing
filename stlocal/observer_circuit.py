"""Synthesize a reversible transition and an XOR probability accumulator."""
from dataclasses import dataclass

from .boolean import update
from .components import Program
from .observer_probe import inverse_columns


def representation(a, b):
    """Exhibit a rooted probability- and transition-preserving bijection."""
    if len(a) != len(b) or not a:
        raise ValueError("incompatible state counts")
    correspond = {0: 0}
    pending = [0]
    for s in pending:
        t = correspond[s]
        if tuple(a[s][0]) != tuple(b[t][0]):
            raise ValueError("different observation")
        for u in (1, 2):
            x, y = a[s][u], b[t][u]
            if x not in correspond:
                correspond[x] = y
                pending.append(x)
            elif correspond[x] != y:
                raise ValueError("inconsistent label map")
    if set(correspond.values()) != set(range(len(a))):
        raise ValueError("no reachable bijection")
    return [correspond[x] for x in range(len(a))]


def relabel(table, strategy):
    if strategy not in ("bfs", "cycle") or not table:
        raise ValueError("invalid numbering")
    inverse_columns(table)
    remaining = set(range(len(table)))
    numbering = []
    while remaining:
        j = min(remaining)
        while j in remaining:
            remaining.remove(j)
            numbering.append(j)
            if strategy == "bfs":
                break
            j = table[j][1]
    lookup = {j: i for i, j in enumerate(numbering)}
    result = [(tuple(table[j][0]), lookup[table[j][1]], lookup[table[j][2]]) for j in numbering]
    if representation(result, table) != numbering:
        raise ValueError("wrong relabeling")
    return result, numbering


def encode(bins, denominator):
    count = sum(bins)
    if (type(denominator) is not int or denominator <= 0 or not count
            or any(type(w) is not int or w < 0 or (w*denominator) % count for w in bins)):
        raise ValueError("probabilities outside the common grid")
    return sum((w*denominator//count) << (i*denominator.bit_length()) for i, w in enumerate(bins))


def low_bits(value, width):
    if type(value) is not int or not 0 <= value < 1 << width:
        raise ValueError("word does not fit")
    return tuple(value >> j & 1 for j in range(width))


def pack(row):
    return sum(bit << j for j, bit in enumerate(row))


def coefficients(width, values):
    """Vector-valued subset transform, bit i is the ith declared wire."""
    if len(values) != 1 << width:
        raise ValueError("incomplete truth vector")
    a = list(values)
    for i in range(width):
        for row in range(len(a)):
            if row >> i & 1:
                a[row] ^= a[row ^ (1 << i)]
    return [(tuple(j for j in range(width) if mask >> j & 1), word)
            for mask, word in enumerate(a) if word]


def deposit(inputs, outputs, scratch, values, sharing):
    """Synthesize XOR into arbitrary target bits. Scratch enters/leaves zero."""
    if any(type(w) is not int or not 0 <= w < 1 << len(outputs) for w in values):
        raise ValueError("bad multi-output vector")
    wires = inputs+outputs+scratch
    if len(set(wires)) != len(wires):
        raise ValueError("aliased gate interface")
    terms, result = [], []
    for subset, word in coefficients(len(inputs), values):
        positions = tuple(inputs[j] for j in subset)
        for j, y in enumerate(outputs):
            if word >> j & 1:
                terms.append((positions[:-1], positions[-1:], y))
    if sharing:
        terms.sort()
    # A stack entry of length d>=2 holds product of its d controls.
    # A product is computed once per contiguous prefix, then uncomputed.
    def product(prefix):
        return prefix[0] if len(prefix) == 1 else scratch[len(prefix)-2]

    def change(previous, nxt):
        common = 0
        for x, y in zip(previous, nxt):
            if x != y:
                break
            common += 1
        if len(scratch) < len(nxt)-1:
            raise ValueError("insufficient conjunction storage")
        for i in range(len(previous), max(common, 1), -1):
            result.append(update((product(previous[:i-1]), previous[i-1]), product(previous[:i])))
        for i in range(max(common, 1)+1, len(nxt)+1):
            result.append(update((product(nxt[:i-1]), nxt[i-1]), product(nxt[:i])))

    live = ()
    for prefix, final, out in terms:
        change(live, prefix)
        controls = (product(prefix), *final) if prefix else final
        result.append(update(controls, out))
        if sharing:
            live = prefix
        else:
            change(prefix, ())
    change(live, ())
    return tuple(result)


@dataclass(frozen=True)
class Device:
    table: tuple
    denominator: int
    numbering: tuple
    program: Program

    @property
    def bits(self):
        return (len(self.table)-1).bit_length()

    @property
    def registers(self):
        return self.program.output_count-self.bits

    def reading(self, state):
        return encode(self.table[state][0], self.denominator) if state < len(self.table) else 0

    def successor(self, state, drive):
        return self.table[state][drive+1] if state < len(self.table) else state

    def frame(self, state, drive, accumulator):
        return (drive,)+(0,)*self.program.scratch+low_bits(state, self.bits)+low_bits(accumulator, self.registers)

    def next_frame(self, state, drive, accumulator):
        out = self.successor(state, drive)
        return self.frame(out, drive, accumulator ^ self.reading(state) ^ self.reading(out))


def compile_device(table, denominator, roles, *, order="bfs", method="shared"):
    if method not in ("plain", "shared", "separate"):
        raise ValueError("bad compiler mode")
    table, numbering = relabel(table, order)
    inverse = inverse_columns(table)
    k = (len(table)-1).bit_length()
    count = 1 << k
    width = len(table[0][0])*denominator.bit_length()
    temp = max(0, k-1)
    bank = tuple(range(1, k+1))
    work = tuple(range(1+k, 1+k+temp))
    state = tuple(range(1+k+temp, 1+2*k+temp))
    readout = tuple(range(1+2*k+temp, 1+2*k+temp+width))
    observation = [encode(row[0], denominator) for row in table]+[0]*(count-len(table))
    move, undo = [], []
    for u in (0, 1):
        for s in range(count):
            move.append(table[s][1+u] if s < len(table) else s)
            undo.append(inverse[u][s] if s < len(table) else s)
    fused = [end | ((observation[j % count] ^ observation[end]) << k) for j, end in enumerate(move)]
    split = method == "separate"
    share = method != "plain"
    result = []
    if split:
        result.extend(deposit(state, readout, work, observation, share))
    result.extend(deposit(state+(0,), bank if split else bank+readout, work,
                          move if split else fused, share))
    for new, old in zip(bank, state, strict=True):
        result.extend((update((new,), old), update((old,), new), update((new,), old)))
    result.extend(deposit(state+(0,), bank, work, undo, share))
    if split:
        result.extend(deposit(state, readout, work, observation, share))
    if any(any(w in readout for w in g.ports[:-1]) or g.ports[-1] == 0 for g in result):
        raise ArithmeticError("input or probability contract")
    program = Program(1, k+temp, k+width, tuple(result), tuple(roles[g.kind] for g in result))
    return Device(tuple(table), denominator, tuple(numbering), program)

"""M42. Convert two signed permutations into controlled, reversible wire swaps."""
from dataclasses import dataclass
from fractions import Fraction

from .boolean import update
from .components import Program
from .mode_circuit import chunks
from .observer_circuit import low_bits
from .predictive import form
from .predictive_circuit import deposit_form, powers
from .signed_basis import walsh


def swap(a, b, control=None):
    if a == b or control in (a, b):
        raise ValueError("swap alias")
    # b ^= a, a ^= (u & b), b ^= a
    middle = (b,) if control is None else (control, b)
    return update((a,), b), update(middle, a), update((a,), b)


def permute(lines, sources, control=None):
    """Produce lines[j] <- old lines[sources[j]], conditionally if requested."""
    n = len(lines)
    if len(set(lines)) != n or control in lines or sorted(sources) != list(range(n)):
        raise ValueError("not a permutation on distinct wires")
    values, where = list(range(n)), list(range(n))
    gates = []
    for j, source in enumerate(sources):
        k = where[source]
        if k == j:
            continue
        gates.extend(swap(lines[j], lines[k], control))
        values[j], values[k] = values[k], values[j]
        where[values[j]], where[values[k]] = j, k
    return tuple(gates)


def units(basis):
    weights, widths = {}, {}
    for item in basis["blocks"]:
        value = Fraction(*item["unit"])
        if value <= 0 or item["bits"] <= 0:
            raise ValueError("invalid orbit unit")
        for j in item["indices"]:
            if j in weights:
                raise ValueError("double orbit membership")
            weights[j], widths[j] = value, item["bits"]
    if set(weights) != set(range(len(basis["rows"]))):
        raise ValueError("missing orbit")
    return weights, widths


def rails(values, weights, widths):
    result = []
    for i, value in enumerate(values):
        count = Fraction(value)/weights[i]
        if count.denominator != 1:
            raise ValueError("fractional rail")
        for v in (max(0, int(count)), max(0, -int(count))):
            result.extend(low_bits(v, widths[i]))
    return tuple(result)


def wire_map(action, fields):
    if sorted(s for s, _ in action) != list(range(len(fields)//2)):
        raise ValueError("invalid signed permutation")
    source = []
    for j, (k, sign) in enumerate(action):
        if sign not in (-1, 1) or len(fields[2*j]) != len(fields[2*k]):
            raise ValueError("bad sign or incompatible registers")
        for r in (0, 1):
            source.extend(fields[2*k+(r ^ (sign < 0))])
    return tuple(source)


def readout(basis, weights, den):
    n = basis["bins"]
    transform = walsh(n)
    rows = []
    for j in range(n):
        result = [Fraction(0)]*(2*len(weights))
        for label, i, sign in basis["pieces"]:
            coefficient = Fraction(transform[label][j]*sign*den, n)*weights[i]
            result[2*i] += coefficient
            result[2*i+1] -= coefficient
        rows.append(form(result))
    return rows


@dataclass(frozen=True)
class Graph:
    program: Program
    denominator: int
    bits: int
    public: tuple
    bill: dict
    initial: tuple
    scale: int

    def frame(self, drive, coordinates, accumulator):
        return self.program.frame((drive,), tuple(coordinates)+low_bits(accumulator, len(self.public)))


def compile_graph(basis, scale, den, roles):
    if min(scale, den) < 1:
        raise ValueError("nonpositive precision")
    weights, widths = units(basis)
    initial = rails([Fraction(*v) for v in basis["initial"]], weights, widths)
    forms = readout(basis, weights, den)
    precision = den.bit_length()
    temp = 2*(precision+max(powers(d) for d, _ in forms))-1
    work = tuple(range(1, 1+temp))
    data = tuple(range(1+temp, 1+temp+len(initial)))
    fields = []
    start = 0
    for j in range(len(widths)):
        for _ in (0, 1):
            fields.append(tuple(range(start, start+widths[j])))
            start += widths[j]
    a, b = [wire_map(action, fields) for action in basis["moves"]]
    invert = {v: j for j, v in enumerate(a)}
    unconditional = permute(data, a)
    select = permute(data, [invert[i] for i in b], 0)
    public = tuple(range(1+temp+start, 1+temp+start+precision*len(forms)))
    words = tuple(tuple(data[k] for k in indices) for indices in fields)
    deposit = tuple(g for eq, dest in zip(forms, chunks(public, precision), strict=True)
                    for g in deposit_form(eq, words, dest, work))
    gates = (*deposit, *unconditional, *select, *deposit)
    p = Program(1, temp, start+len(public), gates, tuple(roles[g.kind] for g in gates))
    return Graph(p, den, 1, public, {"unconditional": len(unconditional), "controlled": len(select),
                                    "readout": 2*len(deposit)}, initial, scale)

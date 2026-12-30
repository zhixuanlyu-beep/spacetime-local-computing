"""M64 reversible readout circuits. Real gate application is over Gaussian integers."""
from functools import lru_cache

from .logic import Gate
from .net import Net
from .readout_search import PRICES

INVERSE = {"H": "H", "S": "Sd", "Sd": "S", "X": "X", "CX": "CX", "CCX": "CCX"}


@lru_cache(None)
def compile_word(word, flip):
    if not any(s != "I" for s in word) or flip not in (0, 1) or any(c not in PRICES for c in word):
        raise ValueError("expected a nontrivial oriented readout")
    n = len(word)
    basis = []
    parity = []
    for i, letter in enumerate(reversed(word)):
        if letter == "Y":
            basis.append(("Sd", i))
        if letter in "XY":
            basis.append(("H", i))
        if letter != "I":
            parity.append(("CX", i, n))
    undo = [(INVERSE[name], i) for name, i in reversed(basis)]
    body = basis+parity+undo+[("X", n)]*flip
    if len(body) != sum(PRICES[s] for s in word)+flip:
        raise ArithmeticError("readout tariff changed")
    return tuple(body+[("CCX", n, n+1, n+2)])


@lru_cache(None)
def plan(word, flip):
    """Use Net only for wire guards. A rotation occupies one unary site."""
    program = compile_word(word, flip)
    width = len(word)+3
    sites = tuple(Gate(name if name in ("X", "CX", "CCX") else "X", tuple(ports))
                  for name, *ports in program)
    machine = Net(width, sites)
    zero = machine.load((0,)*width)
    paths = []
    for given, other in (("fifo", "lifo"), ("lifo", "fifo")):
        out = machine.run(zero, given)
        back = machine.run(out.final, other, backward=True)
        if back.final != zero:
            raise ArithmeticError("incomplete cursor restoration")
        paths.append((out.order, back.order))
    count = sum(op[0] == "H" for op in program)
    if count % 2:
        raise ArithmeticError("unbalanced basis changes")
    return {"gates": program, "orders": tuple(paths), "width": width, "depth": machine.depth,
            "basis": sum(g[0] in ("S", "Sd", "H") for g in program),
            "controls": word.count("X")+word.count("Y")+word.count("Z"),
            "orientation": flip, "successor": 1, "scale": 1 << (count//2)}


def fire(vector, gate, backward=False):
    """Update one, two or three lanes. H contributes a common denominator sqrt(2)."""
    op, *ports = gate
    if backward:
        op = INVERSE[op]
    target = 1 << ports[-1]
    if op in ("X", "CX", "CCX"):
        condition = sum(1 << p for p in ports[:-1])
        return {i ^ (target if (i & condition) == condition else 0): z for i, z in vector.items()}
    if op in ("S", "Sd"):
        return {i: ((-b, a) if op == "S" else (b, -a)) if i & target else (a, b)
                for i, (a, b) in vector.items()}
    if op != "H":
        raise ValueError("unregistered operation")
    out = {}
    for i in {key & ~target for key in vector}:
        a, b = vector.get(i, (0, 0))
        c, d = vector.get(i | target, (0, 0))
        if a+c or b+d:
            out[i] = a+c, b+d
        if a-c or b-d:
            out[i | target] = a-c, b-d
    return out


def apply(vector, circuit, priority, back=False):
    order = circuit["orders"][priority][int(back)]
    for event in order:
        vector = fire(vector, circuit["gates"][event], back)
    return vector


def execute(vector, answer, label):
    """Every y,c,z input is dirty. Exact equality is stronger than equality up to phase."""
    word, flip = answer
    circuit = plan(word, flip)
    n = len(word)
    factor = circuit["scale"]
    for suffix in range(8):
        y, c, z = suffix & 1, (suffix >> 1) & 1, suffix >> 2
        new = y ^ label
        wanted = new+(c << 1)+((z ^ (c & new)) << 2)
        initial = {i | suffix << n: (a, b) for i, a, b in vector}
        expected = {i | wanted << n: (a*factor, b*factor) for i, a, b in vector}
        restored = {i: (a*factor**2, b*factor**2) for i, (a, b) in initial.items()}
        for priority in (0, 1):
            end = apply(initial, circuit, priority)
            if end != expected or apply(end, circuit, priority, True) != restored:
                raise ArithmeticError(("noncomposable forecast", word, label, suffix))
    return 16


def tagged(vector, answer):
    """A retained predicted bit, with unused c=z=0. Undo is checked including this off-axis input."""
    circuit = plan(*answer)
    initial = {i: (a, b) for i, a, b in vector}
    out = apply(initial, circuit, 0)
    if (out != apply(initial, circuit, 1) or apply(out, circuit, 0, True) !=
            {i: (a*circuit["scale"]**2, b*circuit["scale"]**2) for i, (a, b) in initial.items()}):
        raise ArithmeticError("off-axis prediction not reversible")
    return out, circuit["scale"]

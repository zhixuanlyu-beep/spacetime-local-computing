"""Local normal forms and additive IC work for the M62 continuation language."""
from collections import Counter
from functools import lru_cache
from itertools import product

from .frame_rules import contract, pairs, reindex, rooted
from .interaction import Circuit, E, G
from .logic import bits_of
from .demand import evaluate as boolean

GARBAGE = "garbage or wrong cell accounting"


def raw(rep, bit):
    return "A"+str(bit) if rep == "P" or not bit else "1"


def select(rep, c, yes, no):
    """Result at the port and additional irreducible cells outside that port."""
    choice = yes if c[-1] == "1" else no
    if len(c) == 1:
        return choice, 0
    if rep == "S":
        return "A0", 0
    return "0", 8 if len(choice) == 1 else 0


class Fragment(Circuit):
    """A numbered boundary. Gluing removes only the placeholder for the open port."""

    def __init__(self, rep, count=1):
        self.rep = rep
        self.outputs = count
        self.kinds = [-1]*count
        self.wires = [-1]*(3*count)
        self.inputs = []

    def attach(self, graph):
        cells, edges = graph
        if cells.count(-1) != 1 or cells[0] != -1:
            raise ValueError("expected one independent frame")
        offset = 3*(len(self.kinds)-1)
        self.kinds.extend(cells[1:])
        self.wires.extend(-1 if p < 0 or p == 1 else offset+p for p in edges[3:])
        return offset+edges[1]

    def connector(self, bit, on):
        y = self.literal(bit)
        if self.rep == "S":
            a, b = self.cell(G), self.cell(G)
            self.link(a, y)
            self.link(a+2, b+2)
            self.link(b, self.literal(on))
            self.link(b+1, self.literal(1))
            return a+1
        value = self.mux(y, self.literal(0), self.literal(1)) if on else y
        a, b = self.cell(G), self.cell(G)
        self.link(a+1, b+2)
        self.link(a+2, self.literal(0))
        self.link(b, value)
        self.link(b+1, self.literal(0))
        return a

    def state(self, *ports):
        for j, p in enumerate(ports):
            self.link(3*j+1, p)
        self.validate()
        return tuple(self.kinds), tuple(self.wires)


def reduce_local(initial):
    """Retain a checkable reduction proof. Never drop an unrooted component."""
    trace, state = [], initial
    while (pair := next(pairs(state), None)) is not None:
        if len(trace) >= 1024:
            raise ArithmeticError("nonterminating fragment")
        trace.append(pair)
        state = contract(state, pair)
    kinds, wires = state
    seen = [j for j, v in enumerate(kinds) if v == -1]
    for j in seen:
        for p in wires[3*j:3*j+3]:
            if p >= 0 and p//3 not in seen:
                seen.append(p//3)
    closed = [j for j in range(len(kinds)) if j not in seen]
    return {"start": initial, "moves": trace, "result": reindex(*state, seen),
            "residue": reindex(*state, closed)}


@lru_cache(None)
def proof(rep):
    if rep not in ("S", "P"):
        raise ValueError("unknown IC encoding")
    states = {}
    for b in (0, 1):
        w = Fragment(rep)
        states[str(b)] = rooted(w.state(w.literal(b)))
    if rep == "S":
        w = Fragment(rep)
        states["A0"] = rooted(w.state(w.cell(E)))
    cases = {}

    def register(key, start, expected, extra=0):
        cert = reduce_local(start)
        if cert["result"] != expected or len(cert["residue"][0]) != extra:
            raise ArithmeticError((rep, key, "unexpected port or closed residue"))
        cases[key] = cert

    for on, b in product(range(2), repeat=2):
        w = Fragment(rep)
        start = w.state(w.connector(b, on))
        name = raw(rep, b ^ on)
        if name not in states:
            states[name] = reduce_local(start)["result"]
        register(f"raw/{on}/{b}", start, states[name])
    if len(set(states.values())) != len(states):
        raise ArithmeticError("frames are not distinct")

    def separate(*names):
        w = Fragment(rep, len(names))
        return rooted(w.state(*(w.attach(states[t]) for t in names)))

    for name, graph in states.items():
        for n, action in ((0, "erase"), (2, "copy")):
            w = Fragment(rep, n)
            register(action+"/"+name, w.state(*w.fan(w.attach(graph), n)), separate(*([name]*n)))
        w = Fragment(rep)
        w.decode(w.attach(graph), 1)
        bare = Fragment(rep)
        register("decode/"+name, w.state(), rooted(bare.state(bare.bit(int(name[-1])))))
    for inputs in product(states, repeat=3):
        w = Fragment(rep)
        start = w.state(w.mux(*(w.attach(states[k]) for k in inputs)))
        output, extra = select(rep, *inputs)
        register("mux/"+"/".join(inputs), start, states[output], extra)
    return {"frames": states, "cases": cases}


@lru_cache(None)
def prices(rep):
    return {key: len(case["moves"]) for key, case in proof(rep)["cases"].items()}


def evaluate(rep, term, address, Y):
    """Evaluate all branches and carry an additive count of disconnected cells."""
    rates = prices(rep)
    counts, visits = Counter(), 0

    def visit(t):
        nonlocal visits
        visits += 1
        if type(t) is int:
            counts[t] += 1
            if t == 4:
                return Y, 0, 0
            return str(address[t] if t < 4 else t-5), 0, 0
        items = [visit(child) for child in t]
        keys = [item[0] for item in items]
        out, dust = select(rep, *keys)
        cost = rates["mux/"+"/".join(keys)]
        return out, dust+sum(s[1] for s in items), cost+sum(s[2] for s in items)

    symbol, residue, work = visit(term)
    work += sum(counts[i]*rates["copy/"+str(b)] for i, b in enumerate(address))
    work += rates["erase/"+Y] if not counts[4] else (counts[4]-1)*rates["copy/"+Y]
    return symbol, residue, work, visits


def output(rep, symbol, z):
    """xor(z,h) = mux(z,mux(h,0,1),h), including the unused arm."""
    rates = prices(rep)
    neg, dust = select(rep, symbol, "0", "1")
    result, extra = select(rep, str(z), neg, symbol)
    price = (rates["copy/"+symbol] + rates[f"mux/{symbol}/0/1"] +
             rates[f"mux/{z}/{neg}/{symbol}"] + rates["decode/"+result])
    return int(result[-1]), dust+extra, price


def predict(rep, term, truth, slot, opened):
    """Exact unrestricted cost using independent open-core work for the two inputs.

    opened(x, bit) returns the port symbol and single-schedule open work.
    Only the forward call controls whether a functional return is possible.
    """
    rates = prices(rep)
    x, y, z = slot >> 2, (slot >> 1) & 1, slot & 1
    addr = bits_of(x, 4)
    Y = y ^ ((truth >> x) & 1)
    exports = sum(rates["decode/"+str(b)] for b in addr)

    def leg(bit, zz, backward):
        exported, core = opened(x, bit)
        control = str(bit) if backward else exported
        h, dust, charge, _ = evaluate(rep, term, addr, control)
        out, waste, final = output(rep, h, zz)
        total = core + exports + rates["decode/"+exported] + rates["copy/"+control] + charge + final
        cells = dust+waste
        value = GARBAGE if cells else (x << 2) + 2*int(exported[-1]) + out
        return value, total, cells

    forward, fw, closed = leg(y, z, False)
    if closed:
        return [forward, None, fw, 0, closed]
    if (forward >> 1) & 1 != Y:
        raise ArithmeticError("invalid standalone truth")
    back, rev, residue = leg(Y, forward & 1, True)
    if residue:
        raise ArithmeticError("canonical reverse consumer has unaccounted cells")
    return [forward, back, fw, rev, 0]


def potential(rep, term):
    """Find the bad rows under each hypothetical raw connector. No physical data."""
    groups = [0, 0]
    visits = 0
    for x in range(16):
        addr = bits_of(x, 4)
        for Y in (0, 1):
            correct = boolean(term, addr+(Y,))[0]
            sym, dust, _, n = evaluate(rep, term, addr, raw(rep, Y))
            visits += n
            fails = False
            for z in (0, 1):
                bit, extra, _ = output(rep, sym, z)
                if dust+extra or bit != (z ^ correct):
                    fails = True
            if fails:
                for f in (0, 1):
                    groups[f] |= 1 << (2*x+(Y ^ f))
    return {"potential": groups, "visits": visits}


def representatives(truth, table):
    masks = [0, 0]
    for x in range(16):
        bit = (truth >> x) & 1
        masks[bit] |= (3 << (2*x)) & table["potential"][bit]
    return sum(mask & -mask for mask in masks)

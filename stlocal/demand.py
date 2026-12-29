"""M62. Held-out cores and predictions made without touching a connected service."""
from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations

from .components import Program
from .edition import spec
from .interaction import G
from .logic import Gate, bits_of
from .scope_boundary import standalone
from .scope_grammar import catalogue as old_catalogue, describe
from .scope_policy import ALL
from .selectors import gate


@dataclass(frozen=True)
class Core:
    op: str
    i: int
    j: int
    k: int
    slot: str

    @property
    def key(self):
        return f"M62/1/{self.op}/{self.i}/{self.j}/{self.k}/{self.slot}"

    def goal(self):
        def value(x):
            row = bits_of(x, 4)
            a, b = row[self.i], row[self.j]
            return int(2*a+b == self.k) if self.op == "eq" else a ^ b ^ self.k
        return sum(value(x) << x for x in range(16))

    def tree(self, engine):
        a, b, k = self.i, self.j, self.k
        y, zero, one = 4, 5, 6

        def mux(c, hi, lo):
            return gate(c, hi, lo, engine)

        if self.op == "eq":
            match = mux(b, one, zero) if k & 1 else mux(b, zero, one)
            match = mux(a, match, zero) if k & 2 else mux(a, zero, match)
        else:
            negated = mux(b, zero, one)
            match = mux(a, b, negated) if k else mux(a, negated, b)
        toggle = mux(y, zero, one)

        def raw(on):
            if engine == "IC-S":
                return G, 1, y, (G, 2, one if on else zero, one)
            return G, 0, (G, 2, toggle if on else y, zero), zero

        arms = {"front": (raw(True), y), "back": (toggle, raw(False)),
                "typed": (toggle, y), "negative": (zero, y)}
        return mux(match, *arms[self.slot])

    def program(self):
        a, b = self.i, self.j
        scratch = int(self.slot in ("back", "negative"))
        if self.op == "eq":
            signs = [Gate("X", (w,)) for w, bit in zip((a, b), bits_of(self.k, 2)) if not bit]
            if self.slot == "typed":
                a, b = b, a
            compute = [Gate("CCX", (a, b, 4))]
        else:
            signs = []
            if self.slot == "typed":
                a, b = b, a
            compute = [Gate("CX", (a, 4)), Gate("CX", (b, 4))]
            if self.k:
                compute.append(Gate("X", (4,)))
        word = signs + compute
        if scratch:
            word.append(Gate("CX", (4, 5)))
            if self.slot == "back":
                word.extend(compute[::-1])
        return Program(4, scratch, 1, tuple(word+signs[::-1]), ())

    def lower(self, engine):
        return self.program() if engine == "reversible" else self.tree(engine)


def ordered(cfg):
    cases = [("eq", i, i+2, k) for i in (0, 1) for k in range(4)]
    cases += [("xor", i, j, k) for i, j in combinations(range(4), 2) for k in (0, 1)]
    cores = [Core(*case, slot) for case in cases for slot in cfg["grammar"]["slots"]]
    return sorted(cores, key=lambda c: (sha256(c.key.encode("ascii")).digest(), c.key))


def evaluate(term, row):
    """Return (Boolean answer, demanded Y, number of visited tree nodes)."""
    if type(term) is int:
        if term not in range(7):
            raise ValueError("unknown leaf")
        return row[term] if term < 5 else term-5, term == 4, 1
    control, high, low = term
    switch, need, used = evaluate(control, row)
    bit, more, count = evaluate(high if switch else low, row)
    return bit, need or more, 1 + used + count


def masks(term):
    demand = influence = values = visits = 0
    for x in range(16):
        low, high = [evaluate(term, bits_of(x, 4)+(y,)) for y in (0, 1)]
        if low[1] != high[1]:
            raise ArithmeticError("first visit depends on an unread value")
        visits += low[2]+high[2]
        demand |= (3*low[1]) << (2*x)
        influence |= (3*(low[0] ^ high[0])) << (2*x)
        values |= (low[0]+2*high[0]) << (2*x)
    return {"demand": demand, "influence": influence, "values": values, "visits": visits}


def catalogue(cfg):
    rows = ordered(cfg)
    goals = sorted({s.goal() for s in rows})
    if len(rows) != 80 or len(goals) != 20 or set(goals) & set(old_catalogue(spec("M56"))["goals"]):
        raise ArithmeticError("unregistered target set or overlap with M56")
    tables = {name: masks(term) for name, term in cfg["contexts"].items()}
    for first, second in cfg["pairs"]:
        if tables[first]["values"] != tables[second]["values"]:
            raise ArithmeticError("not an equivalent pair")
    return {"order": [s.key for s in rows], "goals": goals, "tables": tables,
            "programs": {engine: [describe(s.lower(engine)) for s in rows] for engine in cfg["engines"]}}


def classes(engine, truth, demand):
    """Select eligible rows from just the measured standalone truth and the successor."""
    groups = [0, 0]
    if engine in ("IC-S", "IC-P"):
        for i in range(32):
            f = (truth >> (i//2)) & 1
            if (demand >> i) & 1 and (engine == "IC-P" or f == i % 2):
                groups[f] |= 1 << i
    elif engine != "reversible":
        raise ValueError("unknown representation")
    return tuple(g for g in groups if g)


def screen(policy, engine, truth, table):
    if policy in ("full", "stream", "none"):
        return 0
    if policy == "open":
        return ALL
    if policy in ("influence", "demand"):
        return table[policy]
    if policy in ("compressed", "connected"):
        return sum(g & -g for g in classes(engine, truth, table["demand"]))
    raise ValueError("unknown screen")


def predict(engine, truth, bad, table):
    result = {p: bad & screen(p, engine, truth, table)
              for p in ("none", "open", "influence", "demand")}
    groups = classes(engine, truth, table["demand"])
    result["compressed"] = sum(g for g in groups if bad & (g & -g))
    return result


def capture(cfg, domain):
    records = {}
    for engine in cfg["engines"]:
        runs = []
        for src in ordered(cfg):
            row = standalone(engine, src.lower(engine), cfg["limits"])
            if row["truth"] is not None:
                row["forecast"] = {
                    name: predict(engine, row["truth"], row["open"]["bad"], table)
                    for name, table in domain["tables"].items()}
            runs.append(row)
        records[engine] = runs
    return records

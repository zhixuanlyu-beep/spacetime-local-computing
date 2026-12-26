"""M34 supplement: finite terminal-readout predictors on arbitrary input words."""
from collections import deque
from hashlib import sha256
from math import gcd

from .edition import spec
from .evidence import canonical, parse
from .m34 import settings
from .packet import Wave, phase, prepare, step
from .protocol import ROOT

PROTOCOL = "e6c1263251f022cf468aeef5bdcdfaaea13319d3dc43bd7df6f621ac3b497568"


def registration():
    data = (ROOT / "experiments/m34_observers.json").read_bytes()
    if sha256(data).hexdigest() != PROTOCOL:
        raise ValueError("changed observer registration")
    return parse(data)


def representative(state):
    """Fix a common quarter-turn phase with the first nonzero coefficient."""
    _, x, y = state.terms[0]
    for turn in range(4):
        re, im = phase(x, y, turn)
        if re > 0 and im >= 0:
            return Wave(state.h, tuple((v, *phase(a, b, turn)) for v, a, b in state.terms))
    raise ValueError("zero coefficient")


def output(state):
    bins = [0]*4
    for v, a, b in state.terms:
        if v >> 5 != v & 3:
            raise ValueError("not an endpoint")
        bins[v >> 5] += a*a + b*b
    divisor = gcd(*bins)
    return tuple(w//divisor for w in bins)


def circuit(state, dev, drive):
    for label in range(4):
        state, _ = step(state, dev, (label, drive if not label else 0))
    return representative(state)


def close(dev, limit):
    """BFS numbering. A limit hit is separate from a proof of closure."""
    states = [representative(prepare(dev.clock))]
    ids = {states[0]: 0}
    graph = []
    for state in states:
        reach = []
        for drive in (0, 1):
            after = circuit(state, dev, drive)
            if after not in ids:
                if len(states) >= limit:
                    raise OverflowError("vector budget")
                ids[after] = len(states)
                states.append(after)
            reach.append(ids[after])
        graph.append((output(state), *reach))
    return graph


def obs(bins, view):
    if view == "joint":
        return tuple(bins)
    wire = {"p": 1, "g": 2}[view]
    yes = bins[wire]+bins[3]
    den = sum(bins)
    d = gcd(yes, den)
    return ((den-yes)//d, yes//d)


def classes(keys):
    ids = {}
    return [ids.setdefault(value, len(ids)) for value in keys]


def minimize(graph, view="joint"):
    initial = [obs(bins, view) for bins, _, _ in graph]
    colors = classes(initial)
    while True:
        finer = classes((colors[j], colors[x], colors[y]) for j, (_, x, y) in enumerate(graph))
        if finer == colors:
            break
        colors = finer
    table = {}
    for j, (_, x, y) in enumerate(graph):
        row = (initial[j], colors[x], colors[y])
        if table.setdefault(colors[j], row) != row:
            raise ArithmeticError("non-congruent partition")
    return list(table.values())


def read(table, word):
    position = 0
    for symbol in word:
        if symbol not in ("0", "1", 0, 1):
            raise ValueError("expected a binary sequence")
        position = table[position][1+int(symbol)]
    return table[position][0]


def distinguish(a, b):
    """Shortest distinguishing drive, or None for an output-preserving relation."""
    todo = deque([(0, 0, "")])
    seen = {(0, 0)}
    while todo:
        x, y, prefix = todo.popleft()
        if tuple(a[x][0]) != tuple(b[y][0]):
            return prefix
        for k in (1, 2):
            pair = a[x][k], b[y][k]
            if pair not in seen:
                todo.append((*pair, prefix+str(k-1)))
                seen.add(pair)
    return None


def compare(tables):
    groups, words = [], {}
    for key, table in tables.items():
        for group in groups:
            other = group[0]
            witness = distinguish(tables[other], table)
            if witness is None:
                group.append(key)
                break
        else:
            groups.append([key])
    for i, (first, *_) in enumerate(groups):
        for second, *_ in groups[:i]:
            word = distinguish(tables[first], tables[second])
            if word is None:
                raise ArithmeticError("duplicated class")
            words[first+" "+second] = word
    longest = max(words.values(), key=len, default="")
    return {"groups": groups, "witnesses": words, "max_length": len(longest)}


def comparator(table):
    """Product with a fresh, permanently retained port record on each visit.

    The permanent k1,q0 coin is fair between records. For n>=2 both
    previous ports are random and the XOR relation makes (p,g) uniform.
    """
    pending = deque([(0, 0, (1, 0, 0, 0))])
    seen, rows = set(), {}
    while pending:
        j, r, other = pending.popleft()
        if (j, r, other) in seen:
            continue
        seen.add((j, r, other))
        bins = table[j][0]
        row = {"support": sum(v != 0 for v in bins)}
        for view in ("joint", "p", "g"):
            row[view] = obs(bins, view) != obs(other, view)
        key = str(r) if r < 2 else "n>=2,mod4="+str(r % 4)
        if rows.setdefault(key, row) != row:
            raise ValueError("length alone does not determine record separation")
        for u in (0, 1):
            fresh = (1, 1, 1, 1) if r else ((0, 1, 1, 0) if u else (1, 0, 0, 1))
            pending.append((table[j][u+1], r+1 if r < 5 else 2, fresh))
    return {"pairs": len(seen), "classes": rows}


def make():
    cfg = registration()
    entries, failed = {}, []
    for dev in settings(spec("M34")["device"]):
        try:
            states = close(dev, cfg["max_vectors_per_setting"])
        except OverflowError:
            failed.append(dev.key)
            continue
        item = {"vectors": len(states), "transitions": 2*len(states)}
        for view in ("joint", "p", "g"):
            item[view] = minimize(states, view)
        entries[dev.key] = item
    views = {}
    for view in ("joint", "p", "g"):
        tables = {k: v[view] for k, v in entries.items()}
        counts = list(map(len, tables.values()))
        views[view] = {**compare(tables), "states": sum(counts), "min": min(counts, default=0),
                       "max": max(counts, default=0)}
    record = entries.get("k1/0/off/none")
    return {"protocol": PROTOCOL, "unresolved": failed, "devices": entries, "views": views,
            "record": comparator(record["joint"]) if record else None}


def summary(data):
    return {"devices": len(data["devices"]), "unresolved": data["unresolved"],
            "vectors": sum(q["vectors"] for q in data["devices"].values()),
            "views": {k: [len(v["groups"]), v["states"], v["min"], v["max"], v["max_length"]]
                      for k, v in data["views"].items()}, "record": data["record"],
            "sha256": sha256(canonical(data)).hexdigest()}

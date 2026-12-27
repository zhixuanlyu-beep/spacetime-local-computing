"""Alternate source enumeration, scalar truth tables and circuit arithmetic for M49."""
from hashlib import sha256
from itertools import product

from check_native import canonical, match, matchings, words
from check_priorities import rebuild


def digest(item):
    return sha256(canonical(item)).hexdigest()


def leaves(expr):
    if isinstance(expr, int):
        return [expr]
    return sum((leaves(t) for t in expr), [])


def terms():
    yield from range(6)
    yield from product(range(6), repeat=3)
    for j in range(3):
        for a, b, c, d, e in product(range(6), repeat=5):
            yield (((a, b, c), d, e), (a, (b, c, d), e), (a, b, (c, d, e)))[j]


def rank_selectors(seq):
    keys = []
    for i, row in enumerate(seq, 1):
        symbols = leaves(row)
        keys.append((len(symbols), len(set(range(4))-set(symbols)), 6-len(set(symbols)), i))
    return [r[-1] for r in sorted(keys)]


def rank_gates(seq):
    slots, rest = [], []
    for i, word in enumerate(seq, 1):
        if {op[-1] for op in word}-{4}:
            rest.append(i)
        else:
            slots.append((len(word), 4-len({x for g in word for x in g[1:-1]}), i))
    return [r[-1] for r in sorted(slots)]+rest


def syntax(group):
    family, mode, engine = group.split("/")
    if family == "selectors":
        source = list(terms())
        order = rank_selectors(source)
    elif engine == "reversible":
        source = list(words(4))
        order = rank_gates(source)
    else:
        source = list(matchings(6+(mode == "direct")))
        order = rebuild(source, "ports", 4, mode)
    h = sha256()
    for row in source:
        h.update(canonical(row)+b"\n")
    return source, h.hexdigest(), {"original": list(range(1, len(source)+1)), "ports": order}


def truth(expr):
    if isinstance(expr, int):
        return [0xff00, 0xf0f0, 0xcccc, 0xaaaa, 0, 65535][expr]
    mask, yes, no = map(truth, expr)
    return mask & yes | (65535-mask) & no


def cells(expr, engine):
    if isinstance(expr, int):
        return expr
    ctrl, a, b = [cells(t, engine) for t in expr]
    menu = [1, 0, a, b]
    return [1, 1, ctrl, menu if engine == "IC-S" else [1, 0, menu, None]]


def gate_reading(p, mode):
    bits = [[*x[:4], *([0]*p["zero"]), x[-1]] for x in product((0, 1), repeat=5)]
    initial = [row.copy() for row in bits]
    for g in p["gates"]:
        match(g[0], "C"*(len(g)-2)+"X")
        match(len(set(g[1:])), len(g)-1)
        for row in bits:
            if all(row[v] for v in g[1:-1]):
                row[g[-1]] ^= 1
    return "".join("W" if any(y[4:-1]) else "X" if x[:4] != y[:4] else str(y[-1])
                   for x, y in zip(initial, bits, strict=True))


def check_row(group, term, row, old=None):
    family, mode, engine = group.split("/")
    data, core = row["observation"], row["core"]
    if old is not None:
        match(data, old)
    if family == "raw":
        if engine != "reversible":
            match(core, term)
        else:
            adapter = mode == "wrapped"
            match(core["zero"], int(adapter))
            expected = term+[["CX", 4, 5]]+term[::-1] if adapter else term
            match(core["gates"], expected)
    else:
        table = truth(term)
        observed = "".join(str(table >> i & 1 ^ y) for i in range(16) for y in (0, 1))
        match(data[3:5], [observed]*2)
        if engine != "reversible":
            match(core, cells(term, engine))
    if engine == "reversible":
        output = gate_reading(core, mode)
        match(data[3:5], [output]*2)
        gates = len(core["gates"])
        match(data[2], gates)
        match(data[5:], [[32*gates, gates, 5+core["zero"]]]*2)
    a, b = data[3:5]
    valid = a == b and not set(a)-set("01") and all(x != y for x, y in zip(a[::2], a[1::2]))
    match(data[0], int(a[::2][::-1], 2) if valid else None)


def oracle(addresses, triple, function):
    y, z, w = triple
    for j in addresses:
        y ^= (function >> j) & 1
        z ^= y if j & 4 else 0
        w ^= (y, j & 1)[1-z]
    return [y, z, w]


def tapes(streams, function):
    records = []
    wrong = 0
    for addresses in streams:
        inputs = [int(b) for v in addresses for b in format(v, "04b")]
        for seed in product(range(2), repeat=3):
            y = oracle(addresses, seed, function)
            wrong += tuple(oracle(addresses, y, function)) != seed
            records.append((inputs+y, inputs+list(seed)))
    return records, wrong


def gate_chain(core, row, inverse=False):
    tape = row[:-3]
    tail = [0]*core["zero"]+row[-3:]
    y = 4+core["zero"]
    suffix = [["CCX", 1, y, y+1], ["CX", 3, y+2], ["CCX", y+1, y, y+2],
              ["CCX", 3, y+1, y+2]]
    steps = core["gates"]+suffix
    for i in (reversed(range(0, len(tape), 4)) if inverse else range(0, len(tape), 4)):
        packet = tape[i:i+4]+tail
        for op in (reversed(steps) if inverse else steps):
            packet[op[-1]] ^= int(all(packet[w] for w in op[1:-1]))
        tape[i:i+4], tail = packet[:4], packet[4:]
        match(tail[:-3], [0]*core["zero"])
    return tape+tail[-3:]


def full_support(table):
    return all(any(((table >> i) ^ (table >> (i ^ m))) & 1 for i in range(16))
               for m in (1, 2, 4, 8))

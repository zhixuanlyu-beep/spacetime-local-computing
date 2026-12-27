"""Standalone M49 frame audit. Single-wire splice, closed-form interaction charges."""
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
from check_native import match
from check_observer_graphs import load, require
from delivery_oracle import digest, rank_selectors, terms, truth


def rewrite(record, a, b):
    kinds, edges = [list(x) for x in record]
    s, t = 3*a, 3*b
    match(edges[s], t)

    def pair(i, j):
        require(i != j, "bare cycle")
        edges[i] = j
        edges[j] = i

    def cell(kind):
        k = len(edges)
        edges.extend([-1, -1, -1])
        kinds.append(kind)
        return k

    if kinds[a] == kinds[b]:
        if kinds[a]:
            for i in (1, 2):
                j = 3-i if kinds[a] == 1 else i
                pair(edges[s+i], edges[t+j])
    else:
        if kinds[a] > kinds[b]:
            s, t = t, s
        if kinds[s//3] == 0:
            for i in (1, 2):
                pair(edges[t+i], cell(0))
        else:
            grid = [(cell(2), cell(1)) for _ in range(2)]
            for i, (d, g) in enumerate(grid):
                pair(edges[s+i+1], d)
                pair(edges[t+i+1], g)
            for i, j in product(range(2), repeat=2):
                pair(grid[i][0]+1+j, grid[j][1]+1+i)
    keep = [i for i in range(len(kinds)) if i not in (a, b)]
    remap = {3*j+s: 3*i+s for i, j in enumerate(keep) for s in range(3)}
    return [[kinds[i] for i in keep], [-1 if edges[i] < 0 else remap[edges[i]] for i in remap]]


def same_shape(start, goal):
    ks, es = start
    kt, et = goal
    match(len(ks), len(kt))
    mapped = {j: j for j, v in enumerate(ks) if v == -1}
    todo = list(mapped)
    for j in todo:
        k = mapped[j]
        match(ks[j], kt[k])
        for h in range(3):
            x, y = es[3*j+h], et[3*k+h]
            if min(x, y) < 0:
                match(x, y)
                continue
            match(x % 3, y % 3)
            if x//3 not in mapped:
                mapped[x//3] = y//3
                todo.append(x//3)
            match(mapped[x//3], y//3)
    match(sorted(mapped.values()), list(range(len(kt))))


def proof(case):
    states, ways, depths = [case["initial"]], [1], [0]
    count = 0
    for i, children in enumerate(case["edges"]):
        types, wires = states[i]
        required = {(j, wires[3*j]//3) for j in range(len(types))
                    if wires[3*j] > 3*j and not wires[3*j] % 3}
        match(list(sorted(required)), [(a, b) for a, b, _ in children])
        if not required:
            same_shape(states[i], case["goal"])
            match(depths[i], case["work"])
            count += ways[i]
        for a, b, dest in children:
            successor = rewrite(states[i], a, b)
            if dest == len(states):
                states.append(successor)
                ways.append(0)
                depths.append(1+depths[i])
            require(dest > i, "cycle")
            match(states[dest], successor)
            match(depths[dest], depths[i]+1)
            ways[dest] += ways[i]
    match(len(states), len(case["edges"]))
    match(digest(states), case["states"])
    match([len(states), count], [case["cuts"], case["orders"]])


def normal(word):
    if word == 0:
        return [[-1, 0], [-1, 3, -1, 1, -1, -1]]
    return [[-1, 1], [-1, 3, -1, 1, 5, 4]]


def literal(rep, value):
    # Port 1 is the only exterior. Encode the two directed arms explicitly.
    if rep == "S":
        return [[-1, 1, 1, 0], [-1, 3, -1, 1, 6, 7+value, 4,
                                9 if value else 5, 5 if value else 9, 7 if value else 8, -1, -1]]
    return [[-1, 1, 1, value, 1, 0],
            [-1, 3, -1, 1, 6, 13+value, 4, 9, 12, 7,
             11 if value else -1, 10 if value else -1, 8, 15 if value else 5,
             5 if value else 15, 13 if value else 14, -1, -1]]


def goal(rep, name, i):
    if name == "discard":
        return [[], []]
    if name == "decode":
        return normal(i)
    if name == "select":
        return literal(rep, (i >> 1 & 1) if i & 4 else i & 1)
    if name == "literal":
        return literal(rep, i)
    kinds, links = literal(rep, i)
    types = [-1, -1]
    out = [-1]*6
    for h in range(2):
        offset = 3*(len(types)-1)
        types.extend(kinds[1:])
        out[3*h+1] = offset+links[1]
        out.extend(-1 if y == -1 else 3*h+1 if y == 1 else y+offset for y in links[3:])
    return [types, out]


def price(term, rep):
    if isinstance(term, int):
        return 0 if term >= 4 else (64 if rep == "S" else 104)
    internal = sum(price(child, rep) for child in term)
    if rep == "S":
        return internal+96
    c, a, b = map(truth, term)
    unused = c & b | (65535-c) & a
    return internal+160+c.bit_count()+unused.bit_count()


def formula(rep, term):
    f = truth(term)
    # Sum directly over all 16 addresses using truth-table bit populations.
    if rep == "S":
        p = 1072+2*price(term, rep)
        return [f, p, 4*p+9088, 4*p+8080]
    p = 1664+2*price(term, rep)+6*f.bit_count()
    return [f, p, 4*p+15424, 4*p+13984]


def main():
    info = json.loads((ROOT/"benchmarks/M49-frames.json").read_text())
    reg = (ROOT/"experiments/m49_frames.json").read_bytes()
    match(sha256(reg).hexdigest(), info["protocol"])
    record = load("benchmarks/M49-frames.json.gz", info["raw_sha256"])
    plans = list(terms())
    old = json.loads(reg)
    trials = load("experiments/m49_first.json.gz", old["frozen_first"])
    prices = load("results/M49-delivery.json.gz", old["execution_raw"])
    for rep in ("S", "P"):
        items = record["proof"][rep]
        for name, cases in items.items():
            match(len(cases), 8 if name == "select" else 2)
            for i, case in enumerate(cases):
                proof(case)
                same_shape(case["goal"], goal(rep, name, i))
        rows = [formula(rep, term) for term in plans]
        require(rows == record["predicted"][rep], "closed form")
        key = "selectors/wrapped/IC-"+rep
        for i, sample in trials[key]["rows"].items():
            expected = rows[int(i)-1]
            match([x[0] for x in sample["observation"][5:]], [expected[1]]*2)
        for i, trial in prices["groups"][key]["tested"].items():
            for j, name in enumerate(("validation", "service"), 2):
                total = rows[int(i)-1][j]
                for run in trial[name]["orders"].values():
                    match([run["charges"][d] for d in ("forward", "reverse")], [total]*2)
        for name, order in (("original", range(1, len(rows)+1)), ("ports", rank_selectors(plans))):
            selected = {}
            for rank, i in enumerate(order, 1):
                selected.setdefault(rows[i-1][0], (rank, rows[i-1]))
            expected = {"distinct": len(selected), "last": max(j for j, _ in selected.values()),
                        "probe": 2*sum(v[1] for v in rows),
                        "validation": 4*sum(v[2] for _, v in selected.values()),
                        "service": 4*sum(v[3] for _, v in selected.values())}
            expected["total"] = expected["probe"]+expected["validation"]+expected["service"]
            match(expected, info["groups"][rep]["predicted"][name])
        print("M49 frames OK", rep, len(rows))


if __name__ == "__main__":
    main()

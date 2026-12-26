"""Rebuild the M34 observer tables and audit them in the Fourier basis."""
from argparse import ArgumentParser
from collections import Counter, defaultdict, deque
from functools import reduce
import gzip
import json
from math import gcd
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from stlocal.evidence import canonical, check, parse
from stlocal.readout_machine import make, registration, summary
from stlocal.spectral import transfer


def other_step(state, u, q, mark, cut):
    # No packet gate calls. Combine amplitude transfer in the occupied
    # eigenmodes, retaining *all* global phases rather than taking a quotient.
    blocks = defaultdict(dict)
    for k, p, g, e, a, b in state:
        blocks[k][p, g, e] = (a, b)
    out = sorted((k, p, g, e, x, y) for k, values in blocks.items()
                 for (p, g, e), (x, y) in transfer(values, k, u, q, mark, cut).items())
    scale = gcd(*(n for z in out for n in z[-2:]))
    return tuple((k, p, g, e, x//scale, y//scale) for k, p, g, e, x, y in out)


def reduced(bins):
    d = reduce(gcd, bins)
    return tuple(w//d for w in bins)


def distributions(state):
    joint = [0]*4
    for _, p, g, _, x, y in state:
        joint[p+2*g] += x*x+y*y
    a, b, c, d = joint
    return reduced(joint), reduced((a+c, b+d)), reduced((a+b, c+d))


VIEWS = ("joint", "p", "g")


def product(key, item, limit):
    clock, q, mark, cut = key.split("/")
    modes = range(4) if clock == "z" else (int(clock[1]),)
    start = tuple((k, 0, 0, 0, 1, 0) for k in modes)
    queue, seen = deque([(start, (0, 0, 0))]), set()
    while queue:
        state, indices = queue.popleft()
        if (state, indices) in seen:
            continue
        if len(seen) >= limit:
            raise OverflowError("independent product budget")
        seen.add((state, indices))
        rows = [item[v][j] for v, j in zip(VIEWS, indices, strict=True)]
        if tuple(tuple(row[0]) for row in rows) != distributions(state):
            raise ValueError(f"observations disagree at {key} {indices}")
        for u in (0, 1):
            queue.append((other_step(state, u, int(q), mark, cut),
                          tuple(row[1+u] for row in rows)))
    for i, view in enumerate(VIEWS):
        if {z[i] for _, z in seen} != set(range(len(item[view]))):
            raise ValueError("unreachable table state")
    return len(seen)


def partition(tables, data):
    """Independently refine across the disjoint union of all labelled tables."""
    groups, states = defaultdict(set), {}
    for name, table in tables.items():
        for i, (out, a, b) in enumerate(table):
            groups[tuple(out)].add((name, i))
            states[name, i] = (name, a), (name, b)
    blocks = list(groups.values())
    depths = []
    while True:
        part = {s: k for k, block in enumerate(blocks) for s in block}
        depths.append({name: part[name, 0] for name in tables})
        next_blocks = []
        for block in blocks:
            split = defaultdict(set)
            for s in block:
                a, b = states[s]
                split[part[a], part[b]].add(s)
            next_blocks.extend(split.values())
        if len(next_blocks) == len(blocks):
            break
        blocks = next_blocks
    for block in blocks:
        if len({name for name, _ in block}) != len(block):
            raise ValueError("behaviorally redundant table")
    groups = defaultdict(set)
    for name in tables:
        groups[part[name, 0]].add(name)
    if {frozenset(g) for g in groups.values()} != {frozenset(g) for g in data["groups"]}:
        raise ValueError("interface equivalence was misclassified")
    count = 0
    for j, (a, *_) in enumerate(data["groups"]):
        for b, *_ in data["groups"][:j]:
            word = data["witnesses"][a+" "+b]
            out = []
            for title in (a, b):
                row = tables[title][0]
                for ch in word:
                    row = tables[title][row[1+int(ch)]]
                out.append(row[0])
            bound = next(k for k, ids in enumerate(depths) if ids[a] != ids[b])
            if out[0] == out[1] or len(word) != bound:
                raise ValueError("invalid or non-minimal separating word")
            count += 1
    check(count, len(data["witnesses"]))
    return count


def records(table, expected):
    # Explicit fair branching after *every* retained readout. Histories with
    # different records contribute probabilities instead of amplitudes.
    todo = deque([(0, 0, (1, 0, 0, 0))])
    seen = set()
    while todo:
        i, n, perm = todo.popleft()
        if (i, n, perm) in seen:
            continue
        seen.add((i, n, perm))
        key = str(n) if n < 2 else "n>=2,mod4="+str(n % 4)
        cur = table[i][0]
        x = [v*sum(perm)-w*sum(cur) for v, w in zip(cur, perm, strict=True)]
        check({"support": sum(v > 0 for v in cur), "joint": any(x),
               "p": bool(x[1]+x[3]), "g": bool(x[2]+x[3])}, expected["classes"][key])
        for u in range(2):
            weights = [0]*4
            for j, weight in enumerate(perm):
                for p in range(2):
                    weights[p+2*(u ^ p ^ (j//2))] += weight
            todo.append((table[i][1+u], n+1 if n < 5 else 2, reduced(weights)))
    check(len(seen), expected["pairs"])


def audit(data):
    cfg = registration()
    stats = Counter()
    for name, machine in data["devices"].items():
        stats["spectral_pairs"] += product(name, machine, cfg["max_independent_pairs_per_setting"])
    for view in VIEWS:
        stats[view+"_witnesses"] = partition({k: m[view] for k, m in data["devices"].items()},
                                            data["views"][view])
    if data["record"]:
        records(data["devices"]["k1/0/off/none"]["joint"], data["record"])
    return dict(stats)


def main():
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    data = make()
    info = {**summary(data), "checks": audit(data)}
    dest = ROOT / "benchmarks/M34-observers.json"
    archive = dest.with_suffix(".json.gz")
    if args.write:
        archive.write_bytes(gzip.compress(canonical(data), mtime=0))
        dest.write_text(json.dumps(info, indent=2, sort_keys=True)+"\n", encoding="utf-8")
    check(parse(dest.read_bytes()), info)
    if gzip.decompress(archive.read_bytes()) != canonical(data):
        raise ValueError("archived observers differ")
    print("verified", info["views"], info["checks"], "unresolved", info["unresolved"])


if __name__ == "__main__":
    main()

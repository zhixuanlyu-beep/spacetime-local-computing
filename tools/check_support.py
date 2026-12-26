"""Post-primary M35 arity check. Larger widths are not an exhaustive census."""
from argparse import ArgumentParser
from collections import Counter
import gzip
from hashlib import sha256
from itertools import combinations, permutations, product
import json
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stlocal.edition import spec
from stlocal.evidence import canonical, check, parse
from stlocal.interaction import Circuit, D, G
from stlocal.logic import bit_rows
from stlocal.native import leaves, trees
from stlocal.native_search import probe
from tools.check_native import inputs

REGISTRATION = "424731a5c2ae7eaf076c858b56ad1cdbe6ab991ee312805a746a747871ab5cb7"


def isolate(rep):
    """Literal, no fanout, individual decoder. No connection to the trunk."""
    frame = Circuit.__new__(Circuit)
    frame.rep, frame.outputs = rep, 1
    frame.kinds, frame.wires, frame.inputs = [-1], [-1]*3, []
    frame.decode(frame.literal(None), 1)
    frame.validate()
    rows = []
    for value, name in product(range(2), ("fifo", "lifo")):
        result = frame.run((value,), policy=name)
        check(result.outputs, (value,))
        rows.append([value, name, result.interactions, result.peak])
    return {"runs": rows, "work": max(r[2] for r in rows), "space": max(r[3] for r in rows)}


def columns(n):
    return [sum(bit << i for i, bit in enumerate(col)) for col in zip(*bit_rows(n), strict=True)]


def prediction(n, mode, engine):
    ones = (1 << (1 << n))-1
    x = columns(n)
    if mode == "direct":
        return {0, ones, *x} if engine == "IC-S" else {0}
    result = {0, ones, *x}
    if engine == "IC-S":
        result.update(ones ^ a for a in x)
        for a, b in combinations(x, 2):
            result.update((a & b, a | b, a & ~b, b & ~a, a | (ones ^ b), b | (ones ^ a)))
        result.update((a & b) | (~a & c) for a, b, c in permutations(x, 3))
        check(len(result), n**3+n+2)
    return result


def rename(tree, mapping):
    if type(tree) is int:
        return mapping[tree]
    k, p, a, b = tree
    return k, p, rename(a, mapping), rename(b, mapping)


def triple(n, active):
    cols = set(active)
    if len(cols) > 3 or n < 3:
        raise ValueError("too many source names")
    for i in range(n):
        if len(cols) == 3:
            break
        cols.add(i)
    return sorted(cols)


def reduced(n, tree, reference, samples):
    chosen = triple(n, [i for i in leaves(tree) if i < n])
    remap = {old: new for new, old in enumerate(chosen+list(range(n, n+3)))}
    compressed = reference[rename(tree, remap)]
    # Restrict each full row, including the dirty target, in source order.
    return compressed, tuple(8*row[chosen[0]]+4*row[chosen[1]]+2*row[chosen[2]]+row[n]
                             for row in samples)


def project(n, tree, result, reference, samples):
    row, mapping = reduced(n, tree, reference, samples)
    check(result[0] is None, row[0] is None)
    disagreement = 0
    for new, old in zip(result[3:5], row[3:5], strict=True):
        lifted = "".join(old[j] for j in mapping)
        if new != lifted:
            if row[0] is not None:
                raise ArithmeticError("changed valid response")
            for a, b in zip(new, lifted, strict=True):
                if a != b:
                    if a in "01" or b in "01":
                        raise ArithmeticError("changed individual success")
                    disagreement += 1
    return disagreement


def candidates(m):
    for k in range(3):
        yield from trees(m, k)


def witnesses(n, mode, engine, reference):
    x = columns(n)
    ones = (1 << (1 << n))-1
    if mode == "direct":
        yield 0, n
        if engine == "IC-S":
            first = {}
            for tree, result in reference.items():
                if result[0] is not None:
                    first.setdefault(result[0], tree)
            yield ones, rename(first[255], [0, 1, 2, n, n+1, n+2])
            for i, truth in enumerate(x):
                cols = triple(n, [i])
                yield truth, rename(first[columns(3)[cols.index(i)]], cols+[n, n+1, n+2])
    else:
        symbols = x+[0, ones]
        seen = set(symbols)
        for i, truth in enumerate(symbols):
            yield truth, i
        if engine == "IC-S":
            for a, b, c in product(range(n+2), repeat=3):
                value = (symbols[a] & symbols[b]) | (~symbols[a] & symbols[c])
                if value not in seen:
                    seen.add(value)
                    yield value, (G, 1, a, (G, 0, b, c))


def sample(n, mode):
    m = n+2+int(mode == "direct")
    rng = Random(35090+n+100*int(mode == "direct"))
    yield from range(m)
    for k, p in product((G, D), range(3)):
        yield k, p, rng.randrange(m), rng.randrange(m)
    for k, p, side, j, q in product((G, D), range(3), range(2), (G, D), range(3)):
        a, b, c = (rng.randrange(m) for _ in range(3))
        if side:
            yield k, p, (j, q, a, b), c
        else:
            yield k, p, a, (j, q, b, c)


def new(n, mode, engine, reference):
    checked, picked, inputs = set(), [], tuple(bit_rows(n+1))
    limits = spec("M27")["limits"]
    errors = Counter()
    for value, tree in witnesses(n, mode, engine, reference):
        row = probe(n, tree, engine, mode, inputs, limits)
        check(row[0], value)
        checked.add(value)
        picked.append(row)
    expected = prediction(n, mode, engine)
    if checked != expected or len(checked) != len(picked):
        raise ArithmeticError("incomplete witness family")
    count = 0
    for tree in sample(n, mode):
        row = probe(n, tree, engine, mode, inputs, limits)
        count += 1
        picked.append(row)
        errors["reason_changes"] += project(n, tree, row, reference, inputs)
        errors["rejected"] += int(row[0] is None)
    return {"witnesses": len(checked), "syntax_sample": count, "projection": dict(errors),
            "probes": len(picked)*2*len(inputs), "max_actions": max(v[i][1] for v in picked for i in (5, 6)),
            "peak": max(v[i][2] for v in picked for i in (5, 6)),
            "outcomes": sha256(canonical(picked)).hexdigest()}


def measure():
    source = (ROOT/"experiments/m35_support.json").read_bytes()
    check(sha256(source).hexdigest(), REGISTRATION)
    cfg = parse(source)
    result, data = inputs()
    report = parse((ROOT/"results/M35.json").read_bytes())
    data4 = gzip.decompress((ROOT/"results/M35-orders.json.gz").read_bytes())
    check(sha256(data4).hexdigest(), report["raw_sha256"]["M35-orders.json.gz"])
    fourth = parse(data4)
    sections = {}
    for mode, engine in product(("direct", "wrapped"), ("IC-S", "IC-P")):
        rows2 = data["2/"+mode][engine]["rows"]
        rows3 = data["3/"+mode][engine]["rows"]
        rows4 = fourth[f"4/{mode}/{engine}"]["rows"]
        domain = dict(zip(candidates(5+int(mode == "direct")), rows3, strict=True))
        for n, rows in ((2, rows2), (3, rows3), (4, rows4)):
            actual = {r[0] for r in rows if r[0] is not None}
            if actual != prediction(n, mode, engine):
                raise ValueError("primary family mismatch")
            if any(set(row[3]+row[4]) & set("TS") for row in rows):
                raise ValueError("cutoff prevents inference")
        samples = tuple(bit_rows(5))
        changed = sum(project(4, tree, row, domain, samples)
                      for tree, row in zip(candidates(6+int(mode == "direct")), rows4, strict=True))
        active = [r[i] for r in rows3 if r[0] is not None for i in (5, 6)]
        work, space = max(r[1] for r in active), max(r[2] for r in active)
        idle = isolate(engine[-1])
        ceiling = 3+min((512-work)//idle["work"], (512-space)//idle["space"])
        extensions = {str(n): new(n, mode, engine, domain) for n in cfg["new_widths"]}
        sections[mode+"/"+engine] = {
            "idle": idle, "active_actions": work, "active_peak": space, "safe_through": ceiling,
            "width4_candidates": len(rows4), "different_reasons": changed, "extensions": extensions}
        print(mode, engine, ceiling, [v["witnesses"] for v in extensions.values()], flush=True)
    failed = data["2/direct"]["IC-S"]["first"]["12"]["contexts"]["and"]
    check(failed["errors"], {"fifo": "IC did not recover", "lifo": "IC did not recover"})
    return {"registration": REGISTRATION, "panels": sections}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    data = measure()
    path = ROOT/"benchmarks/M35-support.json"
    if args.write:
        path.write_text(json.dumps(data, sort_keys=True, indent=2)+"\n", encoding="utf-8")
    check(parse(path.read_bytes()), data)
    print("M35 support audit complete")


if __name__ == "__main__":
    main()

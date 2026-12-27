"""Verify M42 on signed coordinates alone and replay all original gate lists."""
from collections import Counter
from fractions import Fraction
import json
from math import gcd, lcm
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
from check_active import fingerprint
from check_observer_graphs import load, require
from check_predictive import circuit, det, index
from sector_model import combined


def invert(action):
    result = [None]*len(action)
    for i, (j, sign) in enumerate(action):
        require(sign == 1 or sign == -1, "sign")
        require(0 <= j < len(action) and result[j] is None, "permutation")
        result[j] = (i, sign)
    return tuple(result)


def compose(left, right):
    return tuple((right[j][0], sign*right[j][1]) for j, sign in left)


def pull(row, action):
    result = [0]*len(row)
    for x, (target, sign) in zip(row, action, strict=True):
        result[target] += x*sign
    return tuple(result)


def contrasts(basis, limit):
    """Reconstruct the splitting on signed coordinates, without the rational matrices."""
    n = len(basis["rows"])
    require(n == basis["rank"], "expected dimension-tight representation")
    x, y = [tuple(map(tuple, p)) for p in basis["moves"]]
    relative = compose(y, invert(x))
    identity = tuple((j, 1) for j in range(n))
    sequence = [identity]
    for _ in range(limit["order"]):
        sequence.append(compose(sequence[-1], relative))
        if sequence[-1] == identity:
            break
    h = len(sequence)-1
    require(sequence[-1] == identity and h % 2 == 0 and h == basis["order"], "relative order")
    family, words = [sequence[h//2]], [""]
    for i, op in enumerate(family):
        require(compose(op, op) == identity, "order two")
        for g in family[:i]:
            require(compose(g, op) == compose(op, g), "commuting family")
        for j, action in enumerate((x, y)):
            element = compose(action, compose(op, invert(action)))
            if element not in family:
                require(len(family) < limit["conjugates"], "conjugate cap")
                family.append(element)
                words.append(words[i]+str(j))
    require(words == basis["conjugators"], "conjugate witnesses")
    rows = [[0]*n for _ in range(basis["bins"])]
    parts = []
    for label, coord, sign in basis["pieces"]:
        rows[label][coord] += sign
        parts.append((label, tuple(sign*int(k == coord) for k in range(n))))
    pending = list((j, tuple(row)) for j, row in enumerate(rows) if any(row))
    for op in family:
        nxt = []
        for j, row in pending:
            second = pull(row, op)
            for sign in (1, -1):
                r = tuple(Fraction(a+sign*b, 2) for a, b in zip(row, second))
                if any(r):
                    nxt.append((j, r))
        pending = nxt
    require(Counter(pending) == Counter(parts), "projected components")
    live = {j for _, j, _ in basis["pieces"]}
    for _ in range(n):
        after = live | {p[j][0] for p in (x, y) for j in live}
        if after == live:
            break
        live = after
    require(len(live) == n, "unused signal")

    def oriented(r):
        return r if next(v for v in r if v) > 0 else tuple(-v for v in r)
    seen = {oriented(tuple(row)) for row in rows if any(row)}
    queue = list(seen)
    for source in queue:
        if len(queue) > limit["orbit"]:
            break
        for action in (x, y):
            key = oriented(pull(source, action))
            if key not in seen:
                seen.add(key)
                queue.append(key)
    require((len(seen) if len(seen) <= limit["orbit"] else None) == basis["unsplit"],
            "unsplit orbit")


def check_values(basis, table, model):
    """Lift the mixed graph using only the initial signed vector and both permutations."""
    units = [None]*len(basis["rows"])
    first = [Fraction(*x) for x in basis["initial"]]
    den = lcm(*(x.denominator for x in first))
    initial = tuple(int(den*x) for x in first)
    actions = basis["moves"]
    for block in basis["blocks"]:
        items = block["indices"]
        require(items == sorted(set(items)), "repeated indices")
        group = {items[0]}
        while True:
            nex = group | {a[k][0] for a in actions for k in group}
            if nex == group:
                break
            group = nex
        require(sorted(group) == items, "orbit partition")
        quantum = gcd(*(initial[k] for k in items))
        require(quantum and Fraction(quantum, den) == Fraction(*block["unit"]), "wrong unit")
        width = (max(abs(initial[k]) for k in items)//quantum).bit_length()
        require(width == block["bits"], "rail width")
        for i in group:
            require(units[i] is None, "duplicate component")
            units[i] = (quantum, width)
    n = len(table)
    signed = [None]*n
    signed[0] = initial
    bins = basis["bins"]
    for i, (out, a, b) in enumerate(table):
        current = signed[i]
        require(current is not None, "unreached state")
        for u, dst in enumerate((a, b)):
            values = tuple(s*current[j] for j, s in actions[u])
            if signed[dst] is None:
                signed[dst] = values
            else:
                require(signed[dst] == values, "inconsistent propagation")
        for label in range(bins):
            measured = sum(v*(-1)**((k & label).bit_count()) for k, v in enumerate(out))
            projected = sum(s*current[j] for l, j, s in basis["pieces"] if l == label)
            require(measured*den == projected*sum(out), "mixed Walsh observation")
    # Independent prefix minor spans the original learned space. Check
    # its image without multiplying the learned update matrices.
    minor = []
    for p in model["prefixes"]:
        row = []
        for z, j in model["probes"]:
            bins_out = table[index(table, p+z)][0]
            row.append(Fraction(bins_out[j], sum(bins_out)))
        ref = signed[index(table, p)]
        for i, (d, coeff) in enumerate(basis["rows"]):
            require(sum(c*v for c, v in zip(coeff, row)) == Fraction(d*ref[i], den),
                    "observation coordinate")
        minor.append(ref)
    if nrows := len(minor):
        # An unsplit representation can have more columns than its rank.
        require(nrows == basis["rank"] <= len(minor[0]), "signed dimensions")
        if nrows < len(minor[0]):
            minor = [[sum(a*b for a, b in zip(x, y, strict=True)) for x in minor] for y in minor]
    require(minor and det(minor) != 0, "singular signed images")
    cells = []
    for j, (unit, width) in enumerate(units):
        for sign in (1, -1):
            column = [max(0, sign*v[j]//unit) for v in signed]
            require(max(column) < 1 << width, "storage")
            cells.extend([x >> k & 1 for x in column] for k in range(width))
    return cells


def main():
    report = json.loads((ROOT / "results/M42.json").read_bytes())
    cfg = json.loads((ROOT / "experiments/m42.json").read_bytes())
    data = load("results/M42-switches.json.gz", report["raw_sha256"]["M42-switches.json.gz"])
    prior = json.loads((ROOT / "results/M41.json").read_bytes())
    guesses = load("experiments/m41_guesses.json.gz", prior["result"]["frozen"])
    require(set(data["cases"]) == set(guesses) and len(guesses) == 36, "coverage")
    total, seen = Counter(), set()
    for key, case in data["cases"].items():
        name, view = key.rsplit("/", 1)
        basis = case["basis"]
        contrasts(basis, cfg["limits"])
        _, table = combined(name, view, {"sector": 8192, "product": 65536})
        require(fingerprint([view, table]) == case["behavior"], "terminal reference")
        model = guesses[key]["repair128"]["trial"]["model"]
        cells = check_values(basis, table, model)
        bill = case["hardware"]
        word = data["programs"][bill["graph"]]
        seen.add(bill["graph"])
        circuit(model, bill, cells, table, word, case["output_den"], bits=1)
        total.update(gates=len(word["word"]), wires=word["width"], states=len(cells),
                     rows=2*len(table), interfaces=1)
        print("verified", key, len(cells), bill["gates"], flush=True)
    require(seen == set(data["programs"]), "graph coverage")
    summary = report["result"]["groups"]["all"]["hardware"]
    for label in ("wires", "gates"):
        require(total[label] == summary[label], "prices")
    require(total["rows"] == summary["rows_per_order"] and total["states"] == summary["state"],
            "rows and storage")
    print("M42 OK", dict(sorted(total.items())))


if __name__ == "__main__":
    main()

"""Independent rational Hankel and gate validation on the mixed M40 tasks.

This verifier uses only the standard library and other standalone checkers.
It packs equations in a radix greater than the largest possible residual.
"""
from collections import Counter
from fractions import Fraction
import json
from math import gcd, lcm
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from check_active import fingerprint
from check_bundles import pack, packet_planes
from check_observer_graphs import equation, load, require
from sector_model import combined


def index(table, word):
    i = 0
    for c in word:
        i = table[i][1+int(c)]
    return i


def det(rows):
    """Ordinary rational elimination. No dependence on integer Bareiss code."""
    a = [list(map(Fraction, r)) for r in rows]
    value = Fraction(1)
    for i in range(len(a)):
        k = next((j for j in range(i, len(a)) if a[j][i]), None)
        if k is None:
            return Fraction(0)
        if i != k:
            a[k], a[i] = a[i], a[k]
            value = -value
        value *= a[i][i]
        for j in range(i+1, len(a)):
            if a[j][i]:
                ratio = a[j][i]/a[i][i]
                for c in range(i, len(a)):
                    a[j][c] -= ratio*a[i][c]
    return value


def scaled(values, d):
    return [v*(d//sum(values)) for v in values]


def replay(trial, table, limits, depth, repairs=(), checker=None, *, checkpoint=None):
    """Recreate the observation order, including early rank stops."""
    ask_log, calls = {}, 0
    short = lambda w: (len(w), w)
    p = {bin(i)[3:] for i in range(1, 1 << (depth+1))}
    s = p.copy()

    def ask(word):
        nonlocal calls
        calls += 1
        if word not in ask_log:
            if checkpoint is not None:
                checkpoint(calls, ask_log, history, word)
            ask_log[word] = table[index(table, word)][0]
        return ask_log[word]

    history, last, used = [], -1, 0
    count = len(ask(""))
    scale = lcm(*(sum(r[0]) for r in table))
    while True:
        basis, pivots, raw = [], [], []
        right = sorted(s, key=short)
        for w in sorted(p, key=short):
            row = [z for suffix in right for z in scaled(ask(w+suffix), scale)]
            for k, v in zip(pivots, raw, strict=True):
                if row[k]:
                    a, b = v[k], row[k]
                    row = [a*x-b*y for x, y in zip(row, v, strict=True)]
                    g = gcd(*row)
                    if g > 1:
                        row = [x//g for x in row]
            col = next((i for i, x in enumerate(row) if x), None)
            if col is not None:
                basis.append(w)
                pivots.append(col)
                raw.append(row)
                if len(basis) > limits["rank"]:
                    break
        probes = [(right[c//count], c % count) for c in pivots]
        if len(basis) > limits["rank"]:
            reason = "rank"
            break
        history.append({"rows": len(p), "suffixes": len(s), "rank": len(basis),
                        "queries": len(ask_log)})
        if last == len(basis):
            for w in basis:
                for digit in ("", "0", "1"):
                    for z, _ in probes:
                        ask(w+digit+z)
            if used < len(repairs):
                item = repairs[used]
                checker(item, basis, probes, ask_log, ask, scale)
                used += 1
                p.update(w+item["u"] for w in basis)
                s.update(item["u"]*i+item["suffix"] for i in range(1, item["power"]))
                continue
            reason = None
            break
        p.update(w+u for w in basis for u in "01")
        s.update(u+z for z, _ in probes for u in "01")
        last = len(basis)
    require(used == len(repairs) and history == trial["history"], "rank progress")
    require(fingerprint(list(ask_log.items())) == trial["transcript"], "observation digest")
    require(len(ask_log) == trial["queries"] and trial["requests"] == calls and
            sum(map(len, ask_log)) == trial["symbols"] and max(map(len, ask_log)) == trial["longest"],
            "queries")
    minor = [[scaled(ask_log[w+z], scale)[j] for z, j in probes] for w in basis]
    require(det(minor) != 0, "purportedly independent observations")
    if reason is None and "limit" in trial:
        if any(not det([[scaled(ask_log[w+bit+z], scale)[j] for z, j in probes] for w in basis])
               for bit in "01"):
            reason = "singular"
    require(reason == trial.get("limit"), "budget or singularity")
    if reason is None:
        m = trial["model"]
        require(basis == m["prefixes"] and list(map(list, probes)) == m["probes"], "basis")
        require(lcm(*(sum(row) for row in ask_log.values())) == m["scale"], "learning grid")
    return basis, probes


def certify(model, proof, table):
    scale = model["scale"]
    require(all(scale % sum(x[0]) == 0 for x in table), "insufficient precision")
    outputs = [scaled(x[0], scale) for x in table]
    coords = []
    for suffix, j in model["probes"]:
        col = [v[j] for v in outputs]
        for c in reversed(suffix):
            col = [col[x[int(c)+1]] for x in table]
        coords.append(col)
    require([v[0] for v in coords] == model["initial"], "initial embedding")
    rows = [index(table, w) for w in model["prefixes"]]
    rank = len(coords)
    matrix = [[v[i] for v in coords] for i in rows]
    value = det(matrix)
    require(value != 0 and value == proof["scaled_minor"] and proof["rank"] == rank
            and value/scale**rank == Fraction(*proof["minor"]), "rank certificate")
    require(proof["minor_rows"] == rows and len(set(rows)) == rank, "minor selection")
    # A row residual has magnitude <= scale * (sum(abs(a)) + denominator).
    # If sum_i residual[i]*base**i vanishes, reduction mod base forces the
    # lowest residual to vanish. Repeat. Negative coefficients are allowed.
    maps = [model["output"], *model["moves"], *model["inverse"]]
    maximum = scale*max(sum(map(abs, a))+d for fs in maps for d, a in fs)
    stride = (maximum.bit_length()+7)//8
    codes = [i.to_bytes(stride, "little") for i in range(scale+1)]

    def pack_col(col):
        return int.from_bytes(b"".join(codes[i] for i in col), "little")

    def check_forms(forms, before, after):
        for (d, a), col in zip(forms, after, strict=True):
            require(d > 0 and sum(x*y for x, y in zip(before, a, strict=True)) == d*col,
                    "packed equation")

    current = [pack_col(v) for v in coords]
    check_forms(model["output"], current, [pack_col(v) for v in zip(*outputs)])
    for bit in (0, 1):
        following = [pack_col(col[i[bit+1]] for i in table) for col in coords]
        check_forms(model["moves"][bit], current, following)
        check_forms(model["inverse"][bit], following, current)
    return coords


def circuit(model, record, coords, table, code, denominator, *, bits=None):
    gates = code["word"]
    n = len(table)
    if bits is None:
        bits = model["scale"].bit_length()
    k, readout = len(coords)*bits, len(table[0][0])*denominator.bit_length()
    size = 1+code["scratch"]+k+readout
    require(size == code["width"] == record["wires"] and record["state"] == k
            and record["accumulator"] == readout, "register layout")
    require(fingerprint([size, code["scratch"], gates]) == record["graph"], "binding")
    depths, lengths = [0]*size, [0]*size
    for g in gates:
        require(g[0] in ("X", "CX", "CCX") and len(g[0])+1 == len(g), "operation")
        require(len(set(g[1:])) == len(g)-1 and all(0 <= i < size for i in g[1:]), "ports")
        require(g[-1] and all(x < size-readout for x in g[1:-1]), "dirty target")
        depth = 1+max(depths[i] for i in g[1:])
        for i in g[1:]:
            depths[i] = depth
            lengths[i] += 1
    require(max(depths) == record["depth"] and size+sum(lengths) == record["contacts"]
            and record["cursor_bits"] == sum((i+1).bit_length() for i in lengths), "graph prices")
    require(len(gates) == record["gates"] == sum(record["breakdown"].values()), "work")
    packets = [pack(row[0], denominator) for row in table]
    for col in reversed(coords):
        packets = [(x << bits) | y for x, y in zip(packets, col, strict=True)]
    packets = [i << (code["scratch"]+1) for i in packets]
    require(packets[0].bit_count() == record["preparation_x"], "initial X gates")
    state = packet_planes(packets, size)
    start = [x | (x << n) for x in state]
    goal = packet_planes([packets[row[u]] for u in (1, 2) for row in table], size)
    start[0] = goal[0] = ((1 << n)-1) << n
    mask = (1 << (2*n))-1
    for i in range(size-readout, size):
        pad = (mask//3) << (i % 2)
        start[i] ^= pad
        goal[i] ^= pad
    current = start.copy()
    for g in gates:
        equation(current, g, mask)
    require(goal == current, "arithmetic with dirty public input")
    for g in reversed(gates):
        equation(current, g, mask)
    require(start == current, "dirty inverse")


def main():
    data = json.loads((ROOT / "results/M40.json").read_bytes())
    cfg = json.loads((ROOT / "experiments/m40.json").read_bytes())
    raw = load("results/M40-predictors.json.gz", data["raw_sha256"]["M40-predictors.json.gz"])
    batch = load("experiments/m40_guesses.json.gz", data["result"]["frozen"])
    require(set(raw["cases"]) == set(batch) and len(batch) == 36, "task coverage")
    counts, seen = Counter(), set()
    for key, record in raw["cases"].items():
        name, view = key.rsplit("/", 1)
        _, table = combined(name, view, {"sector": 8192, "product": 65536})
        require(len(table) == record["minimal"] and fingerprint([view, table]) == record["behavior"],
                "mixed reference")
        for h in cfg["depths"]:
            trial = batch[key][str(h)]
            result = record["grades"][str(h)]
            replay(trial, table, cfg["limits"], h)
            counts["queries"] += trial["queries"]
            counts["depth"+str(h)+"_"+trial.get("limit", "exact")] += 1
            if "limit" in trial:
                require(result["reason"] == trial["limit"], "failure")
                continue
            require(result["result"] == "exact" and not trial["training_errors"], "unexpected grade")
            model = trial["model"]
            coords = certify(model, result, table)
            if h == data["result"]["primary"]:
                cost = record["hardware"]
                require(cost["status"] == "compiled", "no exported graph")
                code = raw["programs"][cost["graph"]]
                seen.add(cost["graph"])
                circuit(model, cost, coords, table, code, record["output_den"])
                counts["rows"] += 2*len(table)
                counts["gates"] += cost["gates"]
                counts["wires"] += cost["wires"]
        print("verified", key, flush=True)
    require(set(raw["programs"]) == seen, "graph coverage")
    report = data["result"]["groups"]["all"]
    for label in ("wires", "gates"):
        require(counts[label] == report["comparison"]["cache"]["linear"][label], "total")
    print("M40 OK", dict(sorted(counts.items())))


if __name__ == "__main__":
    main()

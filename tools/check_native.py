"""Re-enumerate the M27 port choices and recompute reversible candidates in bit planes.

Uses only the standard library. No compiler, native reducer or search imports.
"""
from collections import Counter
import gzip
from hashlib import sha256
from itertools import combinations, permutations, product
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def canonical(data):
    return json.dumps(data, separators=(",", ":"), sort_keys=True).encode()


def match(left, right):
    if left != right:
        raise ValueError(f"native reconstruction differs: {str(left)[:70]} vs {str(right)[:70]}")


def inputs():
    doc = json.loads((ROOT/"results/M27.json").read_bytes())
    name = "M27-native.json.gz"
    data = gzip.decompress((ROOT/"results"/name).read_bytes())
    match(sha256(data).hexdigest(), doc["raw_sha256"][name])
    return doc["result"], json.loads(data)


def matchings(m):
    """Enumerate directly by the outer and inner ends of the intercell wire."""
    yield from range(m)
    labels = (1, 2)
    terminals = range(m)
    for k, top, a, b in product(labels, range(3), terminals, terminals):
        yield [k, top, a, b]
    for k, top in product(labels, range(3)):
        # Top is the output-facing port. The connecting wire occupies the
        # higher remaining port first, then the lower one. No recursive calls.
        for a, j, inner, b, c in product(terminals, labels, range(3), terminals, terminals):
            yield [k, top, a, [j, inner, b, c]]
        for j, inner, a, b, c in product(labels, range(3), terminals, terminals, terminals):
            yield [k, top, [j, inner, a, b], c]


def words(n):
    wires = range(n+1)
    choices = [["X", t] for t in wires]
    choices.extend(["CX", a, t] for a, t in permutations(wires, 2))
    choices.extend(["CCX", a, b, t] for a, b in combinations(wires, 2)
                   for t in wires if t not in (a, b))
    for size in range(4):
        for word in product(choices, repeat=size):
            yield list(word)


def columns(n):
    return [sum(((x >> b) & 1) << x for x in range(2 << n)) for b in range(n, -1, -1)]


def reversible_signals(n, mode, candidate, initial):
    ones = (1 << (2 << n))-1
    bits = initial.copy()
    if mode == "wrapped":
        bits[-1] = 0
    for op in candidate:
        active = ones
        for wire in op[1:-1]:
            active &= bits[wire]
        bits[op[-1]] ^= active
    if mode == "wrapped":
        # Inverting the prefix restores all n+1 input lanes.
        result, damage = bits[-1] ^ initial[-1], 0
    else:
        result, damage = bits[-1], 0
        for i in range(n):
            damage |= bits[i] ^ initial[i]
    return "".join("X" if damage >> j & 1 else str(result >> j & 1) for j in range(2 << n))


def reference(n, truth, context):
    names = ("alone", "and", "xor")
    if context not in names:
        raise ValueError("unknown context")
    outputs = []
    wrong = 0
    for j in range(1 << n):
        x = list(map(int, format(j, f"0{n}b")))
        flip = truth >> j & 1
        for y in (0, 1):
            new = y ^ flip
            if context == "alone":
                outputs.append(x+[new])
            else:
                for z in (0, 1):
                    g = (x[0] & new) if context == "and" else (x[0] ^ new)
                    outputs.append(x+[new, z ^ g])
                    wrong += flip if context == "xor" else (x[0] & flip)
    return sha256(canonical(outputs)).hexdigest(), wrong


def verify_panel(n, mode, engine, panel, raw):
    summary = panel["discovery"]
    gates = engine == "reversible"
    source = words(n) if gates else matchings(n+2+int(mode == "direct"))
    syntax, first, counts = sha256(), {}, Counter()
    initial = columns(n)
    for rank, (candidate, row) in enumerate(zip(source, raw["rows"], strict=True), 1):
        syntax.update(canonical(candidate)+b"\n")
        truth, status, size, fifo, lifo, a, b = row
        match(len(fifo), 2 << n)
        match(len(lifo), 2 << n)
        if gates:
            bits = reversible_signals(n, mode, candidate, initial)
            match((fifo, lifo), (bits, bits))
            match(size, len(candidate) if mode == "direct" else 2*len(candidate)+1)
            match(a, [size*(2 << n), size, n+1+int(mode == "wrapped")])
            match(b, a)
        legal = (fifo == lifo and set(fifo).issubset({"0", "1"})
                 and all(fifo[j:j+2] in ("01", "10") for j in range(0, len(fifo), 2)))
        match(legal, status == "ok")
        if legal:
            value = int(fifo[::2][::-1], 2)
            match(value, truth)
            counts[str(value)] += 1
            if truth not in first:
                first[truth] = rank
                witness = raw["first"][str(value)]
                match(witness["core"], candidate)
                match(set(witness["contexts"]), {"alone", "and", "xor"})
                for label, item in witness["contexts"].items():
                    digest, wrong = reference(n, truth, label)
                    for order in ("fifo", "lifo"):
                        if order not in item["errors"]:
                            match(digest, item["orders"][order]["digest"])
                            match(wrong, item["wrong_order"])
        else:
            match(truth, None)
    match(syntax.hexdigest(), summary["core_sha256"])
    match(summary["frequency"], dict(counts))
    match(summary["first"], [first.get(t) for t in range(1 << (1 << n))])
    match(summary["covered"], sorted(first))
    delivered = sorted(int(key) for key, item in raw["first"].items()
                       if not any(x["errors"] for x in item["contexts"].values()))
    match(delivered, panel["service"]["served"])
    for k, entry in panel["budget"].items():
        match(entry["discovered"], sum(i <= int(k) for i in first.values()))
        match(entry["served"], sum(first[t] <= int(k) for t in delivered))
    return len(raw["rows"]), len(first), len(delivered)


def main():
    doc, raw = inputs()
    for key, panel in doc["panels"].items():
        width, mode = key.split("/")
        for engine, data in panel.items():
            print(key, engine, verify_panel(int(width), mode, engine, data, raw[key][engine]))


if __name__ == "__main__":
    main()

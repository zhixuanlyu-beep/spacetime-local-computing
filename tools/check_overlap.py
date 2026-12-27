"""Independent M45 supplement. Symbolic Clifford conjugation and group closure.

Operate entirely on masks. Do not call any field, matrix, or experiment module.
"""
from collections import deque
from hashlib import sha256
from itertools import product
import json
from math import gcd
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UNIT = ((0, 0, 0),)*4


def require(test, key):
    if not test:
        raise ValueError(key)


def gates(setting, mode):
    """Path 1, switch 2, record 4. Omit a common phase in conjugation."""
    q, mark, cut = setting.split("/")
    q = int(q)
    code = [("H", 1, 0)]
    if mark == "keep":
        code.append(("CX", 1, 4))
    if cut == "straight":
        q -= mode
    elif cut != "clock":
        q += mode
        if cut != "shape":
            code.append(("S", 2, mode))
            if mode % 2:
                code.append(("CZ", 1, 2))
    code.extend([("S", 1, q), ("H", 1, 0)])
    if cut != "feedback":
        code.append(("CX", 1, 2))
    return tuple(reversed(code))


def previous(p, program):
    x, z, r = p
    for name, a, b in program:
        if name == "H":
            if x & z & a:
                r += 2
            if (x ^ z) & a:
                x ^= a
                z ^= a
        if name == "S" and x & a:
            r -= b
            z ^= a*(b % 2)
        if name == "CX":
            if x & a:
                x ^= b
            if z & b:
                z ^= a
        if name == "CZ":
            if x & a and x & b:
                r += 2
            if x & a:
                z ^= b
            if x & b:
                z ^= a
    return x, z, r % 4


def schedule(key):
    quads = [gates(key, k) for k in range(4)]
    a = UNIT if key.endswith("/matter") else ((2, 0, 0),)*4
    order = []
    while a not in order:
        require(len(order) < 512, "conjugation cycle")
        order.append(a)
        a = tuple(previous(p, g) for p, g in zip(a, quads, strict=True))
    require(a == order[0], "transient")
    return order


def compose(left, right):
    return tuple((x ^ a, z ^ b, (r+s+2*(z & a).bit_count()) % 4)
                 for (x, z, r), (a, b, s) in zip(left, right, strict=True))


def closure(letters):
    group = {UNIT}
    stack = deque([UNIT])
    while stack:
        entry = stack.popleft()
        for letter in letters:
            nxt = compose(entry, letter)
            if nxt not in group:
                require(len(group) < 1048576, "joint group bound")
                stack.append(nxt)
                group.add(nxt)
    return group


def initial_image(element):
    return tuple(4*x+r for x, z, r in element)


def gamma(a, b, clock):
    samples = [(v-u) % 4 if u//4 == v//4 else None for u, v in zip(a, b, strict=True)]
    if clock == "k1":
        samples = samples[1:2]
    re = samples.count(0)-samples.count(2)
    im = samples.count(1)-samples.count(3)
    n = len(samples)
    d = gcd(re, im, n)
    return re//d, im//d, n//d


def verify(key, table):
    order = schedule(key)
    require(len(order) == table["period"], "period")
    require(json.loads(json.dumps(order)) == table["gates"], "Pauli phase or mask: "+key)
    group = closure(order)
    states = sorted(set(map(initial_image, group)))
    digest = sha256(json.dumps(states, separators=(",", ":")).encode()).hexdigest()
    require(len(states) == table["states"] and digest == table["orbit_sha256"], "projected orbit")
    pairs, values = 0, {}
    for clock in ("k1", "z"):
        possible = {gamma(a, b, clock) for a in states for b in states}
        pairs += len(states)**2
        written = table["spectra"][clock]
        require(possible == {tuple(v) for v, _ in written}, "all pairs")
        for value, word in written:
            op = UNIT
            for i, bit in enumerate(word):
                require(bit in "01", "binary witness")
                if bit == "1":
                    op = compose(order[i % len(order)], op)
            require(gamma(initial_image(UNIT), initial_image(op), clock) == tuple(value), "word")
        values[clock] = possible
    return len(group), pairs, values


def main():
    cfg = (ROOT/"experiments/m45_overlap.json").read_bytes()
    doc = json.loads((ROOT/"benchmarks/M45-overlap.json").read_bytes())
    require(sha256(cfg).hexdigest() == doc["protocol"], "protocol digest")
    settings = json.loads((ROOT/"experiments/m43.json").read_bytes())
    keys = {f"{q}/{m}/{c}" for q, m, c in product(settings["q"], settings["markers"], settings["cuts"])}
    require(set(doc["tables"]) == keys, "control inventory")
    sizes, pairs = [], 0
    spectra = {"k1": set(), "z": set()}
    for key, table in doc["tables"].items():
        num, total, values = verify(key, table)
        sizes.append(num)
        pairs += total
        for k, data in values.items():
            spectra[k].update(data)
    expected = {(-1, 0, 1), (0, 0, 1), (1, 0, 1)}
    require(spectra["k1"] == expected, "k1 spectrum")
    require(spectra["z"] == (expected-{(-1, 0, 1)}) | {(-1, 0, 2), (1, 0, 2)}, "z spectrum")
    require(doc["arbitrary"] and doc["spikes"], "decision")
    print("M45 Clifford check", {"controls": len(sizes), "max_group": max(sizes),
                                   "all_group_elements": sum(sizes), "ordered_pairs": pairs})


if __name__ == "__main__":
    main()

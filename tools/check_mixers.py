"""Audit M45 with event DAGs, Fourier-mode propagation and integer inner products.

No experiment interpreter or measurement code is imported. Complex numbers
are used only for additions and quarter turns of small Gaussian integers.
Products and squares contributing to probabilities always use Python ints.
"""
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import product
import json
from math import gcd
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
from chamber_order import order_spec, particles, priority
from check_active import fingerprint
from check_observer_graphs import load, require

TURN = (1, 1j, -1, -1j)


def fraction(n, d):
    g = gcd(n, d)
    return [n//g, d//g]


def point(z):
    a, b = int(z.real), int(z.imag)
    require(a == z.real and b == z.imag and max(abs(a), abs(b)) < 2**40, "Gaussian bound")
    return a, b


def matrices(q, marker, cut, u, k):
    # Two unscaled path Hadamards, in a fixed eigenspace of the clock.
    result = {}
    for p, g, e in product(range(2), repeat=3):
        incoming = g if cut == "matter" else g ^ u
        h = incoming if cut != "shape" else 0
        out = defaultdict(complex)
        for path, port in product(range(2), repeat=2):
            mode = path
            exp = q*path + 2*(p+port)*path
            for chord in (h, 1-h):
                if cut != "clock":
                    exp += k*(1+chord*(1-mode))
                if cut != "straight":
                    mode ^= 1
            bit = incoming if cut == "feedback" else incoming ^ port
            tag = e ^ path if marker == "keep" else e
            out[port+2*bit+16*tag] += TURN[exp % 4]
        result[p+2*g+16*e] = [(j, z) for j, z in out.items() if z]
    return result


@lru_cache(maxsize=256)
def operators(name):
    clock, q, mark, cut = name.split("/")
    modes = [1] if clock == "k1" else range(4)
    return [{k: matrices(int(q), mark, cut, u, k) for k in modes} for u in range(2)]


def advance(initial, op):
    result = {}
    for k, field in initial.items():
        row = defaultdict(complex)
        for x, v in field.items():
            for j, coefficient in op[k][x]:
                row[j] += coefficient*v
        result[k] = {j: z for j, z in row.items() if z}
    return result


def address(field, shift):
    state = defaultdict(complex)
    for k, part in field.items():
        for v, z in part.items():
            for j in range(4):
                state[v+4*j] += z*TURN[(shift-j*k) % 4]
    result = {}
    for i, z in state.items():
        a, b = point(z)
        if a or b:
            require(a % len(field) == b % len(field) == 0, "transform integrality")
            result[i] = [a//len(field), b//len(field)]
    return result


def coherence(a, b, steps):
    numer_re = numer_im = 0
    for k in a:
        for j, z in a[k].items():
            re, im = point(z)
            x, y = point(b[k].get(j, 0))
            numer_re += re*x+im*y
            numer_im += re*y-im*x
    norm = len(a)*4**steps
    scale = gcd(numer_re, numer_im, norm)
    return [numer_re//scale, numer_im//scale, norm//scale]


def memory(frame, origin, size):
    a, b = frame["a"], frame["b"]
    stored = frame["memory"]
    if not frame["sign"]:
        require(stored == {}, "mixer outside the observed pair")
        return
    for policy in ("none", "keep", "local", "relay"):
        program = stored[policy]["word"]
        if policy == "relay":
            distance = min(abs(a-origin), abs(b-origin))
            closer = a if abs(a-origin) == distance else b
            expected = [["swap", i] for i in range(min(origin, closer), max(origin, closer))]
            if closer < origin:
                expected.reverse()
            expected.append(["copy", closer])
            if closer == a:
                expected.append(["flip", a])
        else:
            expected = [["copy", origin]] if policy == "local" else []
        require(program == expected, "local memory circuit")
        tags = []
        for index, j in enumerate((a, b)):
            bits = [0]*size
            bits[origin] = int(index == 1 and policy != "none")
            for gate, wire in program:
                if gate == "swap":
                    bits[wire], bits[wire+1] = bits[wire+1], bits[wire]
                elif gate == "flip" or wire == j:
                    bits[wire] ^= 1
            tags.append(sum(v << i for i, v in enumerate(bits)))
        require(stored[policy] == {"word": expected, "tags": tags,
                                   "same": tags[0] == tags[1], "clean": not any(tags)}, "memory")


def geometry(name, geo):
    size = int(name.split("/")[1])-1
    period = size//gcd(3, size)
    require(geo["period"] == period and len(geo["frames"]) == 2*period, "window")
    for h, high in product(range(2), repeat=2):
        graph = order_spec(name, [h], 0)
        forward = priority(graph, bool(high))[0]
        inverse = priority(graph, not high, True)[0]
        require(fingerprint([forward, inverse]) == geo["schedule"][f"{h}/{high}"], "order")
        labels, drives = particles(name, forward)
        require(geo["transport"] == {"permutation": labels, "source": drives[0]}, "transport")
    a0, b0 = geo["initial"]
    require(a0 == drives[0] and b0 == (a0+1) % size, "preparations")
    # Compose actual one-window swap schedules, without the cycle formula.
    positions = list(range(size))
    for frame in geo["frames"]:
        require(frame["sample"] == positions[drives[0]], "pulse")
        positions = [positions[j] for j in labels]
        a, b = positions.index(a0), positions.index(b0)
        require([a, b] == [frame["a"], frame["b"]], "addresses")
        require(frame["sign"] == (b-a if abs(a-b) == 1 else 0), "adjacency")
        memory(frame, b0, size)


def check_trial(name, geo, trial, lookup, seen):
    op = operators(name)
    a = b = {k: {0: 1} for k in op[0]}
    flat = [[1, 2]]*4
    start = geo["initial"]
    stats = Counter()
    for i, (frame, (x, y, d, code)) in enumerate(zip(geo["frames"], trial["samples"], strict=True), 1):
        a = advance(a, op[int(frame["sample"] == start[0])])
        b = advance(b, op[int(frame["sample"] == start[1])])
        require([x, y, d] == coherence(a, b, i), "overlap")
        stats["cuts"] += 1
        s = frame["sign"]
        if not s:
            require(code is None, "nonlocal exposure")
            stats["blocked"] += 1
            continue
        stats["adjacent"] += 1
        require(type(code) is int and 0 <= code < len(lookup), "readout ID")
        seen.add(code)
        analyzer = [fraction(d+term, 2*d) for term in (-y, s*x, y, -s*x)]
        varying = [fraction(d+term, 2*d) for term in (x, -y, -x, y)]
        local = start[1] in (frame["a"], frame["b"])
        require(lookup[code] == {"none": analyzer, "input": varying, "keep": flat, "relay": analyzer,
                                 "local": analyzer if local else flat}, "probability")
        z = x*x+y*y
        stats["orthogonal"] += int(not z)
        stats["visible"] += int(z != 0)
        stats["perfect"] += int(z == d*d)
        stats["partial"] += int(0 < z < d*d)
        stats["local_visible"] += int(z != 0 and local)
        stats["dirty_visible"] += int(z != 0 and start[1] == frame["a"])
        stats["relay_only"] += int(z != 0 and not local)
        stats["swaps"] += min(abs(start[1]-frame[t]) for t in ("a", "b"))
        stats["quadrature_loss"] += int(z > max(x*x, y*y))
    final = {1 << start[0]: address(a, 0), 1 << start[1]: address(b, 1)}
    require(fingerprint(final) == trial["final"], "complete field at the returning positions")
    return stats


def main():
    doc = json.loads((ROOT/"results/M45.json").read_bytes())
    filename = "M45-mixers.json.gz"
    raw = load("results/"+filename, doc["raw_sha256"][filename])
    groups, seen = {}, set()
    for key, case in raw["cases"].items():
        geo = case["geometry"]
        geometry(key, geo)
        require(len(case["trials"]) == 144, "device coverage")
        group = groups.setdefault(case["cohort"], {"all": Counter(), "intact": Counter(),
                                  "gates": Counter(), "clocks": {}, "cuts": {}})
        gates = group["gates"]
        gates["entrances"] += 1
        gates["never_adjacent"] += int(all(not k["sign"] for k in geo["frames"]))
        for frame in geo["frames"]:
            gates["visits"] += 1
            if frame["sign"]:
                gates["adjacent"] += 1
                gates.update(k for k, _ in frame["memory"]["relay"]["word"])
        for name, trial in case["trials"].items():
            counts = check_trial(name, geo, trial, raw["readouts"], seen)
            group["all"].update(counts)
            clock, q, marker, cut = name.split("/")
            if marker == "off" and cut == "none":
                group["intact"].update(counts)
            group["clocks"].setdefault(clock, Counter()).update(counts)
            group["cuts"].setdefault(cut, Counter()).update(counts)
    expected = doc["result"]
    require(groups == expected["groups"], "group totals")
    require(len(raw["cases"]) == 40 and expected["trials"] == 5760, "coverage")
    require(len(raw["readouts"]) == expected["distinct_readouts"], "distinct readings")
    require(seen == set(range(len(raw["readouts"]))), "unused spectrum")
    require(expected["pass"] == all(g["intact"]["visible"] > 0 for g in groups.values()), "decision")
    print("M45 verified", {key: dict(group["all"]) for key, group in groups.items()})


if __name__ == "__main__":
    main()

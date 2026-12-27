"""Independent audit of M43's partial orders, spectral evolution and live stream.

No experiment modules are imported. The only complex arithmetic uses Gaussian
integers of bounded magnitude, represented exactly (no trigonometry).
"""
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import product
import json
from math import gcd
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
from chamber_order import audit_geometry, live_order
from check_active import fingerprint
from check_observer_graphs import load, require

I = (1, 1j, -1, -1j)


def charge(z):
    require(z.real.is_integer() if isinstance(z.real, float) else True, "integer real part")
    require(z.imag.is_integer() if isinstance(z.imag, float) else True, "integer imaginary part")
    require(max(abs(z.real), abs(z.imag)) <= 2**25, "Gaussian bound")
    return int(z.real)**2 + int(z.imag)**2


def spectral(key, u):
    q, marker, cut = key.split("/")
    q = int(q)
    columns = []
    for v in range(32):
        g = (v//2 % 2) ^ (u if cut != "matter" else 0)
        h = g if cut != "shape" else 0
        col = defaultdict(complex)
        for arm, port, j, k in product(range(2), range(2), range(4), range(4)):
            path = arm
            ticks = 0
            for index, active in enumerate((h, 1-h)):
                ticks += 1+(active if path == 0 else 0)
                if index == 0 and cut != "straight":
                    path ^= 1
            # Expand a position into clock eigenstates, then transform back.
            exponent = k*((v//4 % 4)-j+(ticks if cut != "clock" else 0))+q*arm
            weight = (-1)**(arm*((v % 2)+port))
            new_g = g ^ (port if cut != "feedback" else 0)
            new_e = (v//16) ^ (arm if marker == "keep" else 0)
            dst = port+2*new_g+4*j+16*new_e
            col[dst] += weight*I[exponent % 4]
        collapsed = {k: z/4 for k, z in col.items() if z}
        require(sum(charge(z) for z in collapsed.values()) == 4, "column norm")
        columns.append(collapsed)
    return columns


def export(columns):
    return [[[i, int(z.real), int(z.imag)] for i, z in sorted(col.items())] for col in columns]


def operators(data):
    result = {}
    for key, pair in data.items():
        matrices = []
        for u, (forward, backward) in enumerate(pair):
            columns = spectral(key, u)
            require(export(columns) == forward, "spectral columns")
            reverse = [{} for _ in range(32)]
            for j, col in enumerate(columns):
                for i, v in col.items():
                    reverse[i][j] = v.conjugate()
            require(export(reverse) == backward, "conjugate transpose")
            for left, right in ((columns, reverse), (reverse, columns)):
                for j, col in enumerate(left):
                    require(step(right, col) == {j: 4}, "Gram")
            matrices.append(columns)
        result[key] = matrices
    return result


def step(op, source):
    values = defaultdict(complex)
    for i, amp in source.items():
        for j, val in op[i].items():
            values[j] += amp*val
    return {k: z for k, z in values.items() if z}


def normalized(n, d):
    factor = gcd(n, d)
    return [n//factor, d//factor]


def field(clock):
    return {4*i: I[-i % 4] for i in range(4)} if clock == "k1" else {0: 1}


def source(law, name):
    n = len(law["permutation"])
    if name == "full":
        return (1 << n)-1
    if name == "empty":
        return 0
    return 1 << ((law["source"]+int(name == "other")) % n)


def integer(state):
    return {j: [int(z.real), int(z.imag)] for j, z in state.items()}


def reproduce(law, key, matrices, clock, load, expected):
    if load == "coherent":
        states = {source(law, "first"): field(clock),
                  source(law, "other"): {j: 1j*v for j, v in field(clock).items()}}
    else:
        states = {source(law, load): field(clock)}
    cut = key.split("/")[-1]
    count = 4 if clock == "k1" else 1
    count *= len(states)
    for row in expected["values"]:
        moved, chords, signal, joint = {}, 0, 0, [0]*4
        for labels, state in states.items():
            u = (labels >> law["source"]) & 1
            for j, z in state.items():
                power = charge(z)
                signal += u*power
                if cut != "shape" and ((j//2 % 2) ^ (u if cut != "matter" else 0)):
                    chords += power
            after = step(matrices[u], state)
            name = sum((labels >> i & 1) << j for j, i in enumerate(law["permutation"]))
            moved[name] = after
            for j, z in after.items():
                joint[j % 4] += charge(z)
        require(len(moved) == len(states) and sum(joint) == 4*count, "forward norm")
        require(row == [normalized(signal, count), normalized(chords, count),
                        [normalized(w, 4*count) for w in joint]], "marginal")
        states = moved
        count *= 4
    require(fingerprint({i: integer(v) for i, v in states.items()}) == expected["endpoint"],
            "relative phases at exit")


def audit_live(key, entries, law, optics):
    name, b, load, q = key.rsplit("/", 3)
    u = source(law, load)
    trace, chosen, terms = [], [], []
    state = field("k1")
    times = len(entries[0]["chords"])
    for _ in range(times):
        values = {(v//2) % 2 for v in state}
        require(len(values) == 1, "definite live switch")
        digit = u >> law["source"] & 1
        trace.append(digit)
        chosen.append(values.pop() ^ digit)
        state = step(optics[q+"/off/none"][digit], state)
        terms.append(integer(state))
        u = sum((u >> i & 1) << j for j, i in enumerate(law["permutation"]))
    live_order(name, int(b), entries, chosen)
    for run in entries:
        require(run["returns"] == fingerprint(terms) and run["drives"] == trace, "live field")
        require(run["changes"] == sum(x != y for x, y in zip(chosen, chosen[1:])), "switch count")


def compare_contrasts(data, report):
    totals = Counter()
    for key, scores in data["contrasts"].items():
        for cut, row in scores.items():
            def responses(q, load):
                series = data["histories"][f"{key}/{load}/k1/{q}/off/{cut}"]["values"]
                path = sum(Fraction(*v) for v in series[0][2][1::2])
                return path, Fraction(*series[1][1])

            a, x = responses(1, "first")
            b, _ = responses(1, "other")
            _, y = responses(3, "first")
            require([Fraction(*v) for v in row["path"]] == [a, b] and
                    [Fraction(*v) for v in row["next"]] == [x, y], "contrast data")
            for name, flag in (("matter_changed_path", a != b),
                               ("analyzer_changed_next_chord", x != y)):
                require(row[name] == flag, "response flag")
                totals[cut, name] += flag
    for cut, outcome in report["contrasts"].items():
        require(all(totals[cut, name] == n for name, n in outcome.items()), "response count")


def main():
    report = json.loads((ROOT/"results/M43.json").read_bytes())
    data = load("results/M43-chambers.json.gz", report["raw_sha256"]["M43-chambers.json.gz"])
    optical = operators(data["operators"])
    counts = Counter()
    for name, case in data["geometry"].items():
        audit_geometry(name, case)
        counts[case["cohort"]] += 1
        counts["ideals"] += sum(r.get("audit", {}).get("ideals", 0) for r in case["cases"].values())
    print("geometry OK", dict(counts), flush=True)
    for label in ("histories", "coherent"):
        for name, trial in data[label].items():
            if label == "histories":
                key, load_name, clock, q, marker, cut = name.rsplit("/", 5)
            else:
                key, q, marker, cut = name.rsplit("/", 3)
                load_name, clock = "coherent", "k1"
            law = data["geometry"][key]["law"]
            setting = f"{q}/{marker}/{cut}"
            reproduce(law, setting, optical[setting], clock, load_name, trial)
            counts["pair_returns"] += len(trial["values"])
        print(label, "OK", flush=True)
    for key, records in data["stream"].items():
        law = data["geometry"][key.rsplit("/", 3)[0]]["law"]
        audit_live(key, records, law, optical)
        counts["live"] += len(records)
        counts["changed"] += sum(int(r["changes"] > 0) for r in records)
    stats = report["result"]
    compare_contrasts(data, stats["field"])
    require(counts["live"] == stats["stream"]["runs"] == 320 and
            counts["changed"] == stats["stream"]["changed"], "live totals")
    require(counts["pair_returns"] == stats["field"]["pair_returns"] == 155520, "optical total")
    require(counts["ideals"] == stats["geometry"]["small"]["ideals"], "ideal totals")
    require(counts["small"] == 196 and counts["larger"] == 20, "coverage")
    print("M43 OK", dict(sorted(counts.items())))


if __name__ == "__main__":
    main()

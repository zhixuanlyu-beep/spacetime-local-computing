"""Independent M34 audit of the material drive and position-basis sums.

Only the M32/M33 independent rational-address checkers are reused. No
stlocal imports, analytic track lengths, or eigenmode transfer matrices.
"""
from collections import Counter, defaultdict
from functools import lru_cache
import gzip
from hashlib import sha256
import json
from pathlib import Path

if __package__:
    from .check_material import Flight, equal
else:
    from check_material import Flight, equal

ROOT = Path(__file__).resolve().parents[1]
I = (1, 1j, -1, -1j)


@lru_cache(maxsize=64)
def routes(s, t):
    plane = Flight(s, t, 2)
    # The local rational-address operation is an involution on all labels.
    swaps = []
    for x in range(plane.n):
        dest = [plane.index[plane.step(p, x)] for p in plane.address]
        equal([dest[j] for j in dest], list(range(plane.lanes)))
        swaps.append([(i, j) for i, j in enumerate(dest) if i < j])
    return plane, swaps


def path(s, t, word, data, run, high):
    plane, swaps = routes(s, t)
    graph = plane.geometry
    initial = state = graph.seed(word)
    source = list(range(plane.lanes))
    local, at, ends, labels = [], [], [], []
    f, w, c, _ = graph.regions[0]
    for pos, x in enumerate(run["order"], 1):
        equal(x, (max if high else min)(graph.options(state)))
        if x in (f, w, c):
            part = len(local) % 4
            equal(x, (f, w, f, c)[part])
            if part == 0:
                labels.append(source[2*w])
            local.append([part, data >> labels[-1] & 1 if part == 0 else 0])
            at.append(pos)
            if part == 3:
                ends.append(pos)
        state = graph.edit(state, x)
        for a, b in swaps[x]:
            source[a], source[b] = source[b], source[a]
    equal(graph.code(state), run["state"])
    equal(sum((data >> j & 1) << k for k, j in enumerate(source)), run["payload"])
    equal(local, run["local"])
    equal(local[::-1], run["back"])
    equal(at, run["at"])
    equal(ends, run["returns"])
    remaining = Counter(run["order"])
    equal(run["counts"], [remaining[i] for i in range(plane.n)])
    if run["status"] == "ok":
        equal(len(ends), 16)
        equal(ends[-1], len(run["order"]))
    else:
        equal(run["status"], "capacity")
        x = (max if high else min)(graph.options(state))
        equal(x, run["rejected"])
        equal(x in graph.centers, True)
        # At least one currently occupied bit would move beyond the limit.
        equal(any(data >> source[i] & 1 and plane.address[j][1].denominator > run["limit"]
                  for a, b in swaps[x] for i, j in ((a, b), (b, a))), True)
    for x in run["inverse"]:
        choices = [j for j in graph.options(state, reverse=True) if remaining[j]]
        equal(x, (min if high else max)(choices))
        remaining[x] -= 1
        state = graph.edit(state, x)
        for a, b in swaps[x]:
            source[a], source[b] = source[b], source[a]
    equal(state, initial)
    equal(source, list(range(plane.lanes)))
    equal(remaining.total(), 0)
    return labels, "".join(str(u) for p, u in local if p == 0)


def optical(local, name, sample):
    """Sum paths directly in the j basis with Gaussian integer numerators.

    At most 16 visits here. Components are bounded by sqrt(2**34), so
    all integer sums and squares are represented exactly in binary64.
    """
    clock, q, mark, cut = name.split("/")
    if clock == "z":
        amp, power = {(0, 0, 0, 0): 1}, 0
    else:
        amp = {(0, 0, j, 0): I[-j*int(clock[1]) % 4] for j in range(4)}
        power = 2
    bins, copied = [], False
    for label, u in local:
        out = defaultdict(complex)
        for (p, g, j, e), value in amp.items():
            if label == 0:
                g ^= int(u and cut != "matter")
                for h in range(2):
                    out[h, g, (j+(h == g)) % 4, e] += (-1)**(h*p)*value
            elif label == 1:
                out[p, g, (j+(p != g)) % 4, e ^ (p if mark != "off" else 0)] += value
            elif label == 2:
                out[p, g, (j+(p == g and cut != "clock")) % 4, e] += value
            else:
                for r in range(2):
                    key = r, g ^ (r if cut != "feedback" else 0), j, e ^ (p if mark == "erase" else 0)
                    out[key] += value*I[(int(q)*p+2*p*r) % 4]
        amp = {v: z for v, z in out.items() if z}
        power += int(label in (0, 3))
        norm = sum(int(z.real)**2+int(z.imag)**2 for z in amp.values())
        equal(norm, 1 << power)
        copied = label == 3
        if copied:
            row = [0]*4
            for (p, g, _, _), z in amp.items():
                row[p+2*g] += int(z.real)**2+int(z.imag)**2
            bins.append([a*4**(len(bins)+2)//norm for a in row])
    equal(sample["weights"], bins)
    h, terms = sample["terminal"]
    equal((power-h) % 2, 0)
    factor = 2**((power-h)//2)
    expected = {}
    for (p, g, j, e), value in amp.items():
        address = p+2*g+4*j+16*e+32*(p+2*g)*copied
        expected[address] = value
    equal({v: (x+y*1j)*factor for v, x, y in terms}, expected)
    equal(sample["packet_wire_hops"], 7*len(local))
    equal(sample["restored"], True)


def audit(raw):
    data = json.loads(raw)
    totals = Counter()
    observed = set()
    for key, item in data["inputs"].items():
        s, t, word = map(int, key.split("/"))
        plane = routes(s, t)[0]
        for load, row in item["loads"].items():
            initial = (1 << (2*(plane.n-1)+(load == "high")) if load != "mixed"
                       else plane.profile("mixed", word))
            equal(initial, row["input"])
            observed.add(row["drive"])
            for high, run in enumerate(row["runs"]):
                labels, drive = path(s, t, word, initial, run, high)
                equal(labels, row["sources"])
                equal(drive, row["drive"])
                totals["events"] += len(run["order"])
                totals["pulses"] += len(labels)
    equal(observed, set(data["optics"]))
    for drive, item in data["optics"].items():
        local = [(j, int(ch) if j == 0 else 0) for ch in drive for j in range(4)]
        equal(len(item["devices"]), 72)
        for name, result in item["devices"].items():
            optical(local, name, result)
            totals["distinct_terminals"] += 1
    for key, cases in data["pressure"].items():
        s, t = map(int, key.split("/"))
        for case in cases:
            for sector in case["sectors"]:
                graph, name = sector["graph"], sector["load"]
                initial = routes(s, t)[0].profile(name, 0)
                equal(sector["input"], initial)
                path(s, t, 0, initial, graph, case["high"])
                optical(graph["local"], "z/0/keep/none", sector["device"])
                totals["pressure_events"] += len(graph["order"])
                totals["pressure_runs"] += 1
            equal(case["completed_halves"], 1 if case["limit"] == 2 else 2)
    return dict(totals)


def main():
    raw = gzip.decompress((ROOT / "results/M34-pulses.json.gz").read_bytes())
    report = json.loads((ROOT / "results/M34.json").read_bytes())
    equal(sha256(raw).hexdigest(), report["raw_sha256"]["M34-pulses.json.gz"])
    print("M34 independently checked", audit(raw))


if __name__ == "__main__":
    main()

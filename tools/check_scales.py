"""Independent M29 audit. Standard library, no stlocal imports.

Replays the black and dilation arrows on every archived itinerary. It does
not reproduce particle or gray-chain transport. Counts use a superposition
of nested intervals. Amplitudes use an eigenvalue calculation, without the
optical implementation or its Gram/adjoint test.
"""
from collections import Counter
from functools import lru_cache
import gzip
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def equal(actual, expected):
    if actual != expected:
        raise ValueError(f"scale audit: {str(actual)[:100]} vs {str(expected)[:100]}")


def inputs():
    summary = json.loads((ROOT/"results/M29.json").read_bytes())
    protocol = (ROOT/"experiments/m29.json").read_bytes()
    equal(sha256(protocol).hexdigest(), summary["protocol"])
    filename = "M29-scales.json.gz"
    buf = gzip.decompress((ROOT/"results"/filename).read_bytes())
    equal(sha256(buf).hexdigest(), summary["raw_sha256"][filename])
    return json.loads(protocol), summary["result"], json.loads(buf)


def cut(radius, seam, prefix=()):
    arrows = [0]*(2*radius+1)
    for j in range(1, radius+1):
        arrows[j] = 1 if j & 1 else -1
        arrows[-j] = -arrows[j]
    arrows[-1], arrows[0], arrows[radius] = 1, -1, 1 if seam else -1
    for x in prefix:
        equal((arrows[x-1], arrows[x]), (-1, 1))
        arrows[x-1], arrows[x] = 1, -1
    return tuple(arrows)


def cycle(b, d):
    """Every possible simple cycle is the base circle or uses the chord."""
    return (abs(sum(b)) == len(b) or
            bool(d and ((b[-2] == b[-1] == -d) or all(x == d for x in b[:-2]))))


def play(initial, active, order, k, back=False):
    direction = -1 if back else 1
    arrows, bridge = list(initial), int(active)
    radius = len(arrows)//2
    equal(order.count(0), k)
    equal(order[0] if back else order[-1], 0)
    equal(cycle(arrows, bridge), False)
    for x in order:
        if abs(x) > radius:
            raise ValueError("outside ring")
        equal((arrows[x-1], arrows[x]), (-direction, direction))
        if active and x in (-2, -1, 0):
            equal(bridge, direction if x == -2 else -direction)
            bridge = -bridge
            if x == 0:
                equal(arrows[-2], -direction)
                arrows[-2] = direction
        arrows[x-1], arrows[x] = direction, -direction
        if radius <= 8 or x == 0:
            equal(cycle(arrows, bridge), False)
    equal(bridge, int(active))
    equal((arrows[-2], arrows[-1], arrows[0]), (1, 1, -1))
    return tuple(arrows)


@lru_cache(maxsize=128)
def layers(a, b):
    visits = Counter({0: b, -1: b})
    for level in range(1, a+1):
        visits.update(range(-2*level, -1))
    for level in range(1, b+1):
        visits.update(range(1, 2*level))
    return visits


def compare_counts(first, second, k, u, v, prefix=()):
    start = layers(k*(1+u), k)
    finish = layers(k*(2+u+v), 2*k)
    one, two = start-Counter(prefix), finish-start
    return {"sites": (first, second) == (one, two),
            "totals": (first.total(), second.total()) == (one.total(), two.total()),
            "sockets": all((x[-2], x[1]) == (y[-2], y[1]) for x, y in ((first, one), (second, two)))}


def shifts(counts, setting):
    a, b = {"equal_inner": (-1, 1), "equal_outer": (-2, 2)}.get(setting, (-2, 1))
    return (0, 0) if setting == "cut_clock" else (counts[a], counts[b])


def phase(steps, q):
    a, b = steps
    # H followed by the two phase rotations and another H. Norms divided
    # by two give probabilities measured in halves.
    arms = (1j**(a % 4), 1j**((b+q) % 4))
    amplitudes = [arms[0]+sign*arms[1] for sign in (1, -1)]
    return [int(z.real*z.real+z.imag*z.imag)//2 for z in amplitudes]


def permutation(steps, direction):
    return [(i & 9)+((i % 8//2+direction*steps[i//8]) % 4)*2 for i in range(16)]


def graph_replay(raw):
    histograms = []
    for path in raw["trajectories"]:
        counts = Counter(path["forward"])
        equal(counts, Counter(path["alternate"]))
        equal(counts, Counter(path["backward"]))
        equal([counts[-2], counts[1]], path["ticks"])
        equal([min(counts), max(counts)], path["extent"])
        equal(max(counts.values()), path["peak"])
        histograms.append(counts)

    @lru_cache(maxsize=None)
    def trace(start, index, active, k):
        path = raw["trajectories"][index]
        end = play(start, active, path["forward"], k)
        equal(play(start, active, path["alternate"], k), end)
        equal(play(end, active, path["backward"], k, True), start)
        return end

    def verify_tree(start, graph, k, prefix=()):
        a, b, c = graph["paths"]
        u = int(graph["active"])
        middle = trace(start, a, u, k)
        for signal, path in enumerate((b, c)):
            trace(middle, path, u ^ signal, k)
            checks = compare_counts(histograms[a], histograms[path], k, u, u ^ signal, prefix)
            equal(checks, graph["comparisons"][signal])
            equal(all(checks.values()), True)
        equal(graph["exposure"], sum(histograms[i].total() for i in (a, b, c)))

    return histograms, trace, verify_tree


def optics(histograms, graph, block, setting):
    u = graph["active"]
    i, j, l = graph["paths"]
    if setting == "cut_feedback":
        l = j
    flags = [u, u if setting == "cut_feedback" else not u]
    equal(block["active"], flags)
    steps = [shifts(histograms[p], setting) for p in (i, j, l)]
    for side, direction in (("forward", 1), ("inverse", -1)):
        equal(block[side], [permutation(step, direction) for step in steps])
    for q, joint in enumerate(block["joint"]):
        weights = [w*part for p, w in enumerate(phase(steps[0], q)) for part in phase(steps[1+p], 0)]
        equal(weights, joint)
        equal(sum(weights), 4)
        equal(sum(w for i, w in enumerate(weights) if flags[i//2]), block["second_active"][q])


def main_panel(config, report, raw, hist, tree):
    spec = config["domain"]
    keys = list(product(spec["known_k"]+spec["held_k"], spec["center"], spec["gray"],
                        spec["radii_above_8k"], spec["reverse_seam"], spec["remote_load"]))
    totals = {"known": Counter(), "held": Counter()}
    views = {}
    for (k, m, gray, margin, seam, load), row in zip(keys, raw["primary"], strict=True):
        equal([k, m, gray, 8*k+margin, seam, load, True],
              [row[w] for w in ("k", "m", "gray", "radius", "seam", "load", "ok")])
        start = cut(row["radius"], seam)
        stats = totals["known" if k in spec["known_k"] else "held"]
        stats["inputs"] += 1
        for bit, graph in row["graphs"].items():
            equal(graph["active"], bool(int(bit)))
            tree(start, graph, k)
            key = k, m, tuple(gray), bit
            equal(views.setdefault(key, graph["chambers"]), graph["chambers"])
            stats["forward_events"] += graph["exposure"]
            stats["trees"] += 1
        equal(set(row["settings"]), set(spec["settings"]))
        for setting, item in row["settings"].items():
            u = (m & 1) if setting != "cut_matter" else 0
            equal(item["graph"], u)
            equal(item["wrong"], [])
            graph = row["graphs"][str(u)]
            block = raw["blocks"][item["block"]]
            optics(hist, graph, block, setting)
            stats["optical_cases"] += len(block["joint"])
    for group, counts in totals.items():
        for field, value in counts.items():
            equal(value, report[group][field])
        print(group, dict(counts))


def find_cycle(initial, active, k, reverse):
    """Construct a witness for a rejected short cut using only black arrows and the chord."""
    n = len(initial)
    radius = n//2
    b, chord = list(initial), int(active)
    log = []
    def position(x):
        return (x+radius) % n-radius
    for _ in range(8193):
        if cycle(b, chord):
            return log, b, chord
        if log.count(0) == k:
            return None
        pending, seen = [0], set()
        while pending:
            x = pending.pop()
            if x in seen:
                continue
            seen.add(x)
            incoming = []
            if b[x-1] == 1:
                incoming.append(position(x-1))
            if b[x] == -1:
                incoming.append(position(x+1))
            if x == 0 and chord == 1:
                incoming.append(-2)
            if x == -2 and chord == -1:
                incoming.append(0)
            ready = not incoming and not (x == 0 and chord and b[-2] == 1 or x == -1 and chord == 1)
            if ready:
                break
            pending.extend(sorted(incoming, reverse=not reverse))
        else:
            return None
        log.append(x)
        b[x-1], b[x] = 1, -1
        if chord and x in (-2, -1, 0):
            chord = -chord
            if x == 0:
                b[-2] = 1
    raise ValueError("exhausted independent cycle search")


def pressure_panel(config, report, raw, hist, trace):
    settings = config["pressure"]
    expected = set()
    for k, m, gray, seam in product(settings["k"], settings["center"], settings["gray"], settings["seam"]):
        for r in {3, 4, 5, k+2, 2*k+1, 4*k+1, 6*k+1, 8*k, 8*k+1}:
            for signal in (0, 1):
                expected.add((k, m, tuple(gray), seam, r, signal))
    states, correct = Counter(), Counter()
    for row in raw["pressure"]:
        k, u, r, seam = (row[q] for q in ("k", "m", "radius", "seam"))
        expected.remove((k, u, tuple(row["gray"]), seam, r, row["signal"]))
        initial = cut(r, seam)
        v = u ^ row["signal"]
        middle = trace(initial, row["first"], u, k) if "first" in row else None
        if "error" in row:
            source, arm = (initial, u) if middle is None else (middle, v)
            reason = row["error"]["reason"]
            witnesses = [find_cycle(source, arm, k, rev) for rev in (False, True)]
            if reason in ("directed cycle", "return blocked in the requested cone"):
                if not all(witnesses):
                    raise ValueError(f"no cycle recovered for a blocked return {row}")
            else:
                # The gray grid is not simulated in this independent audit.
                equal(reason, "gray edge budget exceeded")
                equal(witnesses, [None, None])
            states["entrance" if middle is None else "continuation"] += 1
        else:
            trace(middle, row["second"], v, k)
            checks = compare_counts(hist[row["first"]], hist[row["second"]], k, u, v)
            equal(checks, row["match"])
            states["exact" if all(checks.values()) else "changed"] += 1
            correct.update(checks)
    equal(len(expected), 0)
    equal(dict(states), report["pressure"]["outcomes"])
    equal(dict(correct), report["pressure"]["matches"])
    print("pressure", dict(states), dict(correct))


def verify(config, report, raw):
    hist, trace, tree = graph_replay(raw)
    main_panel(config, report, raw, hist, tree)
    spec = config["near_control"]
    keys = product(spec["k"], spec["center"], spec["gray"], spec["preparations"])
    for (k, m, gray, prefix), row in zip(keys, raw["near"], strict=True):
        equal([k, m, gray, prefix, True], [row[w] for w in ("k", "m", "gray", "prefix", "ok")])
        tree(cut(8*k+4, False, prefix), row["tree"], k, prefix)
        for j, (a, b) in enumerate(zip(row["reference"], row["tree"]["paths"], strict=True)):
            equal(hist[a], hist[b]+(Counter(prefix) if not j else Counter()))
        equal(row["old_block"], row["block"])
        optics(hist, row["tree"], raw["blocks"][row["block"]], "connected")
    print("near", len(raw["near"]))
    pressure_panel(config, report, raw, hist, trace)


if __name__ == "__main__":
    verify(*inputs())

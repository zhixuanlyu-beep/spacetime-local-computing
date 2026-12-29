"""M61. A third station reads the interferometer using circulating local marks."""
from collections import Counter
from itertools import product
from math import gcd

from .edition import spec
from .evidence import canonical
from .observer_permits import Permits, closure
from .observer_trial import experiment, pair, probability
from .observer_wave import Apparatus


def conditional_error(row, capacity):
    den, weights = row
    bad = [w for w in weights if (w[0] >> capacity) != (w[0] & 1)]
    a, b = (sum(w[i] for w in bad) for i in (1, 2))
    factor = gcd(den, a, b)
    return [a//factor, b//factor, den//factor]


def main_inputs(cfg, devices):
    for key in ("primary", "transfer"):
        spec = cfg[key]
        layouts = spec.get("layouts") or [(spec["s"], spec["t"], spec["word"])]
        for size in layouts:
            s, t, w = size
            d = devices[s, t, w]
            prefixes = (spec["prefixes"] if key == "primary" else
                        [format(i, f"0{t-3}b") for i in range(1 << (t-3))])
            for prefix, hand, source, capacity in product(prefixes, spec["hands"],
                                                           spec["phases"], spec["capacities"]):
                yield key, d, prefix, hand, source, capacity, t-2, spec["reads"]
    spec = cfg["offset"]
    s, t, w = spec["s"], spec["t"], spec["word"]
    for hand, source, position in product(spec["hands"], spec["phases"],
                                          [*range(t+5), "dense", "absent"]):
        n = (spec["dense_reads"] if position == "dense" else
             spec["absent_observer_permits"] if position == "absent" else spec["reads"])
        yield "offset", devices[s, t, w], spec["prefix"], hand, source, 3, position, n


def terminals(device, expected):
    ctrl = device.ctrl
    bounds = []
    for j in range(1, 7):
        pair = []
        for high, frontier in enumerate(ctrl.limits(j*9)):
            order = ctrl.witness(frontier, high)
            run = experiment(device, "1", "k1", 1, 3, 2, j, high, planned=order)
            if run["joint"] != expected[:j] or run["stop"] != frontier:
                raise ArithmeticError("extreme readout failed")
            pair.append(dict(counts=frontier, order=order, work=run["work"]))
        bounds.append(pair)
    return bounds


def compare_records(lab):
    groups = {}
    totals = Counter()
    for item in lab:
        params = item["prefix"], item["hand"], item["source"]
        groups.setdefault(params, {})[item["capacity"]] = item
    for (prefix, hand, source), cases in groups.items():
        for cap, trial in cases.items():
            if hand == "k1" and source in (1, 3):
                expected = ([1, 0, 2] if prefix[-1] == "0" else [int(source == 3), 0, 1])
                if probability(trial["joint"][0], cap)[0] != expected:
                    raise ArithmeticError("wrong first detection")
            if not cap:
                continue
            for j, entry in enumerate(trial["joint"], 1):
                error = conditional_error(entry, cap)
                if j <= cap:
                    totals["fresh"] += 1
                    if error != [0, 0, 1]:
                        raise ArithmeticError("observer missed a fresh latch")
                    # All capacities must reproduce the same histories until full.
                    den, cells = entry
                    projected = [den, [[i & ((1 << cap)-1), a, b] for i, a, b in cells]]
                    other = cases[max(cases)]["joint"][j-1]
                    ref = [other[0], [[i & ((1 << max(cases))-1), a, b] for i, a, b in other[1]]]
                    if sorted(projected[1]) != sorted(ref[1]) or den != ref[0]:
                        raise ArithmeticError("fresh record distribution differs")
                else:
                    totals["reused"] += 1
                    totals["stale"] += error != [0, 0, 1]
                if 0 in cases:
                    totals["echo_tests"] += 1
                    totals["echo_changed"] += (probability(entry, cap)[0] !=
                                               probability(cases[0]["joint"][j-1], 0)[0])
    return dict(totals)


def artifacts():
    cfg = spec("M61")
    devices = {item: Apparatus(Permits(*item)) for item in
               [(3, 4, 0), *map(tuple, cfg["transfer"]["layouts"])]}
    census = closure(devices[3, 4, 0].ctrl)
    tables = {name: [] for name in ("primary", "transfer", "offset")}
    totals = Counter()
    example = None
    for name, device, prefix, hand, j, cap, position, n in main_inputs(cfg, devices):
        scene = (name == "primary" and prefix == "1" and hand == "k1" and j == 1 and cap == 3)
        row = pair(device, prefix, hand, j, cap, position, n, detail=scene)
        c = device.ctrl
        row["layout"] = [c.ring.s, c.ring.t, c.word]
        tables[name].append(row)
        if scene:
            example = row
        a, b = row["runs"]
        totals["pairs"] += 1
        totals["reads"] += len(row["fires"])
        totals["different_work"] += sum(x != y for x, y in zip(a["work"], b["work"], strict=True))
        totals["different_stops"] += a["stop"] != b["stop"]
        totals["reordered"] += a["reordered"]+b["reordered"]
        for read in row["joint"]:
            totals["irrational"] += any(q for _, _, q in read[1])
    limits = terminals(devices[3, 4, 0], example["joint"])
    statistics = {k: compare_records(v) for k, v in tables.items() if k != "offset"}
    summary = dict(audit=census, totals=dict(totals), groups={k: len(v) for k, v in tables.items()},
                   records=statistics, work=[[x["work"][-1] for x in p] for p in limits],
                   first=example["joint"][0], limits=cfg["prior"])
    return summary, {"M61-observer.json.gz": canonical(dict(tables=tables, extremes=limits))}

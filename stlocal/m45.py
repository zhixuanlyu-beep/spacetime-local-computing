"""M45. A number-conserving readout of coherent material in the M43 ring."""
from collections import Counter
from hashlib import sha256
from itertools import product

from .chamber_checks import walk
from .chamber_field import Setting, material_operator, norm, prepare
from .chamber_law import material_law
from .chamber_runs import inputs
from .edition import spec
from .evidence import canonical, check
from .m43 import maps
from .matter_mixer import POLICIES, observe, overlap, ratio, readout, record, records, rotate


def forecast(law, count):
    """Freeze the two trajectories and nearest relay before executing the graph."""
    n = len(law["permutation"])
    origin = law["source"]
    b0 = (origin+1) % n
    labels = tuple(range(n))
    frames = []
    for _ in range(count):
        sample = labels[origin]
        labels = tuple(labels[j] for j in law["permutation"])
        a, b = labels.index(origin), labels.index(b0)
        sign = b-a if abs(b-a) == 1 else 0
        plan = {p: records(b0, a, b, p) for p in POLICIES} if sign else {}
        frames.append({"a": a, "b": b, "sample": sample, "sign": sign, "memory": plan})
    return {"initial": (origin, b0), "frames": frames}


def physical(ring, word, windows):
    """Check the predicted label permutation against both actual graph schedules."""
    start = ring.audit(ring.entrance(word))
    law = material_law(ring, start)
    count = law["period"]*windows
    target = forecast(law, count)
    words, orders = [], {}
    for h in (0, 1):
        for high in (False, True):
            end, order, code, source = walk(ring, start, (h, 0), high)
            back, inv, undo, label = walk(ring, end, (h, 0), not high, True)
            if back != start or code != undo[::-1] or source != label:
                raise ArithmeticError("graph reversal")
            check([source, end.material], [law["source"], law["permutation"]])
            if not high:
                words.append(code)
            check(code, words[h])
            orders[f"{h}/{int(high)}"] = sha256(canonical([order, inv])).hexdigest()
    actual = {"source": source, "permutation": end.material}
    labels = tuple(range(len(end.material)))
    first, second = target["initial"]
    for frame in target["frames"]:
        check(labels[source], frame["sample"])
        labels = tuple(labels[j] for j in end.material)
        check([labels.index(first), labels.index(second)], [frame["a"], frame["b"]])
    check(labels, start.material)
    target.update(period=law["period"], schedule=orders, transport=actual)
    return target, words


def row_stats(frame, gamma):
    if not frame["sign"]:
        return {"cuts": 1, "blocked": 1}
    x, y, d = gamma
    g2 = x*x+y*y
    local = frame["memory"]["local"]
    steps = sum(name == "swap" for name, _ in frame["memory"]["relay"]["word"])
    return {"cuts": 1, "adjacent": 1, "orthogonal": int(g2 == 0),
            "partial": int(0 < g2 < d*d), "perfect": int(g2 == d*d),
            "visible": int(g2 > 0), "local_visible": int(g2 > 0 and local["same"]),
            "dirty_visible": int(g2 > 0 and local["same"] and not local["clean"]),
            "relay_only": int(g2 > 0 and not local["same"]), "swaps": steps,
            "quadrature_loss": int(x != 0 and y != 0)}


def pair_trace(geometry, ops, clock, save, stats):
    first, second = geometry["initial"]
    projected = geometry["transport"]
    field = prepare(clock)
    initial = {1 << first: field, 1 << second: rotate(field, 1)}
    states = initial
    samples = []
    for pair, frame in enumerate(geometry["frames"], 1):
        old = states
        states = material_operator(states, ops, projected)
        if material_operator(states, ops, projected, True) != old:
            raise ArithmeticError("material cut inverse")
        a, b = frame["a"], frame["b"]
        check(sorted(states), sorted((1 << a, 1 << b)))
        arm_a, arm_b = states[1 << a], rotate(states[1 << b], -1)
        if norm(arm_a) != norm(field)*4**pair or norm(arm_b) != norm(arm_a):
            raise ArithmeticError("unmixed occupation")
        gamma = overlap(arm_a, arm_b)
        index = None
        if frame["sign"]:
            readings = observe(arm_a, arm_b, frame["sign"], frame["memory"])
            index = save(readings)
        samples.append((*gamma, index))
        tally = row_stats(frame, gamma)
        for table in stats:
            table.update(tally)
    digest = sha256(canonical(states)).hexdigest()
    # Use the full endpoint only. The reverse computes every drive from the
    # current material bit string, with neither earlier amplitudes nor drive tape.
    for _ in geometry["frames"]:
        states = material_operator(states, ops, projected, True)
    if states != initial:
        raise ArithmeticError("lost the relative material phase")
    # Readout inverses restore the initial stationary record on both branches.
    # The reverse transport leaves it untouched, so undo its preparation here.
    write = (("copy", second),)
    for bits in states:
        pos = bits.bit_length()-1
        tag = record(pos, 0, write)
        if tag != int(pos == second) << second or record(pos, tag, write):
            raise ArithmeticError("initial which-position record")
    return {"samples": samples, "final": digest}


def visibility(gamma):
    x, y, d = gamma
    return {"squared": ratio(x*x+y*y, d*d), "quadrature": ratio(max(abs(x), abs(y)), d)}


def entrances(cfg):
    base = spec("M43")
    for cohort, name, ring, word in inputs(base):
        if cohort == "larger":
            yield "prior", name, ring, word
    other = {**base, "larger": {"sizes": cfg["new_sizes"], "directions": cfg["directions"]}}
    for cohort, name, ring, word in inputs(other):
        if cohort == "larger":
            yield "new", name, ring, word


def artifacts():
    cfg = spec("M45")
    check(cfg["memory"], POLICIES)
    check(cfg["analyzers"], list(range(4)))
    check([cfg["q"], cfg["marks"], cfg["cuts"]],
          [spec("M43")[k] for k in ("q", "markers", "cuts")])
    settings = [Setting(*values) for values in product(cfg["q"], cfg["marks"], cfg["cuts"])]
    data, tally, readings, ids = {}, {}, [], {}

    def save(item):
        key = canonical(item)
        if key not in ids:
            ids[key] = len(readings)
            readings.append(item)
        return ids[key]

    words = ops = None
    for cohort, name, ring, seed in entrances(cfg):
        if name in data:
            raise ArithmeticError("repeated entrance")
        geometry, observed = physical(ring, seed, cfg["windows"])
        if words is None:
            words, ops = observed, maps(spec("M43"), observed)
        check(observed, words)
        counts = tally.setdefault(cohort, {"gates": Counter(), "all": Counter(),
                                           "intact": Counter(), "cuts": {}, "clocks": {}})
        count = counts["gates"]
        count["entrances"] += 1
        count["never_adjacent"] += int(not any(f["sign"] for f in geometry["frames"]))
        for frame in geometry["frames"]:
            count["visits"] += 1
            if frame["sign"]:
                count["adjacent"] += 1
                for gate, _ in frame["memory"]["relay"]["word"]:
                    count[gate] += 1
        trials = {}
        for clock, mode in product(cfg["clock"], settings):
            rows = [counts["all"], counts["cuts"].setdefault(mode.cut, Counter()),
                    counts["clocks"].setdefault(clock, Counter())]
            if mode.cut == "none" and mode.marker == "off":
                rows.append(counts["intact"])
            trials[clock+"/"+mode.key] = pair_trace(geometry, ops[mode.key], clock, save, rows)
        data[name] = {"cohort": cohort, "geometry": geometry, "trials": trials}
    readout.cache_clear()
    passed = all(item["intact"]["visible"] > 0 for item in tally.values())
    result = {"groups": tally, "distinct_readouts": len(readings),
              "trials": sum(len(item["trials"]) for item in data.values()), "pass": passed}
    return result, {"M45-mixers.json.gz": canonical({"cases": data, "readouts": readings})}

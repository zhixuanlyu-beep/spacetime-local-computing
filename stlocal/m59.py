"""M59. Check a local alternative to complementary pairs in the M43 geometry."""
from collections import Counter
from itertools import product

from .edition import spec
from .evidence import canonical
from .stream_law import material_turn, predict
from .stream_ring import StreamRing
from .stream_runs import closure, compare, lost_cell, mismatch, roots


def turns(s, t):
    ring = StreamRing(s, t)
    rows, histogram = [], Counter()
    for (word, bits, _), start in roots(ring, False):
        p = predict(ring, start)
        width = material_turn(ring, start, p)
        m = p.length-p.visits
        histogram[(bits.count("1"), m)] += 1
        rows.append([word, bits, m, width])
    return dict(rows=rows, length=t+5, by_mass=[[a, b, n] for (a, b), n in sorted(histogram.items())])


def small(s, t):
    ring = StreamRing(s, t)
    audit, runs = closure(ring), []
    for (word, bits, delays), start in roots(ring, True):
        p = predict(ring, start)
        low, high = compare(ring, start, p.visits)
        runs.append([word, bits, *delays, p.visits, low["events"], high["events"],
                     low["inverse_reorders"], high["inverse_reorders"]])
    return dict(audit=audit, runs=runs)


def experiment(s, t, word, bits, *, enabled=True, closes=None):
    ring = StreamRing(s, t, enabled)
    start = ring.entrance(word, bits)
    p = predict(ring, start)
    pair = compare(ring, start, closes or 3*p.visits+1, detail=closes is not None)
    return dict(s=s, t=t, word=word, cells=bits, inputs=p.inputs, quotas=p.quotas, runs=pair)


def stress(s, t):
    w = s+t-2
    bits = ("10"*t)[:t-1]
    even = sum(1 << i for i in range(0, w, 2))
    all_one = (1 << w)-1
    strings = ("0"*(t-1), "1"*(t-1), bits, "".join(sorted(bits, reverse=True)))
    return [experiment(s, t, word, sub) for word, sub in product(
            (0, all_one, even, all_one ^ even), strings)]


def comparisons(w):
    if w["orders"] != ["low", "high"]:
        raise ValueError("unknown ordering")
    data, table = {}, {}
    for key in w["policies"]:
        data[key], table[key] = {}, {}
        for bits in w["strings"]:
            obj = experiment(w["s"], w["t"], w["word"], bits,
                             enabled=key == "rise", closes=w["closures"])
            data[key][bits] = obj
            events, fast, f, c, _, _ = obj["runs"][0]["read"][-1]
            table[key][bits] = dict(fast=fast, center=w["closures"], hands=[f, c],
                                    events=[events, obj["runs"][1]["events"]])
    return table, data


def artifacts():
    cfg = spec("M59")
    base = {f"{s}/{t}": small(s, t) for s, t in cfg["closure_sizes"]}
    cycles = {f"{s}/{t}": turns(s, t) for s, t in product(cfg["cycle_sizes"], repeat=2)}
    large = [row for args in cfg["larger"] for row in stress(*args)]
    table, examples = comparisons(cfg["witness"])
    controls = [mismatch(s, t, high) for s, t in ((2, 4), (5, 6)) for high in (False, True)]
    small_rows = [row for obj in base.values() for row in obj["runs"]]
    counts = {name: sum(row["audit"][name] for row in base.values()) for name in ("roots", "cuts")}
    for name in ("edges", "squares"):
        counts[name] = [sum(row["audit"][name][i] for row in base.values()) for i in (0, 1)]
    turns_by_rate = Counter()
    for obj in cycles.values():
        for _, _, m, _ in obj["rows"]:
            turns_by_rate[(obj["length"], obj["length"]-m)] += 1
    by_size = [[a, b, value] for (a, b), value in sorted(turns_by_rate.items())]
    result = dict(closure=counts, free_pairs=len(small_rows),
                  free_unequal=sum(v[5] != v[6] for v in small_rows),
                  free_reordered=sum(sum(v[-2:]) for v in small_rows),
                  stress_pairs=len(large),
                  stress_unequal=sum(x["runs"][0]["events"] != x["runs"][1]["events"] for x in large),
                  returns=sum(turns_by_rate.values()), fast_center_count=by_size,
                  witnesses=table, blocked_steps=[len(r["path"]) for r in controls],
                  bounds=cfg["pass"])
    raw = dict(closure=base, turns=cycles, larger=large, comparisons=examples,
               conflicting=controls, truncated=lost_cell())
    return result, {"M59-streams.json.gz": canonical(raw)}

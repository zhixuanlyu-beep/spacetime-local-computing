"""M52. An always-on detector in the causal interior of the mirror ring."""
from collections import Counter
from fractions import Fraction
from itertools import product
import sys

from .detector_runs import geometries, prepare, trial
from .edition import spec
from .evidence import canonical
from .record_station import basis_check


def census(entries):
    counts = Counter()
    onset, per_visit = Counter(), Counter()
    example = None
    best, difference = None, Fraction(-1)
    # Archived JSON sorts keys. Break ties in the declared preparation order
    # even if a reader reconstructs from that archive.
    setup = spec("M52")["preparation"]
    settings = [f"{clock}/{q}" for clock, q in product(setup["clocks"], setup["q"])]
    for key in sorted(entries, key=lambda k: tuple(map(int, k.split("/")))):
        group = entries[key]
        counts["devices"] += 1
        a, b = group["frontiers"]
        counts["genuinely_reordered"] += sum(int(r["different_inverse"]) for r in (a, b))
        counts["out_of_entrance"] += sum(sum(r["out_of_entrance"]) for r in (a, b))
        for l, h in zip(a["work_at_read"], b["work_at_read"], strict=True):
            counts["frontier_pairs"] += 1
            counts["unequal_work"] += h > l
            counts["max_extra_work"] = max(counts["max_extra_work"], h-l)
        for p in settings:
            row = group["effects"][p]
            counts["conditions"] += 1
            counts["input_columns_recovered"] += 2*2*2  # two instruments, two orders, two inputs
            counts["explicit_inputs_recovered"] += 8*row["explicit"]
            first = None
            for i, (e, values) in enumerate(zip(row["scatter"], row["readings"], strict=True), 1):
                counts["observations"] += 1
                bins = [Fraction(*v) for v in values["pure"]]
                span = max(bins)-min(bins)
                counts["phase_sensitive"] += bool(span)
                counts["off_diagonal"] += bool(e[2] or e[3])
                counts["complete"] += span == 1
                if span:
                    per_visit[i] += 1
                    if first is None:
                        first = i
                    if example is None:
                        example = [key, p, i]
                if span > difference:
                    best, difference = [key, p, i], span
            counts["responding"] += first is not None
            if first is not None:
                onset[first] += 1
        for left, right, label in (("k1/0", "z/0", "clock"), ("k1/1", "z/1", "clock"),
                                   ("k1/0", "k1/1", "q"), ("z/0", "z/1", "q")):
            rows = [group["effects"][k]["readings"] for k in (left, right)]
            for u, v in zip(*rows, strict=True):
                counts[label+"_contrasts"] += 1
                counts[label+"_changed"] += u["pure"] != v["pure"]
    if counts["phase_sensitive"] != counts["off_diagonal"]:
        raise ArithmeticError("quadrature sensitivity did not match the local effect")
    return {"counts": dict(counts), "first_response": dict(onset), "by_visit": dict(per_visit),
            "example": example, "max_span_example": best,
            "max_span": [difference.numerator, difference.denominator],
            "pass": bool(example and counts["unequal_work"] and counts["explicit_inputs_recovered"])}


def artifacts():
    p = spec("M52")
    geometry, setup = p["geometry"], p["preparation"]
    controls = basis_check()
    entries = {}
    for key, ring, seed, site in geometries(geometry):
        board, routes = prepare(ring, seed, site, geometry)
        items = {}
        for clock, q in product(setup["clocks"], setup["q"]):
            items[f"{clock}/{q}"] = trial(board, geometry["b"], seed, site, routes, clock, q,
                                          explicit=seed == 0)
        entries[key] = {"frontiers": [r.stats() for r in routes], "effects": items}
        if len(entries) % 16 == 0:
            print("M52 verified", len(entries), "detector placements", file=sys.stderr, flush=True)
    return {"local_basis_checks": controls, **census(entries)}, {"M52-records.json.gz": canonical(entries)}

"""Coherent, uneven cuts of the M43 chamber."""
from collections import Counter

from .chamber_runs import inputs
from .edition import spec
from .evidence import canonical
from .pulse_checks import collision, grams, patches
from .pulse_ideals import explore
from .pulse_order import stream_order
from .pulse_runs import fringes, run


def artifacts():
    cfg = spec("M46")
    small, streams = {}, {}
    summary, live = Counter(), Counter()
    ranks = set()
    pairs = cfg["stream"]["pairs"]
    for group, key, ring, word in inputs(spec("M43")):
        first = ring.entrance(word)
        for b in (0, 1):
            name = f"{key}/{b}"
            if group == "small":
                rec = explore(ring, first, b, cfg["ideal_limit"])
                small[name] = rec
                ranks.update(k for k, _ in rec["rank_counts"])
                summary.update({k: rec[k] for k in ("ideals", "arcs", "diamonds", "unequal",
                                                   "different_graph", "halves", "conditional")})
                summary["instances"] += 1
                summary["max_ideals"] = max(summary["max_ideals"], rec["ideals"])
                summary["larger_than_both"] += rec["orders"] > max(rec["single"])
                continue
            routes = [stream_order(ring, first, b, pairs, high) for high in (False, True)]
            for clock, q in cfg["stream"]["preparations"]:
                dual = [run(ring, word, b, clock, q, pairs, order) for order in routes]
                left, right = dual
                if left["arrivals"] != right["arrivals"] or left["returns"] != right["returns"]:
                    raise ArithmeticError("priority-dependent field or drive")
                live["comparisons"] += 1
                live["different_end"] += left["end"] != right["end"]
                live["different_work"] += left["work"] != right["work"]
                streams[f"{name}/{clock}/{q}"] = dual
                for row in dual:
                    live.update(runs=1, closures=pairs)
                    live.update({k: int(row[k]) for k in ("work", "actual_waits", "conditional",
                                                         "different_halves", "other_inverse", "outside")})
                    for k, val in row["issuer"].items():
                        live["max_"+k] = max(live["max_"+k], val)
    traces = fringes()
    visible = [int(q) for q, data in traces.items() if len(set(map(tuple, data["off"]))) > 1]
    inner = grams()
    raw = {"ideals": small, "streams": streams, "gram_charts": inner}
    report = {"small": dict(summary), "streams": dict(live), "observed_ranks": sorted(ranks),
              "patch_tests": patches(), "gram_charts": len(inner), "collision": collision(),
              "fringes": traces, "visible": visible,
              "pass": bool(summary["unequal"] and live["actual_waits"] and visible)}
    return report, {"M46-pulses.json.gz": canonical(raw)}

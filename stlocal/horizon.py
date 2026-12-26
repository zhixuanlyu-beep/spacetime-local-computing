"""Post-hoc change of M22 source length, with explicit state and edge limits.

Only the reachability question is quotiented. Physical work is remeasured on
one genuine, live, shortest syntax for each newly reached output.
"""
from collections import Counter
from itertools import combinations

from .components import load_library
from .edition import spec
from .evidence import check
from .logic import bit_rows
from .m22 import compare_service
from .paired import MASKS, planes, reference, valid_source


def extend(op, a, b, ones):
    if op == "and":
        return a & b
    if op == "or":
        return a | b
    if op == "xor":
        return a ^ b
    if op == "nand":
        return ones ^ (a & b)
    raise ValueError("unknown operation")


def shortest(cfg):
    """Breadth first, retaining multiplicities even when two masks agree."""
    n = cfg["width"]
    size = 1 << (1 << n)
    ones = size-1
    ops = cfg["ops"]
    check(ops, list(MASKS))
    initial = tuple(sum(b[i] << j for j, b in enumerate(bit_rows(n))) for i in range(n))
    front = {tuple(sorted(initial)): (initial, ())}
    reached, census = {}, []
    total, states, reason = 0, 1, "length"
    for level in range(1, cfg["max_length"]+1):
        count_before, earlier = len(reached), total
        positions = tuple(combinations(range(n+level-1), 2))
        future = {}
        for values, history in front.values():
            for op in ops:
                for a, b in positions:
                    if total == cfg["edge_cap"]:
                        reason = "edge_cap"
                        break
                    total += 1
                    result = extend(op, values[a], values[b], ones)
                    child = None
                    if result not in reached:
                        child = history+((op, a, b),)
                        if not valid_source(n, child):
                            raise ValueError("dead instruction in a first witness")
                        check(planes(n, child), result)
                        check([reference(child, x) for x in bit_rows(n)],
                              [(result >> j) & 1 for j in range(1 << n)])
                        reached[result] = child
                        if len(reached) == size:
                            reason = "all"
                            break
                    if level < cfg["max_length"]:
                        new = values+(result,)
                        key = tuple(sorted(new))
                        if key not in future:
                            if states >= cfg["state_cap"]:
                                reason = "state_cap"
                                break
                            future[key] = new, child or history+((op, a, b),)
                            states += 1
                if reason != "length":
                    break
            if reason != "length":
                break
        census.append({"length": level, "source_states": len(front), "transitions": total-earlier,
                       "new_states": len(future), "new_tables": len(reached)-count_before,
                       "covered": len(reached), "traversed_layer": (total-earlier ==
                                      len(front)*len(positions)*len(ops))})
        if reason != "length":
            break
        front = future
    return reached, {"stop": reason, "layers": census, "states": states, "edges": total,
                     "missing": sorted(set(range(size))-reached.keys())}


def expansion(cfg, legacy):
    n = cfg["width"]
    reached, data = shortest(cfg)
    difference = {}
    for entry in legacy["candidates"]:
        difference.setdefault(entry["truth"], len(entry["program"]))
    check({str(t): len(w) for t, w in reached.items() if len(w) <= 3},
          {str(t): k for t, k in difference.items()})
    fresh = {t: w for t, w in reached.items() if t not in difference}
    totals, raw = compare_service(n, fresh, load_library(), spec("M22"))
    done = Counter()
    for item in raw.values():
        for engine, run in item["engines"].items():
            if run["status"] == "complete":
                done[engine] += 1
    data.update({"previous": len(difference), "new": len(fresh), "service": totals,
                 "completed_batches_per_engine": dict(done)})
    return data, {"witnesses": {str(t): w for t, w in reached.items()}, "service": raw}

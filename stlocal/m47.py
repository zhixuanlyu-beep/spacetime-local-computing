"""M47. Audit three readout domains with exactly the same M42 state and drive."""
from collections import Counter, deque

import numpy as np

from .active_grade import identity
from .boolean import checked_roles
from .components import load_library
from .edition import spec
from .evidence import canonical, check
from .m39 import improvement, store
from .m40 import FIELDS, exported, references
from .mode_batch import targets
from .predictive_checks import certify
from .rail_compile import check_deposit, compile_readout, swaps
from .rail_polynomial import fit
from .signed_support import Bound, STYLES


def lift(plan, table):
    """Grading only. Lift the independently obtained minimal behavior to its rails."""
    count = len(table)
    coordinates = np.zeros((count, len(plan.initial)), dtype=np.int64)
    coordinates[0] = plan.initial
    assigned = {0}
    queue = deque([0])
    targets = np.array([entry[1:] for entry in table], dtype=np.int64)
    for_check = [np.array(p) for p in plan.moves]
    while queue:
        i = queue.popleft()
        for u, j in enumerate(targets[i]):
            if int(j) not in assigned:
                coordinates[j] = coordinates[i, for_check[u]]
                assigned.add(int(j))
                queue.append(int(j))
    if len(assigned) != count:
        raise ValueError("unreachable reference")
    for u, p in enumerate(for_check):
        if not np.array_equal(coordinates[targets[:, u]], coordinates[:, p]):
            raise ValueError("inconsistent lift")
    numerator = np.array([v for v, _, _ in table], dtype=np.int64)*plan.denominator
    masses = numerator.sum(axis=1, keepdims=True)//plan.denominator
    if np.any(masses <= 0) or np.any(numerator % masses):
        raise ArithmeticError("reference precision")
    values = numerator//masses
    ids = coordinates[:, plan.variables] @ (1 << np.arange(len(plan.variables), dtype=np.int64))
    widths = plan.denominator.bit_length()*np.arange(values.shape[1], dtype=np.int64)
    outputs = values @ (1 << widths)
    projection = set(zip(ids.tolist(), outputs.tolist(), strict=True))
    if len({x for x, _ in projection}) != len(projection):
        raise ArithmeticError("projected rails do not specify a readout")
    return (coordinates, values, targets), projection


def lower(old, limits, roles):
    results = {}
    for style in STYLES:
        try:
            results[style] = compile_readout(old["basis"], old["output_den"], style, limits, roles)
        except Bound as exc:
            results[style] = str(exc)
    return results


def grade(old, baseline, attempts, table, roles, programs):
    original = old["hardware"]
    common = swaps(baseline["word"], baseline["scratch"], original["breakdown"]["readout"]//2)
    sample = next((result for result in attempts.values() if not isinstance(result, str)), None)
    if sample:
        embedding, required = lift(sample.layout, table)
    costs, proofs = {}, {}
    for style, result in attempts.items():
        if isinstance(result, str):
            costs[style] = {"status": result}
            continue
        graph = result.graph
        if (sample.layout != result.layout or not required <= set(result.table)
                or style == "reachable" and required != set(result.table)):
            raise ArithmeticError("wrong compilation domain")
        check_deposit(result)
        new = swaps([g.as_list() for g in graph.program.gates], graph.program.scratch, graph.bill["old"])
        if common != new:
            raise ArithmeticError("drive update changed")
        bill = certify(graph, roles, embedding)
        check([bill["state"], bill["preparation_x"]], [original["state"], original["preparation_x"]])
        costs[style] = {"status": "compiled", **store(programs, graph.program, bill)}
        proofs[style] = result.certificate()
    metrics = {k: original[k] for k in FIELDS}
    metrics["readout"] = original["breakdown"]["readout"]
    candidates = {k: v for k, v in costs.items() if v["status"] == "compiled"}
    candidates["original"] = metrics
    frontier = [k for k, c in candidates.items() if not any(improvement(v, c) for v in candidates.values())]
    best = min(frontier, key=lambda k: (candidates[k]["gates"], candidates[k]["wires"],
                                        k == "reachable", k))
    return {"behavior": old["behavior"], "original": metrics, "hardware": costs, "proof": proofs,
            "earlier": old["earlier"], "frontier": frontier, "best": best,
            "old_limit": old["previous"]["status"] == "budget", "minimal": len(table)}


def comparisons(pairs):
    return {"count": len(pairs), "wins": sum(improvement(a, b) for a, b in pairs),
            "losses": sum(improvement(b, a) for a, b in pairs),
            "gate_reductions": sum(a["gates"] < b["gates"] for a, b in pairs),
            "wire_reductions": sum(a["wires"] < b["wires"] for a, b in pairs),
            "more_wires": sum(a["wires"] > b["wires"] for a, b in pairs),
            "same_prices": sum((a["wires"], a["gates"]) == (b["wires"], b["gates"]) for a, b in pairs),
            "reference": {k: sum(b[k] for _, b in pairs) for k in ("gates", "wires")},
            "candidate": {k: sum(a[k] for a, _ in pairs) for k in ("gates", "wires")}}


def panel(rows):
    original = [row["original"] for row in rows]
    report = {"settings": len(rows), "distinct": len({r["behavior"] for r in rows}),
              "original": {k: sum(v[k] for v in original) for k in (*FIELDS, "readout")},
              "best": dict(Counter(r["best"] for r in rows)), "styles": {}}
    for style in STYLES:
        ready = [r for r in rows if style in r["proof"]]
        work = [r["hardware"][style] for r in ready]
        proofs = [r["proof"][style] for r in ready]
        prices = {}
        for name in ("original", *STYLES, "cache", "recompute", "direct", "linear"):
            if name == style:
                continue
            group = [(r["hardware"][style], r["original"] if name == "original" else
                      r["hardware"][name] if name in STYLES else r["earlier"][name])
                     for r in ready if name == "original" or name in r["proof"] or name in r["earlier"]]
            prices[name] = comparisons(group)
        report["styles"][style] = {
            "outcomes": dict(Counter(r["hardware"][style]["status"] for r in rows)),
            "compiled": len(work), "graphs": len({v["graph"] for v in work}),
            "totals": {k: sum(v[k] for v in work) for k in FIELDS},
            "peak": {k: max((v[k] for v in work), default=0) for k in ("gates", "wires", "temporary")},
            "parts": {k: sum(v["breakdown"][k] for v in work)
                      for k in ("old", "new", "controlled", "unconditional")},
            "both_unshared": 2*sum(v["polynomial"]["unshared"] for v in proofs),
            "domains": {k: sum(v[k] for v in proofs) for k in ("patterns", "traversed", "states")},
            "comparison": prices}
    return report


def artifacts():
    cfg = spec("M47")
    previous = exported("M42", "M42-switches.json.gz")
    roles = checked_roles(load_library())
    cases, programs = {}, {}
    fit.cache_clear()
    # Complete all compilations before constructing any resolving optical state.
    ready = {name: lower(row, cfg["limits"], roles) for name, row in previous["cases"].items()}
    fit.cache_clear()
    for name, pair in targets():
        for view, table in references(pair, cfg["limits"]["states"]):
            key = name+"/"+view
            old = previous["cases"][key]
            check(identity(view, table), old["behavior"])
            baseline = previous["programs"][old["hardware"]["graph"]]
            cases[key] = grade(old, baseline, ready[key], table, roles, programs)
    check(sorted(cases), sorted(ready))
    first = {}
    for k in sorted(cases):
        first.setdefault(cases[k]["behavior"], cases[k])
    groups = {"all": panel(list(cases.values())), "distinct": panel(list(first.values())),
              "prior_limit": panel([row for row in cases.values() if row["old_limit"]])}
    passed = all(g["styles"]["reachable"]["comparison"]["original"]["wins"] == g["settings"]
                 for g in groups.values())
    result = {"groups": groups, "pass": passed}
    return result, {"M47-readout.json.gz": canonical({"cases": cases, "programs": programs})}

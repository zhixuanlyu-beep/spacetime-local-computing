"""Independently account for physical M26 installations, calls and returns."""
from collections import Counter
from hashlib import sha256

from .deployment import execute
from .evidence import canonical, check


def audit(jobs, recipes, keep, measured, trace):
    """Recompute from gate arities and the command tape, without Shelf prices."""
    hits, expected = [], []
    uses, loads, categories = Counter(), Counter(keep), Counter()
    by_macro = {}
    parent = 0
    for j in jobs:
        parent += 2*j.scratch
        expected.append(j.wanted)
        for index, (k, _, macro) in enumerate(j.plan.sequence):
            hit = k in keep
            uses[k] += 1
            hits.append(int(hit))
            if not hit:
                loads[k] += 1
            role = "node" if macro is None else "macro"
            if not j.method.startswith("parts/"):
                role = "whole"
            kind = "forward" if index <= j.scratch else "cleanup"
            categories[role+"_"+kind+"_calls"] += 1
            if hit:
                categories[role+"_"+kind+"_hits"] += 1
            if macro is not None and kind == "forward":
                row = by_macro.setdefault(str(macro), {"calls": 0, "hits": 0, "tables": set(),
                                                       "hit_tables": set()})
                row["calls"] += 1
                row["tables"].add(format(j.plan.truth, "016x"))
                if hit:
                    row["hits"] += 1
                    row["hit_tables"].add(format(j.plan.truth, "016x"))
    for row in by_macro.values():
        for key in ("tables", "hit_tables"):
            row[key] = sorted(row[key])
    check(trace["outputs"], expected)
    check(trace["hits"], hits)
    events = Counter()
    final = 0
    for k, count in loads.items():
        p = recipes[k].program
        sites = len(p.gates)
        contacts = sum(len(g.ports) for g in p.gates)+p.width
        events["description"] += count
        events["install"] += count*sites
        events["connect"] += count*contacts
        events["validate"] += count*(sites+p.width)
        events["disconnect"] += count*contacts
        events["retire"] += count*sites
        if k in keep:
            final += contacts+sites
    for k, count in uses.items():
        p = recipes[k].program
        events["binding"] += count
        events["attach"] += count*(p.inputs+1)
        events["gates"] += count*len(p.gates)
        events["lane_return"] += count*p.width
        events["detach"] += count*(p.inputs+1)
    if keep:
        events["probe"] = len(hits)
        events["retain"] = len(hits)*len(keep)
    occupied = sum(len(recipes[k].program.gates) for k in keep)
    check(measured["events"], dict(events))
    check(measured["work"], sum(events.values()))
    check(measured["allocation"], occupied)
    check(measured["sites"], occupied)
    check(measured["gate_intervals"], occupied*len(hits))
    check(measured["activations"], sum(loads.values()))
    check(measured["cleanup"], final)
    check(measured["hits"], sum(hits))
    check(measured["diagnostics"], events["gates"]+events["lane_return"])
    return {"service": measured["work"], "parent": parent, "billed": measured["work"]+parent,
            "categories": dict(categories), "macro_detail": by_macro,
            "uses": {str(k): v for k, v in sorted(uses.items())},
            "loads": {str(k): v for k, v in sorted(loads.items())},
            "jobs": len(jobs), "outputs_sha256": sha256(canonical(expected)).hexdigest()}


def run(jobs, catalog, cfg, keep):
    sites = sum(len(catalog[k].program.gates) for k in keep)
    measured, trace = execute(jobs, catalog, cfg, limit=sites, fixed=keep)
    report = audit(jobs, catalog, keep, measured, trace)
    return {"keep": keep, "measured": measured, "trace": trace, "audit": report}


def exercise(method, prefix_catalog, decision, limits, cfg, unseen):
    """Every distinct deployed set runs on a real graph, including unused keys."""
    jobs = method.stream(limits, unseen=unseen)
    recipes = method.recipes if unseen else prefix_catalog
    runs, index = [], {}

    def repeat(keep):
        if keep not in index:
            index[keep] = len(runs)
            runs.append(run(jobs, recipes, cfg, keep))
        return index[keep]

    repeat(())
    by_cap = {}
    for capacity, policies in decision["policies"].items():
        by_cap[capacity] = {"cold": {"run": 0, "selector": 0}}
        for policy, choice in policies.items():
            keys = tuple(choice["keep"])
            if any(k < 0 or k >= len(prefix_catalog) for k in keys):
                raise ValueError("selected an unavailable description")
            if sum(len(prefix_catalog[k].program.gates) for k in keys) > int(capacity):
                raise ValueError("over budget")
            idx = repeat(keys)
            check(runs[idx]["measured"]["sites"], choice["sites"])
            by_cap[capacity][policy] = {"run": idx, "selector": choice["selector"]}
            if not unseen:
                check(runs[0]["audit"]["billed"] - runs[idx]["audit"]["billed"], choice["saving"])
    return {"runs": runs, "policies": by_cap}

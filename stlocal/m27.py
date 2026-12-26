"""Native discovery and full-context service, without a shared instruction grammar."""
from random import Random

from .edition import spec
from .evidence import canonical
from .native_search import discover
from .native_service import serve


def curves(n, outcome, rows, service, limits):
    budgets = limits["budgets"][str(n)]
    served = set(service["served"])
    first = outcome["first"]
    shuffled = {k: [] for k in budgets}
    trials = [r[0] for r in rows]
    for i in range(limits["shuffles"]):
        sample = trials.copy()
        Random(limits["seed"]+i).shuffle(sample)
        for k in budgets:
            shuffled[k].append(len(set(sample[:k])-{None}))
    points = {}
    for k in budgets:
        active = [j for j, value in enumerate(first) if value and value <= k]
        points[str(k)] = {"discovered": len(active), "served": len(served.intersection(active)),
                          "rows_per_order": k*(2 << n), "shuffled": shuffled[k]}
    return points


def compare(budget, panel):
    groups = {}
    for engine, item in panel.items():
        found = {j for j, rank in enumerate(item["discovery"]["first"]) if rank and rank <= budget}
        groups[engine] = {"discovered": found, "served": found.intersection(item["service"]["served"])}
    rev = groups["reversible"]
    paired = {}
    for engine in ("IC-S", "IC-P"):
        ic = groups[engine]
        margins = [len(rev[k])-len(ic[k]) for k in rev]
        paired[engine] = {"counts": margins, "passes": min(margins) >= 0 and max(margins) > 0,
                          "sets": {k: {"reversible_only": sorted(rev[k]-ic[k]),
                                       "ic_only": sorted(ic[k]-rev[k])} for k in rev}}
    return {"budget": budget, "comparisons": paired,
            "passes": all(row["passes"] for row in paired.values())}


def campaign(cfg, progress=None):
    summary, evidence, decisions = {}, {}, {}
    for n in cfg["widths"]:
        for mode in cfg["modes"]:
            key = f"{n}/{mode}"
            panel, records = {}, {}
            for engine in cfg["engines"]:
                if progress:
                    progress(key, engine, "start")
                result, rows, first = discover(n, mode, engine, cfg)
                if progress:
                    progress(key, engine, "search")
                service, examples = serve(n, mode, engine, first, cfg)
                if progress:
                    progress(key, engine, "service")
                records[engine] = {"rows": rows, "first": examples}
                panel[engine] = {"discovery": result, "service": service,
                                 "budget": curves(n, result, rows, service, cfg["limits"])}
            decisions[key] = compare(max(cfg["limits"]["budgets"][str(n)]), panel)
            summary[key], evidence[key] = panel, records
    return ({"panels": summary, "decision": decisions,
             "bounded": all(row["passes"] for row in decisions.values())}, evidence)


def artifacts():
    summary, evidence = campaign(spec("M27"))
    return summary, {"M27-native.json.gz": canonical(evidence)}

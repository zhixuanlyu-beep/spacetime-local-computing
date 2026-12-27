"""M49 transaction costs. Never purchase an ID after skipping its predecessor."""
from bisect import bisect_right
from collections import Counter
from itertools import accumulate

from .delivery_domain import essential

STAGES = ("probe", "validation", "service")
KINDS = ("found", "validated", "delivered")


def cash(record):
    bill = Counter()
    for order in record["orders"].values():
        for k, v in order["charges"].items():
            if k.endswith("_peak"):
                bill[k] = max(bill[k], v)
            else:
                bill[k] += v
        bill["wrong"] += len(order["wrong"])
        bill["missing"] += len(order["missing"])
        bill["bad_return"] += len(order["bad_return"])
    bill["work"] = bill["forward"]+bill["reverse"]
    bill["rows"] = record["loads_per_order"]*len(record["orders"])
    bill["wrong_order"] = record["wrong_order"]
    bill["programs"] = 1
    bill["passed"] = int(record["passed"])
    for k, v in record["installed"].items():
        bill["installed_"+k] += v
    return bill


def charges(panel, order, tested):
    seen, rows, hits = set(), [], {}
    for rank, ident in enumerate(order["ids"], 1):
        index = str(ident)
        result = panel["rows"][index]["observation"]
        a, b = result[5:7]
        observation = Counter(work=a[0]+b[0], rows=len(result[3])+len(result[4]),
                              rejected=int(result[0] is None), material=result[2],
                              peak=max(a[2], b[2]), candidates=1)
        item = {"probe": observation}
        truth = result[0]
        if truth is not None and truth not in seen:
            seen.add(truth)
            hits[str(truth)] = [rank, ident]
            entry = tested[index]
            if entry["truth"] != truth or entry["validation"]["passed"] != bool(entry["service"]):
                raise ValueError("incorrect first or admission decision")
            item["truth"] = truth
            for stage in STAGES[1:]:
                if entry[stage]:
                    item[stage] = cash(entry[stage])
        rows.append(item)
    if hits != order["first"]:
        raise ValueError("wrong discovery rank")
    return rows


def meter(rows, until):
    """A pure probe baseline, probe + validation, or the full end-to-end policy."""
    phases = STAGES[:STAGES.index(until)+1]
    costs = [sum(r[k]["work"] for k in phases if k in r) for r in rows]
    return list(accumulate(costs, initial=0))


def afford(rows, curve, limit, until):
    """Account even for an unfinished last candidate. Credit only complete ones."""
    if limit < 0:
        raise ValueError("negative cap")
    n = bisect_right(curve, limit)-1
    residual = limit-curve[n]
    record = {"count": n, "limit": limit, "spent": curve[n], "partial": 0,
              "censored": n == len(rows) and residual > 0}
    if n < len(rows):
        record["partial"] = residual
        record["next_full"] = curve[n+1]
        for phase in STAGES[:STAGES.index(until)+1]:
            if phase in rows[n]:
                charge = rows[n][phase]["work"]
                if residual < charge:
                    record["blocked"] = {"phase": phase, "paid_in_phase": residual, "price": charge}
                    break
                residual -= charge
        else:
            raise ArithmeticError("unexplained cutoff")
    return record


def at(rows, rank, n):
    bills = {k: Counter() for k in STAGES}
    tables = {k: [] for k in KINDS}
    for item in rows[:rank]:
        for k in STAGES:
            if k not in item:
                continue
            for metric, v in item[k].items():
                if metric.endswith("peak"):
                    bills[k][metric] = max(bills[k][metric], v)
                else:
                    bills[k][metric] += v
        if "truth" not in item:
            continue
        tables["found"].append(item["truth"])
        for k, stage in zip(KINDS[1:], STAGES[1:]):
            if stage in item and item[stage]["passed"]:
                tables[k].append(item["truth"])
    for entries in tables.values():
        entries.sort()
    return {"rank": rank, "tables": tables, "costs": {k: dict(v) for k, v in bills.items()},
            "counts": [len(tables[k]) for k in KINDS],
            "full_support": [sum(len(essential(t, n)) == n for t in tables[k]) for k in KINDS],
            "total": sum(b["work"] for b in bills.values())}


def contrast(a, b):
    return {k: {"gained": sorted(set(b[k])-set(a[k])), "lost": sorted(set(a[k])-set(b[k]))}
            for k in KINDS}


def compare(panel, tested, cfg):
    ledgers = {k: charges(panel, row, tested) for k, row in panel["orders"].items()}
    curves = {k: {phase: meter(rows, phase) for phase in STAGES} for k, rows in ledgers.items()}
    points = {k: {} for k in ledgers}
    cuts, decisions = {}, {}
    for control in ("fixed", *STAGES):
        data, differences, censored = {}, [], False
        for rank in cfg["budgets"]:
            bills = {}
            for order in ledgers:
                if control == "fixed":
                    bound = {"count": rank, "censored": False}
                else:
                    cap = curves["original"][control][rank]
                    bound = afford(ledgers[order], curves[order][control], cap, control)
                pos = bound["count"]
                if str(pos) not in points[order]:
                    points[order][str(pos)] = at(ledgers[order], pos, cfg["n"])
                censored |= bound["censored"]
                bills[order] = bound
            x, y = [points[k][str(bills[k]["count"])] for k in ("original", "ports")]
            differences.append(y["counts"][2]-x["counts"][2])
            data[str(rank)] = {"payments": bills, "sets": contrast(x["tables"], y["tables"])}
        cuts[control] = data
        decisions[control] = {"delta": differences, "censored": censored,
                              "passes": None if censored else min(differences) >= 0 and max(differences) > 0}
    return {"cuts": cuts, "decisions": decisions, "points": points}


def concise(comparison):
    out = {}
    for condition, cuts in comparison["cuts"].items():
        out[condition] = {}
        for key, cut in cuts.items():
            summary = {}
            for name, paid in cut["payments"].items():
                point = comparison["points"][name][str(paid["count"])]
                summary[name] = {**paid, "counts": point["counts"], "full_support": point["full_support"],
                                 "work": [point["costs"][p].get("work", 0) for p in STAGES],
                                 "total": point["total"]}
            summary["set_changes"] = {k: [len(v["gained"]), len(v["lost"])]
                                      for k, v in cut["sets"].items()}
            out[condition][key] = summary
    return {"decisions": comparison["decisions"], "budgets": out}

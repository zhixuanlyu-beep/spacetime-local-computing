"""M51. Recount gate words, purchased prefixes and costs without the selectors."""
from bisect import bisect_right
from collections import Counter
from hashlib import sha256
from itertools import accumulate, product

from .edition import spec
from .evidence import canonical, check
from .m50 import EXTRA, inputs
from .online_billing import invoice, tasks
from .online_probe import receipts


def measured(rec, programs, old=False):
    p = programs[rec["graph"]]
    digest = sha256(canonical([p["width"], p["scratch"], p["word"]])).hexdigest()
    check(digest, rec["graph"])
    check([len(p["word"]), p["width"], p["scratch"]],
          [rec[k] for k in ("gates", "wires", "temporary")])
    parts = rec["breakdown"]
    deposits = parts["readout"] if old else parts["old"] + parts["new"]
    if not old:
        check(parts["old"], parts["new"])
        check(sum(parts.values()), rec["gates"])
    return [len(p["word"]), p["width"], deposits]


def hardware(data, baseline, report):
    tables, checks = {}, {}
    styles = ("original", "alphabet", "simplex", "reachable")
    for key, previous in baseline["cases"].items():
        case = data["cases"][key]
        check(case["behavior"], previous["behavior"])
        before = measured(previous["hardware"], baseline["programs"], True)
        check(before, [case["original"][k] for k in ("gates", "wires", "readout")])
        metrics = {"original": before}
        for style in styles[1:]:
            row = case["hardware"][style]
            metrics[style] = measured(row, data["programs"])
        selected = min(styles, key=lambda k: (*metrics[k][:2], k == "reachable", k))
        check(selected, case["best"])
        check(len({g-d for g, _, d in metrics.values()}), 1)
        tables[key] = {"costs": metrics, "selected": selected, "states": case["minimal"]}
        checks[key] = [before[0]-before[2], sum(x[0] < before[0] for x in metrics.values())]
    totals = {}
    group = report["groups"]["all"]
    for s in styles:
        target = group["original"] if s == "original" else group["styles"][s]["totals"]
        totals[s] = [sum(row["costs"][s][i] for row in tables.values()) for i in range(3)]
        check(totals[s][:2], [target["gates"], target["wires"]])
    check(len(tables), group["settings"])
    return {"styles": styles, "tables": tables, "totals": totals}, checks


def support(t):
    return sum(any((t >> i ^ t >> (i ^ mask)) & 1 for i in range(16)) for mask in (1, 2, 4, 8))


def stage_cost(trial):
    check(trial["passed"], True)
    total = 0
    for run in trial["orders"].values():
        for kind in ("bad_return", "wrong", "missing"):
            check(run[kind], [])
        total += run["charges"]["forward"] + run["charges"]["reverse"]
    return total


def meter(panel, order, tests):
    """One packed row per attempted ID. A -1 target denotes no new table."""
    rows, seen = [], {}
    for rank, idx in enumerate(order["ids"], 1):
        obs = panel["rows"][str(idx)]["observation"]
        truth, probe = obs[0], obs[5][0]+obs[6][0]
        if truth is None or str(truth) in seen:
            rows.append([idx, -1, 0, probe, 0, 0])
            continue
        seen[str(truth)] = [rank, idx]
        trial = tests[str(idx)]
        check(truth, trial["truth"])
        rows.append([idx, truth, support(truth), probe,
                     stage_cost(trial["validation"]), stage_cost(trial["service"])])
    check(seen, order["first"])
    return rows


def purchase(rows, phase, budget):
    if not phase:
        return budget, False
    prices = [sum(r[3:3+phase]) for r in rows]
    curve = list(accumulate(prices, initial=0))
    pos = bisect_right(curve, budget)-1
    return pos, bool(pos == len(rows) and budget > curve[-1])


def delivery(data, observations, report, cfg):
    panels, audit = {}, {}
    for key, group in data["groups"].items():
        panel = observations[key]
        ledgers = {kind: meter(panel, order, group["tested"]) for kind, order in panel["orders"].items()}
        panels[key] = ledgers
        actual = report["panels"][key]["budgets"]
        checks = audit[key] = {}
        for d, label in enumerate(("fixed", "probe", "validation", "service")):
            for limit in cfg["delivery_limits"]:
                target = actual[label][str(limit)]
                cap = sum(sum(r[3:3+d]) for r in ledgers["original"][:limit]) if d else limit
                sets = {}
                for order, rows in ledgers.items():
                    count, censored = purchase(rows, d, cap)
                    sets[order] = {r[1] for r in rows[:count] if r[1] >= 0}
                    n = len(sets[order])
                    full = sum(r[2] == 4 for r in rows[:count])
                    work = [sum(r[j] for r in rows[:count]) for j in (3, 4, 5)]
                    r = target[order]
                    check([count, censored, [n]*3, [full]*3, work, sum(work)],
                          [r[k] for k in ("count", "censored", "counts", "full_support", "work", "total")])
                    if d:
                        check([cap, sum(work[:d])], [r["limit"], r["spent"]])
                gained = sorted(sets["ports"]-sets["original"])
                lost = sorted(sets["original"]-sets["ports"])
                check([len(gained), len(lost)], target["set_changes"]["delivered"])
                raw = group["comparison"]["cuts"][label][str(limit)]["sets"]["delivered"]
                check([gained, lost], [raw["gained"], raw["lost"]])
                checks[f"{label}/{limit}"] = [cap, gained, lost]
    return panels, audit


def compact(r):
    """Prefix columns identify a program. The remaining integers are raw prices and hits."""
    method = ":".join(v for v in (r["name"], r["rule"], r["ban"]) if v)
    counts = [r["suffix"][role][4]+r["suffix"][role][6] for role in ("bundle", "macro")]
    base = [r[k] for k in ("base", "layout", "policy", "learning", "calls", "hits")]
    return [method, *base, *counts, r["bound"]["lower"], r["bound"].get("exact")]


def compare(rows, rate, paid):
    """Ignore display tie breaking. Price each family and enforce strict inequalities."""
    families = {"whole": [], "node": [], "group": []}
    controls, eligible = [], []
    fixed = gap = None
    for name, base, layout, policy, learn, _, _, bundle, macro, _, exact in rows:
        family = ("node" if name.startswith("parts/") else
                  "group" if name.startswith(("groups/", "arrival/")) else "whole")
        total = base + (layout+policy)*rate + (learn if paid else 0)
        families[family].append(total)
        if (family == "group" and "/learned:" in name and name.count(":") == 1
                and not name.endswith(":cold")):
            if bundle and macro:
                eligible.append((name, total))
        else:
            controls.append(total)
        if name == "shortest:gap":
            fixed, gap = total, total-exact
    limit = min(controls)
    wins = sorted(name for name, v in eligible if v < limit)
    minima = {k: min(v) for k, v in families.items()}
    best = min(minima.values())
    return {**minima, "best": best, "limit": limit, "fixed": fixed, "gap": gap,
            "eligible": bool(eligible), "passes": wins, "primary": "groups/learned:lease" in wins}


def retention(report, cfg):
    p = spec("M50")
    original = receipts(p)
    grid, audit, traces = {}, {}, {}
    for key, panel in original.items():
        for cap in p["primary"]["capacities"]:
            grid[f"{key}/{cap}"] = [compact(r) for r in panel if r["cap"] == cap]
    for primary, rate, paid in product((True, False), p["primary"]["prices"], (True, False)):
        label = f"{'registered' if primary else 'combined'}/{rate}/{'trained' if paid else 'ready'}"
        expected = report["analysis"][label]
        counts, rejected, prices = Counter(), [], {}
        for key, records in grid.items():
            if primary and key.split("/")[1] in EXTRA:
                continue
            valid = [r for r in records if not primary or r[0].split(":")[1] != "gap"]
            result = compare(valid, rate, paid)
            prices[key] = result
            counts.update(conditions=1, any_pass=int(bool(result["passes"])),
                          eligible=int(result["eligible"]), primary=int(result["primary"]),
                          whole_best=int(result["whole"] == result["best"]),
                          whole_beats_group=int(result["whole"] < result["group"]))
            if not primary:
                counts["fixed_beats_group"] += int(result["fixed"] < result["group"])
                if result["fixed"] >= result["group"]:
                    rejected.append(key)
            if rate == 1:
                item = expected["conditions"][key]
                for field in ("whole", "group", "node", "best", "limit"):
                    check(result[field], item[field][0])
                check([result["passes"], result["primary"]], [sorted(item["passes"]), item["primary"]])
                check(result["gap"], item.get("gap_to_offline"))
        observed = dict(counts)
        if not primary:
            observed.update(exceptions=sorted(rejected),
                            max_regret=max(r["fixed"]-r["best"] for r in prices.values()))
        check(observed, expected["counts"])
        audit[label] = prices
    sources, prior = inputs(p["primary"])
    for cohort, w, cap, rule in cfg["intervals"]:
        src = f"{cohort}/{w}"
        stock, tables = tasks(sources[cohort], prior["prefix"][cohort], "shortest")
        log = []
        row = invoice("shortest", cap, rule, "", w, stock, tables, {}, trace=log)
        check([r for r in original[src] if r["name"]=="shortest" and r["cap"]==cap and r["rule"]==rule], [row])
        check(log[-1]["sites"], 0)
        # All chosen whole programs make exactly one invocation per request.
        check([a["job"] for a in log[:-1]], list(range(320)))
        check([sum(a["hit"] for a in log[:-1]), sum(a["rent"] for a in log[:-1])],
              [row["hits"], row["rent"]])
        traces[f"{src}/{cap}/{rule}"] = [
            [r["id"], r["size"], r["sites"], int(r["hit"]), int(r["admit"]),
             r["expired"]+r["victims"], r["active"]] for r in log[:-1]]
    return {"grid": grid, "traces": traces}, audit

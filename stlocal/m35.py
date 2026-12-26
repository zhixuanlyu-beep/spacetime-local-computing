"""Order effects without changing the two-cell grammar (M35)."""
from bisect import bisect_right
from collections import Counter
import gzip
from hashlib import sha256

from .continuation import check_first
from .edition import spec
from .evidence import canonical, check, parse, path_for
from .logic import bit_rows
from .native_search import probe
from .ranking import candidates, digest, orders


def prior(cfg):
    name = "M27-native.json.gz"
    report = parse(path_for("M27").read_bytes())
    data = gzip.decompress((path_for("M27").parent / name).read_bytes())
    check(sha256(data).hexdigest(), cfg["prior_raw"])
    check(report["raw_sha256"][name], cfg["prior_raw"])
    return report["result"]["panels"], parse(data)


def action_meter(rows, sequence):
    costs = [0]
    for i in sequence:
        row = rows[i-1]
        costs.append(costs[-1]+row[5][0]+row[6][0])
    return costs


def witnesses(rows, sequence):
    seen = {}
    for pos, i in enumerate(sequence, 1):
        truth = rows[i-1][0]
        if truth is not None:
            seen.setdefault(truth, (pos, i))
    return seen


def accounting(services, ids):
    totals = Counter()
    for i in ids:
        item = services[str(i)]
        totals["candidates"] += 1
        for label, runs in item["cases"].items():
            totals["failed_contexts"] += int(label in item["failed"])
            for run in runs:
                totals["rows"] += run["rows"]
                for key in ("forward_wrong", "inverse_wrong", "no_inverse"):
                    totals[key] += len(run[key])
                for key in ("work", "inverse", "loads"):
                    totals[key] += run["cost"].get(key, 0)
                totals["peak"] = max(totals["peak"], run["cost"]["peak"])
    return dict(totals)


def curve(rows, seq, first, services, stops):
    seen = sorted((pos, i, truth) for truth, (pos, i) in first.items())
    result = {}
    totals = Counter()
    for j, i in enumerate(seq, 1):
        row = rows[i-1]
        totals["material"] += row[2]
        totals["rejected"] += int(row[0] is None)
        for k, name in ((5, "fifo"), (6, "lifo")):
            totals[name] += row[k][0]
            totals[name+"_peak"] = max(totals[name+"_peak"], row[k][2])
        if j not in stops:
            continue
        ids, found, served, old = [], [], [], []
        for pos, key, truth in seen:
            if pos > j:
                break
            ids.append(key)
            found.append(truth)
            errors = services[str(key)]["failed"]
            if not errors:
                served.append(truth)
            if not set(errors)-{"or_last"}:
                old.append(truth)
        result[j] = {"count": j, "found": sorted(found), "served": sorted(served),
                     "lost_on_new": sorted(set(old)-set(served)), "probe": dict(totals),
                     "service": accounting(services, ids)}
    if 0 in stops:
        result[0] = {"count": 0, "found": [], "served": [], "lost_on_new": [],
                     "probe": {}, "service": {}}
    return result


def build_order(rows, seq, first, services, cfg, caps):
    costs = action_meter(rows, seq)
    work_end = {key: bisect_right(costs, limit)-1 for key, limit in caps.items()}
    cuts = set(cfg["budgets"]) | set(work_end.values()) | {len(seq)}
    points = curve(rows, seq, first, services, cuts)
    work = {}
    for key, j in work_end.items():
        work[key] = {**points[j], "limit": caps[key], "spent": costs[j],
                     "if_one_more": costs[j+1] if j < len(seq) else None}
    return {"permutation": sha256(canonical(seq)).hexdigest(),
            "first": {str(t): entry for t, entry in sorted(first.items())},
            "fixed": {str(k): points[k] for k in cfg["budgets"]}, "work": work,
            "end": points[len(seq)]}


def coverage(row):
    return [len(row[k]) for k in ("found", "served")]


def decision(plans, kind):
    """The claim is about counts. Preserve directional set losses beside them."""
    controls = [k for k in plans if k not in ("ports", "shape")]
    passed, strict = True, False
    cuts = {}
    for key in ("64", "256"):
        panel = {name: row[kind][key] for name, row in plans.items()}
        result = coverage(panel["ports"])
        maxima = [max(len(panel[c][k]) for c in controls) for k in ("found", "served")]
        losses = {name: {v: sorted(set(row[v])-set(panel["ports"][v])) for v in ("found", "served")}
                  for name, row in panel.items() if name != "ports"}
        ranges = [sum(coverage(panel[x])[i] for x in controls if x.startswith("random_"))
                  for i in (0, 1)]
        cuts[key] = {"ports": result, "best_controls": maxima,
                     "shape": coverage(panel["shape"]), "original": coverage(panel["original"]),
                     "reverse": coverage(panel["reverse"]), "eight_shuffle_sums": ranges,
                     "losses": losses}
        passed &= all(a >= b for a, b in zip(result, maxima, strict=True))
        strict |= result[1] > maxima[1]
    return {"cuts": cuts, "nondecreasing": passed, "strict": strict, "passes": passed and strict}


def summary(group):
    plans = group["orders"]
    result = {"size": group["size"], "tested_first_ids": len(group["services"]),
              "unsuccessful_ids": sum(bool(v["failed"]) for v in group["services"].values()),
              "new_context_loss_ids": sum(v["failed"] == ["or_last"]
                                          for v in group["services"].values()),
              "service": accounting(group["services"], group["services"].keys()),
              "exhausted": {k: coverage(v["end"]) for k, v in plans.items()},
              "prefix": {k: {j: coverage(r) for j, r in plan["fixed"].items()}
                         for k, plan in plans.items() if not k.startswith("random_")}}
    if len(plans) > 1:
        for kind in ("fixed", "work"):
            proof = group[kind]
            result[kind] = {**proof, "cuts": {k: {name: number for name, number in v.items()
                                                   if name != "losses"} for k, v in proof["cuts"].items()}}
    return result


def panel(n, mode, engine, cfg, old, archive, data):
    # Determine every permutation before reading the outcome of a single ID.
    trees = candidates(n, mode, engine)
    sequences = orders(trees, n, mode, engine)
    syntax = digest(trees, engine)
    key = f"{n}/{mode}"
    limits = old["limits"]
    if n in cfg["calibration"]:
        if engine != "reversible":
            check(syntax, archive[key][engine]["discovery"]["core_sha256"])
        rows = data[key][engine]["rows"][:len(trees)]
    else:
        inputs = tuple(bit_rows(n+1))
        rows = [probe(n, tree, engine, mode, inputs, limits) for tree in trees]
    check(len(rows), len(trees))
    found = {k: witnesses(rows, seq) for k, seq in sequences.items()}
    chosen = sorted({i for f in found.values() for _, i in f.values()})
    services = {str(i): check_first(n, mode, engine, trees[i-1], rows[i-1][0], cfg, limits)
                for i in chosen}
    costs = action_meter(rows, sequences["original"])
    caps = ({str(k): costs[k] for k in cfg["work_controls"]} if engine != "reversible" else {})
    plans = {k: build_order(rows, seq, found[k], services, cfg, caps)
             for k, seq in sequences.items()}
    group = {"size": len(trees), "syntax": syntax, "outcomes": sha256(canonical(rows)).hexdigest(),
             "orders": plans, "services": services}
    if engine != "reversible":
        group.update(fixed=decision(plans, "fixed"), work=decision(plans, "work"))
    if n in cfg["holdout"]:
        group["rows"] = rows
    return group


def artifacts():
    cfg, old = spec("M35"), spec("M27")
    archive, data = prior(cfg)
    raw, report = {}, {}
    for n in cfg["calibration"]+cfg["holdout"]:
        for mode in cfg["modes"]:
            for engine in [*cfg["engines"], "reversible"]:
                key = f"{n}/{mode}/{engine}"
                item = panel(n, mode, engine, cfg, old, archive, data)
                raw[key], report[key] = item, summary(item)
                print("M35", key, item["size"], len(item["services"]), flush=True)
    return {"panels": report}, {"M35-orders.json.gz": canonical(raw)}

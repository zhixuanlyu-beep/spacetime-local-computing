"""Price address collisions, slot waste and incorrect forecasts separately."""
from collections import Counter
from hashlib import sha256

from .allocation import allocate, gain
from .deployment import execute
from .edition import spec
from .evidence import canonical, check, parse
from .m19 import archive
from .prediction import demand, layouts, seeded, setup, tape, train
from .protocol import ROOT
from .templates import stream

SEALED = "82a812ace58b25e5e4c8ff57b684d645d10418c20bb4bfc32552df2a38fa9c16"
METHODS = ("parts", "fused", "portfolio")


def load_history(args):
    raw = (ROOT/"experiments/m20_history.json").read_bytes()
    check(sha256(raw).hexdigest(), SEALED)
    history = parse(raw)
    check(train(*args), history)
    return history["prefixes"]


def test_streams(bank, size):
    shared = bank["shared"]
    return {"hot": seeded(shared, 20342, size, 0),
            "swap": seeded(shared, 20342, size, 7),
            "cycle": bank["mixed"][::-1], "different": bank["new"],
            "common_parts": shared[1:7]}


def verify_fixed(model, selected, cold, outcome, tape_keys, catalog):
    """Reconcile projected and measured service bills, including idle trained keys."""
    keep = tuple(selected["keep"])
    size = model.validate(keep)
    check(size, selected["gates"])
    metrics, record = outcome
    check(record["outputs"], cold[1]["outputs"])
    check(record["hits"], [int(k in keep) for k in tape_keys])
    check(metrics["hits"], sum(record["hits"]))
    check(metrics["calls"], len(tape_keys))
    check(metrics["allocation"], size)
    check(metrics["work"], sum(metrics["events"].values()))
    check(metrics["work"], cold[0]["work"]-gain(model, Counter(tape_keys), keep))
    check(metrics["cleanup"], sum(model.sizes[k] + sum(map(len, catalog[k].paths))
                                  + catalog[k].program.width for k in keep))
    check(metrics["events"].get("probe", 0), len(tape_keys)*int(bool(keep)))
    check(metrics["events"].get("retain", 0), len(tape_keys)*len(keep))
    check(metrics["peak"]["gate_sites"] <= model.limit + 31, True)
    check(metrics["diagnostics"], cold[0]["diagnostics"])


def static_key(subset):
    return ",".join(map(str, subset)) or "cold"


def evaluate(jobs, catalog, cfg, base, history=None, previous=None):
    """One suffix and one catalog. Only protocol-identical static runs are shared."""
    method = jobs[0].method
    if (history is None) == (previous is None):
        raise ValueError("need either a sealed history or an existing comparison")
    cold = previous["cold"] if previous else execute(jobs, catalog, base)
    check(cold[1]["outputs"], [j.wanted for j in jobs])
    keys = [key for t in jobs for key, _ in t.operations()]
    counts = demand(jobs)
    fixed = {"cold": cold}
    rows, dynamic = {}, {}
    for label, model in layouts(cfg, base, method, catalog):
        chosen = {"oracle": allocate(model, counts)}
        if history is not None:
            chosen["history"] = history["decisions"][label]
        for source, decision in chosen.items():
            keep = tuple(decision["keep"])
            key = static_key(keep)
            if key not in fixed:
                fixed[key] = execute(jobs, catalog, base, model.limit, fixed=keep)
            result = fixed[key]
            verify_fixed(model, decision, cold, result, keys, catalog)
            if source == "oracle":
                check(decision["predicted_saving"], cold[0]["work"]-result[0]["work"])
                if previous and model.policy == "packed":
                    check(result[0]["work"], previous[str(model.limit)]["oracle"][1]["work"])
            chosen[source] = dict(decision, replay=key, service=result[0]["work"],
                                  cleanup=result[0]["cleanup"], hits=result[0]["hits"])
        if history is not None:
            regret = chosen["history"]["service"]-chosen["oracle"]["service"]
            check(regret >= 0, True)
            chosen["regret"] = regret
        rows[label] = chosen
        if model.policy == "direct":
            if previous:
                i = cfg["limits"]["placements"].index(model.seed)
                local = previous[str(model.limit)]["local"][i]
            else:
                local = execute(jobs, catalog, base, model.limit, seed=model.seed)
            check(local[1]["outputs"], cold[1]["outputs"])
            check(local[0]["work"], sum(local[0]["events"].values()))
            check(local[0]["diagnostics"], cold[0]["diagnostics"])
            dynamic[label] = local
    return {"counts": sorted(counts.items()), "prefix": history["prefix_cold"]["work"] if history else None,
            "layouts": rows, "fixed": fixed, "local": dynamic}


def decomposition(record, label):
    """An exact signed difference, without treating a dropped cleanup as deployable."""
    rows = record["layouts"]
    cap = label.split("/")[0]
    dynamic = record["local"][label][0]
    direct = rows[label]["oracle"]
    padded = rows[cap+"/padded"]["oracle"]
    packed = rows[cap+"/packed"]["oracle"]
    fields = {
        "before_cleanup": dynamic["work"]-dynamic["cleanup"]-direct["service"]+direct["cleanup"],
        "terminal_cleanup": dynamic["cleanup"]-direct["cleanup"],
        "collisions": direct["service"]-padded["service"],
        "padding": padded["service"]-packed["service"]}
    check(min(fields["collisions"], fields["padding"]) >= 0, True)
    check(sum(fields.values()), dynamic["work"]-packed["service"])
    return fields


def verdict(costs):
    """Each row is ordered as parts / fused / portfolio."""
    savings = [min(b, c)-a for a, b, c in costs]
    return {"work": costs, "saving": savings, "win": sum(v > 0 for v in savings),
            "tie": savings.count(0), "split": min(savings) > 0, "whole": max(savings) < 0}


def summarize(records, cap):
    # Canonical JSON sorts string keys, so use the protocol's placement order
    # even when rebuilding the comparison directly from the compressed records.
    labels = [f"{cap}/direct/{'id' if seed is None else seed}"
              for seed in spec("M20")["limits"]["placements"]]
    check(sorted(labels), sorted(s for s in records["parts"]["local"] if s.startswith(f"{cap}/")))
    rs = [records[m] for m in METHODS]
    figures = {
        "local": verdict([[r["local"][s][0]["work"] for r in rs] for s in labels]),
        "cold": verdict([[r["fixed"]["cold"][0]["work"] for r in rs]])}
    components = {m: [decomposition(records[m], s) for s in labels] for m in METHODS}
    regret = {}
    for shape in ("direct", "padded", "packed"):
        group = labels if shape == "direct" else [f"{cap}/{shape}"]
        controls = [[r["layouts"][s] for r in rs] for s in group]
        figures["oracle_"+shape] = verdict([[c["oracle"]["service"] for c in cs] for cs in controls])
        if rs[0]["prefix"] is None:
            continue
        regret[shape] = [[c["regret"] for c in cs] for cs in controls]
        for name, price, include_prefix in (("suffix", 0, False), ("paid", 1, False),
                                            ("high", 4, False), ("all", 1, True)):
            work = []
            for cs in controls:
                work.append([c["history"]["service"] + price*c["history"]["selector"]
                             + (r["prefix"] if include_prefix else 0)
                             for r, c in zip(rs, cs, strict=True)])
            figures[name+"_"+shape] = verdict(work)
    confirmed = [shape for shape in ("direct", "padded", "packed") if regret
                 and figures["paid_"+shape]["split"] and figures["all_"+shape]["split"]]
    return {"comparisons": figures, "local_less_packed": components, "regret": regret,
            "accepted_layouts": confirmed}


def totalize(groups):
    result = {}
    for comparison in groups[0]["comparisons"]:
        cells = [g["comparisons"][comparison] for g in groups]
        result[comparison] = {"groups": len(cells), "split": sum(c["split"] for c in cells),
                              "whole": sum(c["whole"] for c in cells),
                              "wins": sum(c["win"] for c in cells), "ties": sum(c["tie"] for c in cells),
                              "pairs": sum(len(c["work"]) for c in cells)}
    return result


def artifacts():
    args = setup()
    cfg, base, bank, aligned, catalogs = args
    check(list(catalogs), list(METHODS))
    history = load_history(args)
    length = cfg["limits"]["test"]
    future = test_streams(bank, length)
    check(sorted(history), sorted(future))
    existing = archive("M17-deployments.json.gz")
    evidence = {"sealed": SEALED, "prefix_decisions": history}
    report = {"sealed": SEALED, "methods": METHODS, "direct_order": cfg["limits"]["placements"]}
    for phase, streams in (("known", bank), ("forecast", future)):
        blocks, summaries, totals = {}, [], Counter()
        for family, sample in streams.items():
            records = {}
            prefix = history[family] if phase == "forecast" else None
            support = None
            for method, catalog in catalogs.items():
                jobs = stream(sample, aligned, method, length)
                if prefix:
                    overlap = {j.plan.index for j in jobs} & {item[0] for item in prefix["tape"]}
                    support = sorted(overlap)
                    if family in ("different", "common_parts"):
                        check(support, [])
                prior = existing[f"{family}/{length}"][method] if not prefix else None
                decisions = prefix["policies"][method] if prefix else None
                row = evaluate(jobs, catalog, cfg, base, decisions, prior)
                records[method] = row
                totals["fixed_including_cold"] += len(row["fixed"])
                totals["dynamic"] += len(row["local"])
                totals["oracle_choices"] += len(row["layouts"])
                if prefix:
                    totals["trained_choices"] += len(row["layouts"])
                totals["new_suffix_runs"] += len(row["fixed"])+(len(row["local"]) if prefix else -1)
            blocks[family] = {"tape": tape(jobs), "modules": records}
            for cap in cfg["limits"]["gate_sites"]:
                summaries.append({"family": family, "limit": cap, "shared_classes": support,
                                  **summarize(records, cap)})
        totals["new_suffix_jobs"] = totals["new_suffix_runs"]*length
        evidence[phase] = blocks
        report[phase] = {"runs": dict(totals), "totals": totalize(summaries), "groups": summaries}
    return report, {"M20-allocations.json.gz": canonical(evidence)}

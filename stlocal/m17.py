"""Same allocation cap for reusable parts, fused whole graphs and compiler choice."""
from collections import Counter
from itertools import chain

from .deployment import execute, workload
from .edition import spec
from .evidence import check, canonical
from .logic import bit_rows
from .selection import selected
from .templates import Task, challenge_bank, compile_bank, stream


def score(measurements, limit):
    result = {}
    for name, report in measurements.items():
        block = report[str(limit)]
        metrics = [sample[0] for sample in block["local"]]
        work = [m["work"] for m in metrics]
        result[name] = {
            "work": work, "mean": sum(work)/len(work),
            "hits": [m["hits"] for m in metrics], "calls": metrics[0]["calls"],
            "peak_gates": max(m["peak"]["gate_sites"] for m in metrics),
            "static_work": block["oracle"][1]["work"],
            "static_keep": block["oracle"][0],
            "no_build_price": [m["without_construction"] for m in metrics],
            "cold_work": report["cold"][0]["work"]}
    lower = [min(x, y) for x, y in zip(result["fused"]["work"], result["portfolio"]["work"],
                                        strict=True)]
    gain = [full - split for full, split in zip(lower, result["parts"]["work"], strict=True)]
    return {"budget": limit, "methods": result, "parts_savings": gain,
            "strict_parts_win": min(gain) > 0, "strict_whole_win": max(gain) < 0}


def exhaustive(aligned, catalog, cfg):
    """Check even the segmented execution for every canonical source and target."""
    seen, audited = set(), 0
    for plan, _ in aligned.values():
        if plan.index in seen:
            continue
        seen.add(plan.index)
        width = plan.term.width
        jobs = tuple(Task(plan, x, y, y ^ ((plan.truth >> j) & 1), "parts")
                     for j, x in enumerate(bit_rows(width)) for y in (0, 1))
        execute(jobs, catalog, cfg, cfg["limits"]["gate_budgets"][0])
        audited += len(jobs)
    return audited


def artifacts():
    cfg = spec("M17")
    _, library, parts, trained, _ = selected()
    check(cfg["limits"]["period"], trained["selection"]["period"])
    streams = challenge_bank()
    check(sorted(streams), sorted(cfg["families"]))
    bound, catalogs, proof = compile_bank(chain.from_iterable(streams.values()), library, parts)
    counts = {name: {"entries": len(tables),
                     "classes": len({bound[v][0].index for v in tables})}
              for name, tables in streams.items()}
    check(counts["renamed"]["classes"], 1)
    proof["segmented_trials"] = exhaustive(bound, parts, cfg)
    proof["description_gates"] = {k: sum(len(r.program.gates) for r in cat)
                                   for k, cat in catalogs.items()}
    series, raw, totals = [], {}, Counter()
    for family, vectors in streams.items():
        for n in cfg["jobs"]:
            entries, expected = {}, None
            for method, catalog in catalogs.items():
                jobs = stream(vectors, bound, method, n)
                report = workload(jobs, catalog, cfg)
                outputs = report["cold"][1]["outputs"]
                if expected is not None:
                    check(outputs, expected)
                expected = outputs
                entries[method] = report
                count = 1 + len(cfg["limits"]["gate_budgets"]) * (1+len(cfg["limits"]["placements"]))
                totals["executions"] += count
                totals["tasks"] += n*count
            raw[f"{family}/{n}"] = entries
            for cap in cfg["limits"]["gate_budgets"]:
                row = score(entries, cap)
                series.append({"family": family, "jobs": n, **row})
                if n == max(cfg["jobs"]):
                    totals["parts_wins"] += int(row["strict_parts_win"])
                    totals["whole_wins"] += int(row["strict_whole_win"])
                    totals["pairs"] += 1
    return ({"compilation": proof, "families": counts, "series": series, "totals": dict(totals)},
            {"M17-deployments.json.gz": canonical(raw)})

"""Sealed cross-workflow evaluation of subgraph retention."""
from collections import Counter
from itertools import product

from .evidence import canonical, check
from .motifs import workload, workflow_census
from .retention import serve, turn
from .selection import selected

SUMMARY = ("calls", "hits", "work", "depth", "first_ready", "last_ready", "cleanup_work",
           "gate_intervals", "no_build_price", "extra_rent_per_site", "refusals", "builds")


def automata(periods):
    """Every possible label in the addressed bank, including disabled actions."""
    total = 0
    for k, p, enabled in product(range(6), periods, (False, True)):
        tags = [None] + list(product(range(k % 2, 6, 2), range(1, p)))
        images = []
        for t in tags:
            new = turn(t, k, p, enabled)
            if turn(new, k, p, enabled, True) != t:
                raise ValueError("controller failed to reverse")
            images.append(new)
        if set(images) != set(tags):
            raise ValueError("not a permutation of local states")
        total += len(tags)
    return total


def one_series(cfg, library, catalog, policy, family, n, inject):
    case = cfg["held"]["families"][family]
    jobs = workload(case["shape"], case["keys"], case["repeat"], n)
    expected = [job.expected(catalog) for job in jobs]
    rows, results = {}, {}
    for strategy in cfg["strategies"]:
        seeds = cfg["random"]["seeds"] if strategy == "random" else [None]
        trials = []
        for seed in seeds:
            m, trace = serve(jobs, catalog, library, strategy, policy["period"],
                             policy["frozen"], seed, inject=inject)
            check(trace["outputs"], expected)
            check(m["calls"], n*5)
            check(m["clean_returns"], 2*n*5)
            check(m["refusals"], len(range(2, n*5, 17)) if inject else 0)
            check(m["events"]["gates"] + m["events"]["lane_return"], m["diagnostic_events"])
            trials.append(m)
            rows[strategy if seed is None else f"random_{seed}"] = {
                "seed": seed, "metrics": m, **trace}
        summary = {k: sum(t[k] for t in trials) / len(trials) if len(trials) > 1 else trials[0][k]
                   for k in SUMMARY}
        summary["peak_gates"] = max(t["peak"]["gate_sites"] for t in trials)
        if strategy == "random":
            summary["range"] = [min(t["work"] for t in trials), max(t["work"] for t in trials)]
        results[strategy] = summary
    if len({r["metrics"]["diagnostic_events"] for r in rows.values()}) != 1:
        raise ValueError("strategies evaluated different useful work")
    loc = results["local"]
    saved = {name: row["work"] - loc["work"] for name, row in results.items() if name != "local"}
    summary = {"family": family, "jobs": n, "fault_control": inject, "strategies": results,
               "saved": saved,
               "net_per_hit_vs_description": (round(saved["description"]/loc["hits"], 5)
                                              if loc["hits"] else None),
               "break_even_extra_rent_vs_description": (
                   round(saved["description"]/loc["gate_intervals"], 6)
                   if loc["gate_intervals"] else None)}
    return summary, rows


def artifacts():
    cfg, library, catalog, training, seal = selected()
    held = cfg["held"]
    samples, rows, coverage = {}, [], {}
    for family, case in held["families"].items():
        coverage[family] = workflow_census(case["shape"], case["keys"], catalog)
        for n, inject in [(n, False) for n in held["jobs"]] + [(64, True)]:
            outcome, trace = one_series(cfg, library, catalog, training["selection"], family, n, inject)
            rows.append(outcome)
            samples[f"{family}/{n}/{'fault' if inject else 'normal'}"] = trace
    longest = [row for row in rows if row["jobs"] == max(held["jobs"])]
    wins = Counter()
    for row in longest:
        for name, saving in row["saved"].items():
            wins[name] += int(saving > 0)
    primary = ("description", "frozen", "random")
    decision = {name: [r["family"] for r in longest if r["saved"][name] <= 0] for name in primary}
    cold = {r["family"]: r["saved"]["description"] - training["training_work"] for r in longest}
    return ({"policy_seal": seal, "policy": training["selection"],
             "control_states_tested": automata(cfg["training"]["periods"]),
             "common_certification": training["certification"],
             "training_work": training["training_work"], "workflow_input_checks": coverage,
             "runs": sum(map(len, samples.values())), "series": rows,
             "longest": {"wins": dict(wins), "failed_strictly_better": decision,
                         "supports_general_advantage": not any(decision.values()),
                         "saved_vs_description_after_training_per_stream": cold}},
            {"M14-retention.json.gz": canonical(samples)})

"""M71. Store evidence or a mounted gate image under the same request contract."""
from collections import Counter, defaultdict

from .binding_cache import ONLINE, STATES, bill, requests, stream
from .binding_optimal import abundant, oracle
from .edition import spec
from .evidence import canonical, check
from .retention_tapes import SEAL, sealed

ARCHIVE = "M71-bindings.json.gz"


def trial(tapes, jobs, capacity, rent):
    tasks = tapes["tasks"]
    optimum, path = oracle(tasks, jobs, capacity, rent)
    results = {}
    for mode in (*ONLINE, "oracle"):
        actions = (path if mode == "oracle" else
                   stream(mode, (job[0] for job in jobs), tasks, capacity, rent))
        amounts = bill(tasks, jobs, actions, capacity, rent)
        if amounts["total"] < optimum:
            raise ArithmeticError("policy cheaper than tagged optimum before hints")
        check(amounts["refused"]+amounts["delivered"], len(jobs))
        check(amounts["refused"], sum(i == 4 for i, _, _ in jobs))
        results[mode] = {"path": actions, "bill": amounts}
    check(results["oracle"]["bill"]["total"], optimum)
    if capacity == 19:
        check(abundant(tasks, jobs, rent), optimum)
    return results


def grade(results, length, fee):
    """Oracle and fixed comparators may bypass the identifier service entirely."""
    cost = {name: record["bill"]["total"]+(0 if name == "cold" else length*fee)
            for name, record in results.items()}
    best = min(cost[p] for p in ONLINE)
    bound = min(cost["cold"], cost["oracle"])
    return {"fixed": [p for p in ONLINE if cost[p] == best], "bound": bound,
            "gap": best-bound, "regret": {p: cost[p]-bound for p in ONLINE}}


def scenarios(cfg, tapes):
    records, histogram, worst = {}, defaultdict(Counter), {}
    checks, nominal = Counter(), {}
    for group, data in tapes.items():
        for name in cfg["streams"]:
            for n in cfg["lengths"]:
                jobs = requests(data, name, n)
                for budget in cfg["capacities"]:
                    for rent in cfg["rent"]:
                        key = f"{group}/{name}/{n}/{budget}/{rent}"
                        runs = trial(data, jobs, budget, rent)
                        checks.update(scenarios=1, policy_runs=len(runs), jobs=len(runs)*n,
                                      ample=int(budget == 19))
                        cold = runs["cold"]["bill"]["total"]
                        advantage = cold-runs["oracle"]["bill"]["total"]
                        bills = {p: r["bill"]["total"] for p, r in runs.items()}
                        for h in cfg["hint"]:
                            stats = grade(runs, n, h)
                            winners = stats["fixed"]
                            count = histogram[f"{rent}/{h}"]
                            count.update(winners)
                            count.update(conditions=1, ties=int(len(winners) > 1),
                                         optimal=int(stats["gap"] == 0),
                                         oracle_strict=int(advantage > n*h))
                            checks.update(prices=1)
                            for label, value in {**stats["regret"], "fixed": stats["gap"]}.items():
                                if label not in worst or value > worst[label][0]:
                                    worst[label] = [value, key, h]
                            if [rent, h] == cfg["nominal"] and n == 100:
                                nominal[key] = {"winners": winners, "lower": stats["bound"],
                                                "totals": {p: v+(0 if p == "cold" else n*h)
                                                           for p, v in bills.items()}}
                        records[key] = {"runs": runs, "break_even": [advantage, n]}
    return records, {"checks": dict(checks), "worst": worst, "nominal": nominal,
                     "by_tariff": {k: dict(v) for k, v in histogram.items()}}


def common(cfg, records):
    """Equal observable past implies the same actions until the final marker."""
    cases = Counter()
    for g in ("prior", "new"):
        for cap in cfg["capacities"]:
            for rent in cfg["rent"]:
                for p in ONLINE:
                    base = records[f"{g}/round/100/{cap}/{rent}"]["runs"][p]["path"]
                    for style in cfg["streams"]:
                        root = f"{g}/{style}/"
                        longest = records[root+f"100/{cap}/{rent}"]["runs"][p]["path"]
                        check(base[:20], longest[:20])
                        cases["prefixes"] += 1
                        for t in (20, 40):
                            short = records[root+f"{t}/{cap}/{rent}"]["runs"][p]["path"]
                            check(short[:-1], longest[:t-1])
                            cases["truncations"] += 1
    return cases


def artifacts():
    cfg = spec("M71")
    tapes = sealed(cfg)
    records, summary = scenarios(cfg, tapes)
    summary["checks"].update(common(cfg, records))
    summary["tapes"] = SEAL
    summary["tasks"] = {g: d["tasks"] for g, d in tapes.items()}
    summary["limits"] = [
        "All tagged methods require trusted identity and correct epoch per visit.",
        "The setup charge is paid on every proof miss, including a certified refusal.",
        "The physical trigger and issuer of a trustworthy support count are external.",
        "Planning work is not part of the deployment tariff. The store is classical.",
        "Request order and prices are experimental inputs, not a new material ranking."]
    return summary, {ARCHIVE: canonical({"states": STATES, "scenarios": records})}

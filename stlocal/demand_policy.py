"""M62. Paid single-successor search and order sensitivity."""
from collections import Counter
from functools import lru_cache
from hashlib import sha256

from .demand import screen
from .scope_policy import ALL, Meter, coverage, singletons


def attempt(meter, engine, truth, name, table, policy):
    if policy in ("port_open", "port_link"):
        from .port_algebra import representatives
        mask = representatives(truth, table)
    else:
        mask = screen(policy, engine, truth, table)
    rest = ALL
    if mask:
        if policy in ("connected", "port_link"):
            if meter.query("screen", name, mask):
                return "reject"
            rest ^= mask
        elif meter.query("open", "open", mask):
            return "reject"
    for group in singletons(rest) if policy == "stream" else [rest]:
        if group and meter.query("validate", name, group):
            return "failed"
    return "deliver"


def discover(probes, services, engine, name, table, policy):
    meter = Meter(probes, services, [name])
    manifest = {}
    for k in range(1, len(probes)+1):
        truth = meter.probe(k)
        if truth is None:
            result = "invalid"
        elif str(truth) in manifest:
            result = "skip"
        else:
            result = attempt(meter, engine, truth, name, table, policy)
            if result == "deliver":
                manifest[str(truth)] = k
        meter.finish(result)
    return {"consumer": name, "manifest": manifest, "rows": meter.log, "work": meter.total}


def outcome(doc, services, goals, cap):
    """All comparisons with unobserved outcomes happen after the run."""
    costs, groups, decisions = Counter(), Counter(), Counter()
    misses = refusals = retries = 0
    tried = set()
    for record in doc["rows"]:
        event = record["result"]
        decisions[event] += 1
        for phase, _, mask, price, _ in record["charges"]:
            costs[phase] += price
            groups[phase] += mask.bit_count()
        if event in ("invalid", "skip"):
            continue
        truth = record["truth"]
        retries += int(truth in tried)
        tried.add(truth)
        actual = services[str(record["id"])][doc["consumer"]]["bad"]
        if event == "deliver" and actual:
            raise ArithmeticError("invalid delivery")
        refusals += int(event == "reject" and not actual)
        misses += int(event == "failed")
    if sum(costs.values()) != doc["work"]:
        raise ArithmeticError("incomplete run charges")
    doc["prefixes"] = [coverage(doc["rows"], goals, cap*k//4) for k in range(1, 5)]
    return {"work": doc["work"], "costs": dict(costs), "row_checks": dict(groups),
            "decisions": dict(decisions), "retries": retries,
            "false_refusals": refusals, "failed_validations": misses,
            "available": len(doc["manifest"]),
            "prefixes": [len(b["delivered"]) for b in doc["prefixes"]]}


@lru_cache(None)
def permutations(count):
    return tuple(sorted(range(count), key=lambda i: sha256(f"M62/reorder/{j}/{i+1}".encode()).digest())
                 for j in range(128))


def reprice(probes, services, engine, name, table, policies, stats):
    # No memory other than solved goals. An unsolved candidate always sees
    # exactly its own standalone measurement and the registered screen.
    attempts = {}
    for policy in policies:
        cases = []
        for i, row in enumerate(probes, 1):
            truth = row["truth"]
            if truth is None:
                cases.append((None, row["work"], 0, False))
                continue
            meter = Meter([row], {"1": services[str(i)]}, [name])
            measured = meter.probe(1)
            decision = attempt(meter, engine, measured, name, table, policy)
            meter.finish(decision)
            cases.append((truth, row["work"], meter.total-row["work"], decision == "deliver"))
        attempts[policy] = cases

    def replay(cases, order):
        finish = {}
        paid = 0
        for i in order:
            truth, probe, more, passes = cases[i]
            paid += probe
            if truth is not None and truth not in finish:
                paid += more
                if passes:
                    finish[truth] = paid
        return paid, finish

    def evaluate(order):
        runs = {p: replay(cases, order) for p, cases in attempts.items()}
        cap = runs["full"][0]//2
        return {p: [paid, len(done), sum(v <= cap for v in done.values())]
                for p, (paid, done) in runs.items()}

    primary = evaluate(range(len(probes)))
    if any(primary[p] != [s["work"], s["available"], s["prefixes"][1]] for p, s in stats.items()):
        raise ArithmeticError("order replay failed to reproduce paid selection")
    trials = [evaluate(order) for order in permutations(len(probes))]
    robustness = {}
    for p in attempts:
        gaps = [t[p][2]-max(t["full"][2], t["stream"][2]) for t in trials]
        robustness[p] = {"win": sum(g > 0 for g in gaps), "loss": sum(g < 0 for g in gaps),
                         "tie": gaps.count(0), "sum": sum(gaps), "min": min(gaps), "max": max(gaps)}
    return robustness, trials


def search(cfg, engine, domain, probes, services, name):
    table = domain["tables"][name]
    policies = cfg["strategies"]
    logs = {p: discover(probes, services, engine, name, table, p) for p in policies}
    cap = logs["full"]["work"]
    stats = {p: outcome(doc, services, domain["goals"], cap) for p, doc in logs.items()}
    ref = max(stats[p]["prefixes"][1] for p in ("full", "stream"))
    goals = set(logs["full"]["manifest"])
    preferred = []
    for p, doc in logs.items():
        if not set(doc["manifest"]) <= goals:
            raise ArithmeticError("exhaustive validation lost an attainable goal")
        if set(doc["manifest"]) == goals and stats[p]["prefixes"][1] > ref:
            preferred.append(p)
    robust, trials = reprice(probes, services, engine, name, table, policies, stats)
    return ({"policies": stats, "preferred": preferred, "robustness": robust},
            {"policies": logs, "reorders": trials})

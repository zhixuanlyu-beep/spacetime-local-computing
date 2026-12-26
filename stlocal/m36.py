"""M36. Preserve gate words and compare physical packaging on new tasks."""
from collections import Counter
from hashlib import sha256

from .bundles import choose, intervals
from .edition import spec
from .evidence import canonical, check, parse
from .group_forecast import compile_tasks, prepare, sample
from .group_service import bind, execute
from .protocol import ROOT

SEALED = "3949a375bd168b09dde2f3a868887813ebed8af4daf0b33f58667528f6e2da11"


def seal():
    data = (ROOT / "experiments/m36_prefix.json").read_bytes()
    check(sha256(data).hexdigest(), SEALED)
    public, private = prepare()
    check(public, parse(data))
    return public, private


def program(p):
    return {"inputs": p.inputs, "outputs": p.output_count, "private": p.scratch,
            "word": [g.as_list() for g in p.gates], "witnesses": p.witnesses}


def usage(layouts):
    return sum(sum(dict(a.effort).values()) for a in layouts)


def check_call_cost(layouts, result):
    repeats, rem = divmod(result["jobs"], len(layouts))
    check(rem, 0)
    check(result["service"], result["preinstall_cycle"]+sum(a.work for a in layouts)*repeats)


def run_prefix(name, base, limits):
    _, layouts, programs, tape = base
    data = execute(name, programs, tape, limits, (), 0, True)
    check_call_cost(layouts, data)
    return {"service": data, "planner": usage(layouts), "programs": list(map(program, programs))}


def lower_bound(initial, tasks, limits):
    """All potential prefix chunks resident for free. No probes, rent or planning."""
    n = limits["width"]
    pool = frozenset(c.program for _, blocks in initial for _, c in intervals(n, blocks, limits))
    work = 0
    details = []
    for truth, blocks in tasks:
        choice = choose(n, blocks, limits, pool, "bound")
        work += choice.work+2*(len(blocks)-1)
        details.append({"truth": f"{truth:016x}", "lengths": [c.size for c in choice.chunks],
                        "work": choice.work, "parent": 2*(len(blocks)-1)})
    repetitions, rem = divmod(limits["test"], len(tasks))
    check(rem, 0)
    return {"entries": len(pool), "sites": sum(len(p.gates) for p in pool),
            "tables": details, "suffix": work*repetitions}


def policies(name, base, decisions, tasks, limits, repeat):
    n = limits["width"]
    original, _, saved, _ = base
    partial = name.startswith("groups/")
    lower = lower_bound(original, tasks, limits) if partial else None
    actual, index, allocations = [], {}, {}
    choices = {}

    def visit(cap, mode, selection=None):
        keep = () if not selection else tuple(selection["keep"])
        selector = 0 if not selection else selection["selector"]
        if any(i not in range(len(saved)) for i in keep):
            raise ValueError("non-prefix key")
        active = frozenset(saved[i] for i in keep)
        if sum(len(p.gates) for p in active) > cap:
            raise ValueError("invalid reservation")
        if (mode, keep) not in choices:
            choices[mode, keep] = [choose(n, units, limits, active, mode) for _, units in tasks]
        layouts = choices[mode, keep]
        key = keep, tuple(tuple(c.size for c in item.chunks) for item in layouts)
        if key not in index:
            catalog, tape = bind(n, tasks, layouts, saved)
            if catalog[:len(saved)] != saved:
                raise ArithmeticError("changed prefix entries")
            outcome = execute(name, catalog, tape, limits, keep, cap)
            if lower is not None and outcome["base"] < lower["suffix"]:
                raise ArithmeticError("relaxed lower bound violated")
            index[key] = len(actual)
            actual.append({"service": outcome, "programs": list(map(program, catalog[len(saved):])),
                           "tape": [p.record() for p in tape]})
        ix = index[key]
        run = actual[ix]["service"]
        check_call_cost(layouts, run)
        if selection:
            check(run["sites"], selection["sites"])
        charge = 0 if repeat and mode != "adaptive" else usage(layouts)
        return {"run": ix, "selector": selector, "planner": charge,
                "layouts": [a.stats() for a in layouts]}

    for cap in limits["capacity"]:
        sealed = decisions["policies"][str(cap)]
        simple = "greedy" if partial else "plain"
        panel = {"cold": visit(cap, simple), "history": visit(cap, simple, sealed["history"])}
        if repeat:
            cold, warm = (actual[panel[key]["run"]]["service"]["base"] for key in ("cold", "history"))
            check(cold-warm, sealed["history"]["saving"])
        if partial:
            panel.update(adaptive_cold=visit(cap, "adaptive"),
                         adaptive=visit(cap, "adaptive", sealed["history"]),
                         ban_bundle=visit(cap, "adaptive", sealed["ban_bundle"]))
            if "ban_macro" in sealed:
                panel["ban_macro"] = visit(cap, "adaptive", sealed["ban_macro"])
            for x, y in (("adaptive_cold", "cold"), ("adaptive", "history")):
                if actual[panel[x]["run"]]["service"]["base"] > actual[panel[y]["run"]]["service"]["base"]:
                    raise ArithmeticError("planner missed a legal greedy partition")
        allocations[str(cap)] = panel
    return {"runs": actual, "policies": allocations, "relaxed": lower}


def bill(prefix, suffix, limit, price, fee):
    all_costs = {}
    for name, method in suffix.items():
        first = prefix[name]
        paid = fee if name.endswith("/learned") or name == "shortest_plus" else 0
        for label, choice in method["policies"][limit].items():
            run = method["runs"][choice["run"]]["service"]
            overhead = price*(first["planner"]+choice["planner"]+choice["selector"])
            all_costs[name, label] = first["service"]["base"]+run["base"]+overhead+paid
    return all_costs


def judge(costs, method):
    """Best competing choice is hindsight only. Selection never sees it."""
    def best(condition):
        return min((v, name, key) for (name, key), v in costs.items() if condition(name, key))

    goal = costs[method, "adaptive"]
    whole = best(lambda name, k: not name.startswith(("groups/", "parts/")))
    singles = best(lambda name, k: name.startswith("parts/"))
    own = best(lambda name, k: name == method and k in ("cold", "adaptive_cold", "ban_bundle"))
    alternatives = [whole, singles, own]
    if method == "groups/learned":
        alternatives.append(best(lambda name, k: name == "groups/no_book"))
    cheapest = min(alternatives)
    return {"goal": goal, "whole": whole, "singles": singles, "cheapest": cheapest,
            "greedy": costs[method, "history"], "ban": costs[method, "ban_bundle"],
            "ban_macro": costs.get((method, "ban_macro")), "margin": cheapest[0]-goal}


def decisions(prefix, service, limits, fees):
    claims = {}
    for cap in limits["capacity"]:
        key = str(cap)
        prices = {}
        for p in limits["prices"]:
            ready = bill(prefix, service, key, p, 0)
            paid = bill(prefix, service, key, p, fees)
            prices[str(p)] = {}
            for label in ("learned", "no_book"):
                name = "groups/"+label
                group = service[name]
                sample = group["policies"][key]["adaptive"]
                chosen = group["runs"][sample["run"]]["service"]
                forward = chosen["roles"].get("bundle_forward_hits", 0)
                macro = chosen["roles"].get("macro_forward_hits", 0)
                a, b = judge(ready, name), judge(paid, name)
                lower = group["relaxed"]["suffix"]+prefix[name]["service"]["base"]
                item = {"forward": forward, "macro": macro, "ready": a, "paid": b,
                        "selection": sample["selector"], "test_layout": sample["planner"],
                        "prefix_layout": prefix[name]["planner"], "lower": lower,
                        "ready_passes": a["margin"] > 0 and forward > 0,
                        "paid_passes": b["margin"] > 0 and forward > 0}
                if label == "learned":
                    item["macro_passes"] = (item["paid_passes"] and macro > 0
                                            and b["goal"] < b["ban_macro"])
                prices[str(p)][label] = item
        claims[key] = prices
    return claims


def validate(outcomes):
    reference = None
    for tag, rows in outcomes.items():
        for row in rows:
            if reference is None:
                reference = row["outputs"]
            check(row["outputs"], reference)
    for suffix in ("learned", "no_book"):
        for field in ("gates",):
            counts = {r["events"][field] for mode in ("groups/", "parts/", "whole/")
                      for r in outcomes[mode+suffix]}
            check(len(counts), 1)
        check(outcomes["groups/"+suffix][0]["parent"], outcomes["parts/"+suffix][0]["parent"])


def evaluate(public, private, cfg):
    groups, roles, seen = private
    limits = cfg["limits"]
    train = sum(public["training"].values())
    raw, report = {}, {}
    for name, (rng, bases) in groups.items():
        known = public["prefix"][name]
        first = {k: run_prefix(k, v, limits) for k, v in bases.items()}
        validate({k: [v["service"]] for k, v in first.items()})
        incoming, draws = sample(name, rng, limits, seen)
        unseen, notes = compile_tasks(incoming, cfg, roles, public["books"])
        record = {"prefix": first, "draws": draws, "unseen": notes, "sets": {}}
        result = {}
        stats = Counter()
        for repeat in (True, False):
            section = "repeat" if repeat else "unseen"
            suffix = {}
            for k, base in bases.items():
                tasks = base[0] if repeat else unseen[k]
                suffix[k] = policies(k, base, known["decisions"][k], tasks, limits, repeat)
            validate({k: [r["service"] for r in v["runs"]] for k, v in suffix.items()})
            record["sets"][section] = suffix
            scan = sum(r["scan"] for r in known["rows"]+([] if repeat else notes))
            result[section] = {"scan": scan, "budget": decisions(first, suffix, limits, train+scan)}
        runs = [v["service"] for v in first.values()]+[
            row["service"] for experiment in record["sets"].values()
            for group in experiment.values() for row in group["runs"]]
        for run in runs:
            stats["executions"] += 1
            for key in ("jobs", "calls", "hits", "diagnostics", "loads"):
                stats[key] += run[key]
        result["actual"] = dict(stats)
        raw[name], report[name] = record, result
        print("M36", name, stats["jobs"], stats["calls"], flush=True)
    check(len(seen), public["excluded"]+len(groups)*2*limits["functions_per_half"])
    return {"seal": SEALED, "training": train, "cohorts": report}, {"M36-groups.json.gz": canonical(raw)}


def artifacts():
    public, private = seal()
    return evaluate(public, private, spec("M36"))

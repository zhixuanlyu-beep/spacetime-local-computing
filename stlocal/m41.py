"""M41. A two by two study of rank budgets and dependence-guided suffixes."""
from collections import Counter
import gzip
from hashlib import sha256
import sys

from .active_grade import identity
from .boolean import checked_roles
from .components import load_library
from .dependence_batch import blind
from .edition import spec
from .evidence import canonical, check, parse
from .m39 import seal
from .m40 import (FIELDS, PUBLIC, archive as previous_batch, assess, exported, hardware,
                  measure, references)
from .mode_batch import targets
from .predictive_circuit import compile_predictor
from .protocol import ROOT

FROZEN = "d62ad5ccef0096f29e5b58ffc082095acceb43e46c07edd9afb33a43850959b7"


def archive():
    raw = gzip.decompress((ROOT/"experiments/m41_guesses.json.gz").read_bytes())
    check(sha256(raw).hexdigest(), FROZEN)
    return parse(raw)


def compile_or_reuse(trial, projection, prior, view, roles, cfg, old, programs):
    if projection is not None and "model" in prior:
        check(trial["model"], prior["model"])
        cost = old["hardware"]
        check(cost["status"], "compiled")
        p = compile_predictor(trial["model"], PUBLIC[view], roles).program
        check(cost["graph"], seal([p.width, p.scratch, [g.as_list() for g in p.gates]]))
        return {**cost, "source": "M40"}
    updated = hardware(trial, projection, view, cfg["limits"], roles, programs)
    return {**updated, "source": "M41"}


def evaluate(key, table, trials, old, prior, cfg, roles, programs):
    view = key.rsplit("/", 1)[1]
    check(identity(view, table), old["behavior"])
    check(trials["plain64"]["trial"], prior)
    record = {"minimal": len(table), "behavior": old["behavior"], "output_den": PUBLIC[view],
              "baseline": prior.get("limit", "success"), "grades": {}, "repairs": {}}
    cache = {}
    for method, (cap, enabled) in cfg["policies"].items():
        run = trials[method]
        trial = run["trial"]
        control = trials["plain"+str(cap)]["trial"]
        if not enabled:
            check(run["repairs"], [])
        elif control.get("limit") != "singular":
            check(trial, control)
            check(run["repairs"], [])
        elif not run["repairs"]:
            raise ValueError("missing diagnostic")
        fingerprint = seal(trial)
        if fingerprint not in cache:
            cache[fingerprint] = assess(trial, table)
        result, embedded = cache[fingerprint]
        record["grades"][method] = result
        record["repairs"][method] = len(run["repairs"])
        if method == cfg["primary"]:
            record["hardware"] = compile_or_reuse(trial, embedded, prior, view, roles,
                                                  cfg, old, programs)
    check(record["grades"]["plain64"], old["grades"]["5"])
    return record


def summary(rows, cfg):
    methods = {}
    for policy in cfg["policies"]:
        grading = measure(rows, policy)
        grading["refinements"] = sum(r["repairs"][policy] for r in rows)
        methods[policy] = grading
    costs = [r["hardware"] for r in rows]
    prices = {}
    for name in ("M40", "M41", "all"):
        group = [c for c in costs if c["status"] == "compiled" and name in (c["source"], "all")]
        prices[name] = {"compiled": len(group), "graphs": len({c["graph"] for c in group}),
                        **{k: sum(c[k] for c in group) for k in FIELDS}}
    return {"count": len(rows), "distinct": len({r["behavior"] for r in rows}),
            "methods": methods, "deployment": dict(Counter(c["status"] for c in costs)),
            "prices": prices}


def artifacts():
    cfg, guesses = spec("M41"), archive()
    check(guesses, blind())
    old = exported("M40", "M40-predictors.json.gz")["cases"]
    previous = previous_batch()
    roles = checked_roles(load_library())
    cases, programs = {}, {}
    for name, pair in targets():
        for view, table in references(pair, cfg["limits"]["tuples"]):
            key = name+"/"+view
            cases[key] = evaluate(key, table, guesses[key], old[key], previous[key]["5"], cfg,
                                  roles, programs)
        print("M41 verified", name, file=sys.stderr, flush=True)
    check(sorted(cases), sorted(guesses))
    groups = {name: summary([r for r in cases.values() if name in ("all", r["baseline"])], cfg)
              for name in ("success", "rank", "singular", "all")}
    repair = groups["all"]["methods"]["repair64"]["outcomes"]
    report = {"frozen": FROZEN, "groups": groups, "primary": cfg["primary"],
              "singular_repaired": repair == {"exact": 32, "rank": 4} and
              groups["singular"]["methods"]["repair64"]["outcomes"] == {"exact": 6},
              "larger_budget": groups["rank"]["methods"]["plain128"]["outcomes"] == {"exact": 4},
              "full_representation": groups["all"]["methods"][cfg["primary"]]["outcomes"] == {"exact": 36},
              "full_deployment": groups["all"]["deployment"] == {"compiled": 36}}
    evidence = {"cases": cases, "new_programs": programs}
    return report, {"M41-dependency.json.gz": canonical(evidence)}

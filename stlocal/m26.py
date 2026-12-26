"""Can learned regions pay for a resident graph on unseen functions?"""
from collections import Counter
from hashlib import sha256

from .billing import exercise, run
from .edition import spec
from .evidence import canonical, check, parse
from .forecast import draw, extend, prepare
from .protocol import ROOT

SEALED = "efb474c08823ef64420b465c5061c08cc8947c8bfea8ac1253cede1cd77d2cd7"
PARTS = "parts/learned"


def seal():
    raw = (ROOT / "experiments/m26_prefix.json").read_bytes()
    check(sha256(raw).hexdigest(), SEALED)
    history, contexts = prepare()
    check(history, parse(raw))
    return history, contexts


def fees(method, scan, training):
    """Profile from scratch. The fixed and random alternatives are supplied."""
    if method in ("shortest", "parts/no_book", "whole/no_book"):
        return 0
    if method.endswith("/learned") or method == "shortest_plus":
        return scan+training
    return scan


def summarize(rows):
    totals = {}
    for tag in rows[0]["covers"]:
        cases = [r["covers"][tag] for r in rows]
        totals[tag] = {"gates": sum(c["gates"] for c in cases),
                       "changed": sum(c["saved"] > 0 for c in cases),
                       "saved": sum(c["saved"] for c in cases),
                       "regions": sum(len(c["regions"]) for c in cases),
                       "paired_rows": sum(c["paired_rows"] for c in cases)}
    for name in ("shortest", "shortest_plus"):
        totals[name] = {"gates": sum(r["whole"][name]["gates"] for r in rows),
                        "choices": dict(Counter(r["whole"][name]["choice"] for r in rows))}
    return {"methods": totals, "scan": sum(r["scan"] for r in rows),
            "order_effort": {k: sum(r["effort"][k] for r in rows) for k in rows[0]["effort"]}}


def compare(prefix, service, capacity, price, training, scan, include_prefix, with_learning):
    scores = {}
    for name, method in service.items():
        first = prefix[name]["audit"]["billed"] if include_prefix else 0
        fee = fees(name, scan, training) if with_learning else 0
        for policy, item in method["policies"][capacity].items():
            suffix = method["runs"][item["run"]]["audit"]["billed"]
            scores[name, policy] = first + suffix + price*item["selector"] + fee

    def best(condition):
        return min((v, name, key) for (name, key), v in scores.items() if condition(name, key))

    target = scores[PARTS, "history"]
    whole = best(lambda name, _: not name.startswith("parts/"))
    others = best(lambda name, _: name.startswith("parts/") and name != PARTS)
    identical = best(lambda name, _: name == "whole/learned")
    ban = scores[PARTS, "ban"]
    current = service[PARTS]
    ix = current["policies"][capacity]["history"]["run"]
    audit = current["runs"][ix]["audit"]
    hits = audit["categories"].get("macro_forward_hits", 0)
    margin = min(whole[0], others[0], ban)-target
    return {"learned": target, "same_gates": identical, "whole": whole, "other_parts": others,
            "cold": scores[PARTS, "cold"], "ban": ban, "margin": margin,
            "macro_forward_hits": hits, "passes": margin > 0 and hits > 0}


def comparisons(prefix, suffix, limits, training, scan):
    panels = {}
    for cap in limits["capacity"]:
        prices = {}
        for price in limits["prices"]:
            prices[str(price)] = {
                panel: compare(prefix, suffix, str(cap), price, training, scan, include, learn)
                for panel, include, learn in (("test", False, False), ("all", True, False),
                                              ("from_scratch", True, True))}
        unit = prices["1"]
        passes = unit["all"]["passes"] and unit["test"]["passes"]
        panels[str(cap)] = {"prices": prices, "ready": passes,
                            "paid": passes and unit["from_scratch"]["passes"]}
    return {"budgets": panels, "scan": scan,
            "stable_ready": all(r["ready"] for r in panels.values()),
            "stable_paid": all(r["paid"] for r in panels.values())}


def program(r):
    p = r.program
    return {**r.record(), "inputs": p.inputs, "scratch": p.scratch,
            "word": [g.as_list() for g in p.gates]}


def check_pairing(methods, books):
    reference = None
    for name, runs in methods.items():
        for outcome in runs:
            actual = outcome["trace"]["outputs"]
            if reference is None:
                reference = actual
            check(actual, reference)
    for book in books:
        totals = [r["measured"]["events"]["gates"] for mode in ("whole/", "parts/")
                  for r in methods[mode+book]]
        check(len(set(totals)), 1)


def trial(name, context, history, roles, limits, seen):
    rng, methods = context
    known = history["prefix"][name]
    books = history["books"]
    training = sum(history["training"].values())
    cfg = {"methods": list(methods),
           "limits": {**limits, "cell_span": {k: limits["temporary_gate_sites"] for k in methods}}}
    prefix_catalog = {k: tuple(m.recipes) for k, m in methods.items()}
    prefix = {k: run(m.stream(limits, prefix=True), prefix_catalog[k], cfg, ())
              for k, m in methods.items()}
    check_pairing({k: [r] for k, r in prefix.items()}, books)
    # Reconstruct and authenticate the entire forecast before opening new inputs.
    vectors, draws = draw(name, rng, limits, seen)
    new = extend(vectors, methods, roles, books)
    tables = {"prefix": summarize(known["rows"]), "unseen": summarize(new)}
    archive = {"draws": draws, "unseen": new, "prefix": prefix, "sets": {},
               "materials": {k: {"recipes": [program(r) for r in m.recipes],
                                  "tape": [p.forward for p in m.plans]}
                             for k, m in methods.items()}}
    outcomes = {}
    for key, unseen in (("repeat", False), ("unseen", True)):
        suffix = {}
        for k, m in methods.items():
            pred = known["decisions"][k]
            saved = prefix_catalog[k]
            check([r.record() for r in m.recipes[:len(saved)]], pred["catalog"])
            check([p.forward for p in m.plans[:limits["functions_per_half"]]], pred["tape"])
            suffix[k] = exercise(m, saved, pred, limits, cfg, unseen)
        check_pairing({k: data["runs"] for k, data in suffix.items()}, books)
        archive["sets"][key] = suffix
        scan = tables["prefix"]["scan"] + (tables["unseen"]["scan"] if unseen else 0)
        outcomes[key] = comparisons(prefix, suffix, limits, training, scan)
    runs = list(prefix.values())+[r for case in archive["sets"].values()
                                  for method in case.values() for r in method["runs"]]
    stats = {"executions": len(runs), "jobs": sum(r["audit"]["jobs"] for r in runs)}
    for field in ("calls", "hits", "activations", "diagnostics"):
        stats[field] = sum(r["measured"][field] for r in runs)
    return {"tables": tables, "outcomes": outcomes, "actual": stats}, archive


def artifacts():
    limits = spec("M26")["limits"]
    history, (contexts, roles, seen) = seal()
    summary, records = {}, {}
    for name, context in contexts.items():
        summary[name], records[name] = trial(name, context, history, roles, limits, seen)
    check(len(seen), history["excluded"]+len(contexts)*2*limits["functions_per_half"])
    return {"seal": SEALED, "excluded": history["excluded"], "books": history["books"],
            "training": history["training"], "cohorts": summary}, {
        "M26-service.json.gz": canonical(records)}

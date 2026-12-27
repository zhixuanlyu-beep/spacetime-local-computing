"""M48. Grade frozen guesses only after capturing all queried words and programs."""
from collections import Counter, defaultdict
import gzip
from hashlib import sha256

from .active_grade import identity
from .boolean import checked_roles
from .components import load_library
from .edition import spec
from .evidence import canonical, check, parse
from .holdout_batch import FREEZE, blind
from .holdout_compile import METHODS, lower
from .holdout_reference import obstruction, phase_bins, phase_proof, table_for
from .holdout_sensor import CHALLENGE
from .m39 import store
from .m40 import exported
from .m47 import comparisons
from .predictive_checks import certify
from .predictive_proof import certify_model
from .readout_machine import read
from .signed_checks import embedding

FROZEN = "b7cb8e34ae69a2ffd4d6335e4ac087d25d1c831842244dc446f4766c9255a25b"


def archive():
    raw = gzip.decompress(FREEZE.read_bytes())
    check(sha256(raw).hexdigest(), FROZEN)
    return parse(raw)


def previous():
    """All previously resolved three-view behaviors; ignore the binary port name."""
    known = defaultdict(set)
    old = exported("M38", "M38-active.json.gz")["assignments"]
    later = exported("M41", "M41-dependency.json.gz")["cases"]
    for collection in (old, later):
        for key, case in collection.items():
            if case["behavior"]:
                known[case["behavior"]].add(key)
    return known


def matches(known, table):
    views = ("joint",) if len(table[0][0]) == 4 else ("p", "g")
    return sorted({k for v in views for k in known[identity(v, table)]})


def grades_for(runs, answers, table, challenge=False):
    grades, cache, numeric = {}, {}, {}
    for method, item in runs.items():
        trial = item["trial"]
        log = answers[trial["transcript"]]
        check(sha256(canonical(log)).hexdigest(), trial["transcript"])
        if len(log) != trial["queries"] or sum(len(w) for w, _ in log) != trial["symbols"]:
            raise ArithmeticError("incorrect acquisition bill")
        if table is None and not challenge:
            grades[method] = {"result": "unresolved"}
            continue
        for word, observed in log:
            target = phase_bins(word) if challenge else read(table, word)
            if tuple(observed) != tuple(target):
                raise ArithmeticError(("independent endpoint", word, observed, target))
        if challenge:
            grades[method] = phase_proof(trial)
        else:
            key = sha256(canonical(trial)).hexdigest()
            if key not in cache:
                cache[key] = certify_model(trial, table)
            grades[method], numeric[method] = cache[key]
    return grades, numeric


def grade_one(key, case, answers, known, cfg, roles, programs, bases):
    challenge = key == CHALLENGE
    if challenge:
        meta = obstruction(cfg["limits"]["numerator_bits"])
        table = None
    else:
        meta, table = table_for(key, cfg)
    grades, numeric = grades_for(case["learners"], answers, table, challenge)
    record = {"grades": grades, "reference": meta,
              "behavior": identity("observed", table) if table else None,
              "prior": matches(known, table) if table else []}
    primary = cfg["primary"]
    trial = case["learners"][primary]["trial"]
    plans, options = lower(trial, case["denominator"], cfg["limits"], spec("M47")["limits"], roles)
    check(plans, case["plans"])
    deployed = {}
    if grade_ok(grades[primary]) and not challenge:
        embeddings = {}
        for method, (device, basis) in options.items():
            identifier = plans[method]["basis"]
            if bases.setdefault(identifier, basis) != basis:
                raise ArithmeticError("basis digest mismatch")
            if identifier not in embeddings:
                embeddings[identifier] = embedding(trial["model"], basis, numeric[primary])
            proof = certify(device, roles, embeddings[identifier])
            costs = store(programs, device.program, proof)
            for k in ("gates", "wires", "graph"):
                check(costs[k], plans[method][k])
            deployed[method] = costs
    record["hardware"] = deployed
    return record


def grade_ok(grade):
    return grade["result"] == "exact"


def summarize(names, records, source, cfg):
    grades = {}
    for policy in cfg["learners"]:
        attempts = [source[name]["learners"][policy] for name in names]
        trials = [r["trial"] for r in attempts]
        results = [records[name]["grades"][policy] for name in names]
        grades[policy] = {
            "fit": sum("model" in t and not t["training_errors"] for t in trials),
            "exact_reversible": sum(map(grade_ok, results)),
            "outcomes": dict(Counter(z.get("reason", z["result"]) for z in results)),
            "repairs": sum(len(x["repairs"]) for x in attempts),
            "work": {k: sum(t[k] for t in trials) for k in ("queries", "symbols", "requests")},
            "peak": max((t["queries"] for t in trials), default=0)}
    prices = {}
    for method in METHODS:
        raw = [source[name]["plans"][method] for name in names]
        work = [records[name]["hardware"][method] for name in names if method in records[name]["hardware"]]
        prices[method] = {"statuses": dict(Counter(r["status"] for r in raw)),
                          "lowered": sum(r["status"] == "lowered" for r in raw), "executed": len(work),
                          "totals": {k: sum(r[k] for r in work) for k in
                                     ("gates", "wires", "contacts", "cursor_bits", "rows_per_order")},
                          "peak": {k: max((r[k] for r in work), default=0) for k in ("gates", "wires")}}
    diff = {}
    for a, b in (("plain_low", "plain_high"), ("repair_low", "repair_high"),
                 ("plain_low", "repair_low"), ("plain_high", "repair_high")):
        x, y = [{name for name in names if grade_ok(records[name]["grades"][p])} for p in (a, b)]
        diff[a+"-"+b] = {"gained": len(y-x), "lost": len(x-y)}
    cost = {}
    for a, b in (("split", "unsplit"), ("recoded", "split")):
        work = [records[n]["hardware"] for n in names]
        pairs = [(row[a], row[b]) for row in work if a in row and b in row]
        cost[a+"-"+b] = {**comparisons(pairs), "gained": sum(a in row and b not in row for row in work),
                         "lost": sum(a not in row and b in row for row in work)}
    return {"count": len(names), "historical": sum(bool(records[n]["prior"]) for n in names),
            "distinct": len({records[n]["behavior"] for n in names}-{None}),
            "learners": grades, "interventions": diff, "hardware": prices, "price": cost}


def evaluate(batch):
    cfg, roles, known = spec("M48"), checked_roles(load_library()), previous()
    cases, programs, bases = {}, {}, {}
    for key, raw in sorted(batch["cases"].items()):
        cases[key] = grade_one(key, raw, batch["answers"], known, cfg, roles, programs, bases)
    finite = sorted(set(cases)-{CHALLENGE})
    fresh = {}
    for key in finite:
        if cases[key]["behavior"] and not cases[key]["prior"]:
            fresh.setdefault(cases[key]["behavior"], key)
    names = {"finite": finite, "novel_behaviors": sorted(fresh.values()), "challenge": [CHALLENGE]}
    for clock in cfg["clocks"]:
        names[clock] = [k for k in finite if k.startswith(clock+"/")]
    groups = {k: summarize(v, cases, batch["cases"], cfg) for k, v in names.items()}
    report = {"frozen": FROZEN, "distinct_transcripts": len(batch["answers"]), "groups": groups,
              "unresolved": [n for n in finite if not cases[n]["behavior"]],
              "novel": names["novel_behaviors"], "challenge": cases[CHALLENGE]["reference"]}
    return report, {"M48-transfer.json.gz": canonical({"cases": cases, "programs": programs, "bases": bases})}


def artifacts():
    batch = archive()
    check(batch, blind())
    return evaluate(batch)

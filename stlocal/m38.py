"""M38. Active terminal observations and post-freeze transfer verification."""
from collections import Counter
import gzip
from hashlib import sha256
from math import lcm

from .active_batch import blind, conditions
from .active_grade import grade, identity, summarize
from .boolean import checked_roles
from .components import load_library
from .edition import spec
from .evidence import canonical, check, parse
from .observer_checks import certify
from .observer_circuit import compile_device
from .protocol import ROOT
from .readout_machine import make
from .spectral_observer import reference

FROZEN = "7d762931515f6597a775b11cf102f083b709fdc7f7d2557a9c8df56f0dc6551d"


def archive():
    raw = gzip.decompress((ROOT/"experiments/m38_guesses.json.gz").read_bytes())
    check(sha256(raw).hexdigest(), FROZEN)
    return parse(raw)


def hardware(entries, cfg):
    roles = checked_roles(load_library())
    programs, status = {}, Counter()
    for case in entries.values():
        trial = case["models"]["adaptive3"]
        if case["grades"]["adaptive3"]["result"] != "exact":
            status["unverified"] += 1
            continue
        table = trial["machine"]
        if len(table) > cfg["limits"]["max_compile_states"]:
            status["size"] += 1
            continue
        view = case["view"]
        den = lcm(cfg["views"][view][1], *(sum(x[0]) for x in table))
        if den.bit_length() > cfg["limits"]["numerator_bits"]:
            status["precision"] += 1
            continue
        key = identity(view, table)
        check(key, case["behavior"])
        case["program"] = key
        if key not in programs:
            d = compile_device(table, den, roles)
            cert = certify(d, roles)
            programs[key] = {"checks": cert, "denominator": den, "numbering": d.numbering,
                             "word": [g.as_list() for g in d.program.gates]}
        status["compiled"] += 1
    status["graphs"] = len(programs)
    for k in ("gates", "dirty_round_trips", "rows_per_order"):
        status[k] = sum(p["checks"][k] for p in programs.values())
    return programs, dict(status)


def evaluate(trials, cfg):
    known = make()["devices"]
    entries, refs, unresolved = {}, {}, []
    for domain, label, pair in conditions():
        source = reference(pair, cfg["limits"]["reference"], cfg["views"])
        if "limit" in source:
            unresolved.append(label)
        refs[label] = source
        for view in cfg["views"]:
            data = trials[domain][label][view]
            check(sorted(data), sorted(cfg["policies"]))
            table = source.get("tables", {}).get(view)
            if domain == "known":
                check(table, known[label][view])
            signature = identity(view, table) if table is not None else None
            grades = {k: grade(data[k], table) for k in cfg["policies"]}
            entries[label+"/"+view] = {"cohort": domain, "view": view, "behavior": signature,
                                         "states": len(table) if table else None,
                                         "grades": grades, "models": data}
    panels, distinct = summarize(entries, cfg["policies"])
    programs, cost = hardware(entries, cfg)
    counts = Counter(t["states"] for t in entries.values() if t["states"])
    report = {"frozen": FROZEN, "open": unresolved, "groups": panels, "compilation": cost,
              "state_histogram": sorted(counts.items())}
    # The models are already saved in the immutable observation batch.
    assignments = {key: {k: v for k, v in item.items() if k != "models"}
                   for key, item in entries.items()}
    evidence = {"assignments": assignments, "distinct_held": distinct,
                "reference": refs, "programs": programs}
    return report, {"M38-active.json.gz": canonical(evidence)}


def artifacts():
    cfg = spec("M38")
    trials = archive()
    check(trials, blind())
    return evaluate(trials, cfg)

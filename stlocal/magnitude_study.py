"""Separate post-transfer M48 tests on the rejected nonternary readouts."""
from argparse import ArgumentParser
from collections import Counter
import gzip
from hashlib import sha256
import json

from .boolean import checked_roles
from .components import load_library
from .edition import spec
from .evidence import canonical, check, parse, path_for
from .holdout_reference import table_for
from .m39 import improvement, store
from .m40 import exported
from .m47 import comparisons, lift
from .m48 import archive
from .magnitude import METHODS, build
from .predictive_checks import certify
from .protocol import ROOT
from .rail_compile import check_deposit
from .signed_basis import discover
from .signed_support import Bound

PROTOCOL = "69b39e3bdaa0adbe19f92a96e108e9d08ee74b2516388418e60b5967a1a5a762"
REPORT = ROOT/"benchmarks/M48-magnitudes.json"
RAW = ROOT/"benchmarks/M48-magnitudes.json.gz"


def binding():
    data = (ROOT/"experiments/m48_magnitudes.json").read_bytes()
    check(sha256(data).hexdigest(), PROTOCOL)
    cfg = parse(data)
    check(cfg["methods"], METHODS)
    source = path_for("M48").read_bytes()
    check(sha256(source).hexdigest(), cfg["result_sha256"])
    return cfg, parse(source)["result"]["novel"]


def prepare(source, cfg, limits, roles):
    """No reference, apparatus, measured answers or costs enter this compiler."""
    bank = {}
    for key, case in source.items():
        decision = case["plans"]["recoded"]
        if decision["status"] != "not ternary":
            continue
        model = case["learners"][cfg["primary"]]["trial"]["model"]
        basis = discover(model, cfg["limits"])
        check(sha256(canonical(basis)).hexdigest(), decision["basis"])
        options = bank[key] = {}
        for method in METHODS:
            for cap in limits:
                settings = dict(spec("M47")["limits"], variables=cap)
                try:
                    variant = build(basis, method, case["denominator"], settings, roles)
                    check_deposit(variant, variant.outer())
                except Bound as stop:
                    variant = str(stop)
                options[method+str(cap)] = variant
    return bank


def grade(bank, cfg, roles):
    cases, programs, verified = {}, {}, {}
    for key, options in bank.items():
        data, table = table_for(key, cfg)
        entry = cases[key] = {}
        for label, value in options.items():
            if isinstance(value, str):
                entry[label] = {"status": value}
                continue
            graph = value.graph
            signature = key, value.layout, graph.program.gates
            if signature not in verified:
                numeric, correct = lift(value.layout, table)
                check(sorted(correct), value.table)
                bill = certify(graph, roles, numeric)
                verified[signature] = store(programs, graph.program, bill)
            entry[label] = {"status": "executed", "hardware": verified[signature],
                            "minimal": data["minimal"], "recipe": value.recipe.report(),
                            "prices": value.prices, "patterns": len(value.table),
                            "variables": len(value.layout.variables)}
    return {"cases": cases, "programs": programs}


def panel(names, label, old, cases):
    differences, fallback, outcomes = [], [], Counter()
    decisions = Counter()
    for key in names:
        original = old[key]["hardware"]["split"]
        chosen = original
        if key not in cases:
            chosen = old[key]["hardware"]["recoded"]
            decisions["recoded"] += 1
        else:
            value = cases[key][label]
            outcomes[value["status"]] += 1
            if "hardware" in value:
                price = value["hardware"]
                differences.append((price, original))
                if improvement(price, original):
                    chosen = price
            decisions["split" if chosen is original else "new"] += 1
        fallback.append((chosen, original))
    return {"stops_and_passes": dict(outcomes), "common": comparisons(differences),
            "choices": dict(decisions), "deployed": comparisons(fallback),
            "peak": {k: max(x[k] for x, _ in fallback) for k in ("gates", "wires", "temporary")}}


def analyze():
    cfg, novel = binding()
    roles, params = checked_roles(load_library()), spec("M48")
    bank = prepare(archive()["cases"], params, cfg["limits"], roles)
    evidence = grade(bank, params, roles)
    old = exported("M48", "M48-transfer.json.gz")["cases"]
    finite = sorted(k for k in old if old[k]["behavior"])
    check(sorted(bank), [k for k in finite if "recoded" not in old[k]["hardware"]])
    raw = canonical(evidence)
    groups = {}
    for group, names in (("finite", finite), ("novel_behaviors", novel)):
        rows = groups[group] = {}
        cases = evidence["cases"]
        for cap in cfg["limits"]:
            for method in METHODS:
                label = method+str(cap)
                rows[label] = panel(names, label, old, cases)
            rows["one_hot_vs_binary"+str(cap)] = comparisons([
                (cases[key]["one_hot"+str(cap)]["hardware"], cases[key]["binary"+str(cap)]["hardware"])
                for key in names if key in cases and all(
                    "hardware" in cases[key][m+str(cap)] for m in METHODS)])
    return {"protocol": PROTOCOL, "raw_sha256": sha256(raw).hexdigest(), "groups": groups}, raw


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--write", action="store_true")
    args = p.parse_args()
    report, raw = analyze()
    if args.write:
        REPORT.write_text(json.dumps(report, sort_keys=True, indent=2)+"\n", encoding="utf-8")
        RAW.write_bytes(gzip.compress(raw, mtime=0))
    else:
        check(report, parse(REPORT.read_bytes()))
        if raw != gzip.decompress(RAW.read_bytes()):
            raise ValueError("different magnitude evidence")
    for name, result in report["groups"]["finite"].items():
        print(name, result.get("stops_and_passes"), result.get("deployed", result))


if __name__ == "__main__":
    main()

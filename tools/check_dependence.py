"""Independently check M41's dependence probes, Hankel equations and gates."""
from collections import Counter
from fractions import Fraction
import json
from math import gcd
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
from check_active import fingerprint
from check_observer_graphs import load, require
from check_predictive import certify, circuit, det, replay, scaled
from sector_model import combined


def relation(item, basis, probes, log, ask, scale):
    """Validate the claimed primitive relation without using its search code."""
    def matrix(letter):
        return [[scaled(log[p+letter+s], scale)[j] for s, j in probes] for p in basis]

    u = item["u"]
    require(u in ("0", "1") and len(basis) == item["rank"], "input, rank")
    if u == "1":
        require(det(matrix("0")), "first ambiguous input")
    terms = dict(item["terms"])
    coeff = [terms.get(x, 0) for x in basis]
    require([[x, c] for x, c in zip(basis, coeff) if c] == item["terms"], "prefix order")
    require(gcd(*coeff) == 1 and next(c for c in coeff if c) > 0, "primitive sign")
    last = max(j for j, c in enumerate(coeff) if c)
    shifted = matrix(u)
    # Independent rows before the first dependency have a nonsingular
    # Gram matrix. The recorded combination must annihilate all columns.
    before = shifted[:last]
    require(det([[sum(x*y for x, y in zip(r, t)) for r in before] for t in before]) != 0,
            "not the first dependent row")

    def weighted(columns):
        return [sum(x*y for x, y in zip(col, coeff)) for col in zip(*columns)]
    require(not any(weighted(shifted)), "not a relation in the shifted block")
    initial = weighted(matrix(""))
    column = next(j for j, x in enumerate(initial) if x)
    s, j = probes[column]
    require(s == item["suffix"] and j == item["bin"], "earliest surviving column")
    values = [Fraction(initial[column], scale), Fraction()]
    for m in range(2, item["power"]+1):
        value = Fraction()
        for w, c in item["terms"]:
            bins = ask(w+u*m+s)
            value += Fraction(c*bins[j], sum(bins))
        values.append(value)
    require(values[-1] and not any(values[1:-1]) and values[0], "nonminimal repetition")
    require([Fraction(*v) for v in item["values"]] == values, "combination sequence")


def verify_trials(group, results, cfg, table, prior):
    counts = Counter()
    require(set(group) == set(cfg["policies"]), "methods")
    require(group["plain64"]["trial"] == prior["5"], "prior observations")
    embedded = None
    for policy, (cap, enabled) in cfg["policies"].items():
        run = group[policy]
        trial, fixes = run["trial"], run["repairs"]
        require(enabled or not fixes, "repair during control")
        proof = results[policy]
        first = "plain"+str(cap)
        if enabled and group[first]["trial"].get("limit") != "singular":
            require(group[first] == run, "changed non-targeted hypothesis")
        replay(trial, table, {**cfg["limits"], "rank": cap}, 5, fixes, relation)
        for item in fixes:
            changed = next((h["rank"] for h in trial["history"] if h["rank"] > item["rank"]), None)
            require(changed == item["next_rank"] and
                    (changed or trial.get("limit") == "rank"), "rank gain")
        counts[policy+"_queries"] += trial["queries"]
        counts[policy+"_probes"] += len(fixes)
        if "limit" in trial:
            require(proof["reason"] == trial["limit"], "stop reason")
        else:
            coords = certify(trial["model"], proof, table)
            counts[policy+"_exact"] += 1
            if policy == cfg["primary"]:
                embedded = coords
    return counts, embedded


def main():
    report = json.loads((ROOT / "results/M41.json").read_bytes())
    cfg = json.loads((ROOT / "experiments/m41.json").read_bytes())
    raw = load("results/M41-dependency.json.gz", report["raw_sha256"]["M41-dependency.json.gz"])
    trials = load("experiments/m41_guesses.json.gz", report["result"]["frozen"])
    previous = json.loads((ROOT / "results/M40.json").read_bytes())
    before = load("experiments/m40_guesses.json.gz", previous["result"]["frozen"])
    prior = load("results/M40-predictors.json.gz", previous["raw_sha256"]["M40-predictors.json.gz"])
    require(set(trials) == set(before) == set(raw["cases"]) and len(trials) == 36, "coverage")
    counts, new = Counter(), set()
    for key, batch in trials.items():
        name, view = key.rsplit("/", 1)
        _, table = combined(name, view, {"sector": 8192, "product": 65536})
        item = raw["cases"][key]
        require(item["behavior"] == fingerprint([view, table]), "terminal behavior")
        totals, coordinates = verify_trials(batch, item["grades"], cfg, table, before[key])
        counts.update(totals)
        cost = item["hardware"]
        if cost["status"] == "compiled":
            if cost["source"] == "M40":
                code = prior["programs"][cost["graph"]]
                require(cost == {**prior["cases"][key]["hardware"], "source": "M40"}, "old bill")
            else:
                code = raw["new_programs"][cost["graph"]]
                new.add(cost["graph"])
            model = batch[cfg["primary"]]["trial"]["model"]
            circuit(model, cost, coordinates, table, code, item["output_den"])
            counts["gates"] += len(code["word"])
            counts["wires"] += cost["wires"]
            counts["rows"] += 2*len(table)
        elif cost["status"] == "budget":
            require(cost["gates"] > cfg["limits"]["events"] or cost["wires"] > cfg["limits"]["wires"],
                    "unexplained limit")
        else:
            require(coordinates is None, "unknown stop")
        counts[cost["status"]] += 1
        print("verified", key, flush=True)
    require(new == set(raw["new_programs"]), "new circuits")
    groups = report["result"]["groups"]["all"]
    for name in cfg["policies"]:
        grade = groups["methods"][name]
        require(grade["outcomes"].get("exact", 0) == counts[name+"_exact"]
                and grade["queries"] == counts[name+"_queries"]
                and grade["refinements"] == counts[name+"_probes"], "grade total")
    for metric in ("wires", "gates"):
        require(groups["prices"]["all"][metric] == counts[metric], "cost total")
    print("M41 OK", dict(sorted(counts.items())))


if __name__ == "__main__":
    main()

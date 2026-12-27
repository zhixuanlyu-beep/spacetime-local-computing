"""Independent transfer audit. Requires only Python's standard library."""
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import product
import json
from math import gcd
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
from check_active import fingerprint
from check_dependence import relation
from check_observer_graphs import load, require
from check_predictive import certify, circuit, det, replay
from check_switches import check_values, contrasts, invert
from transfer_model import reference


def files():
    cfg = json.loads((ROOT/"experiments/m48.json").read_bytes())
    report = json.loads((ROOT/"results/M48.json").read_bytes())
    name = "M48-transfer.json.gz"
    raw = load("results/"+name, report["raw_sha256"][name])
    sealed = load("experiments/m48_candidates.json.gz", report["result"]["frozen"])
    return cfg, report["result"], raw, sealed


def historical():
    out = defaultdict(set)
    for n, label, group in [(38, "active", "assignments"), (41, "dependency", "cases")]:
        name = f"M{n}-{label}.json.gz"
        prior = json.loads((ROOT/f"results/M{n}.json").read_bytes())
        for key, record in load("results/"+name, prior["raw_sha256"][name])[group].items():
            if record["behavior"]:
                out[record["behavior"]].add(key)
    return out


def replay_pair(cfg, case, table, active):
    name = "repair" if active else "plain"
    low, high = (case["learners"][name+"_"+v] for v in ("low", "high"))
    cap, on = cfg["learners"][name+"_low"]
    ceiling, on_high = cfg["learners"][name+"_high"]
    require(active == on == on_high, "policy labels")
    x, y = low["trial"], high["trial"]
    hit = []

    def checkpoint(calls, log, history, word):
        require(len(word) <= cfg["limits"]["length"], "length cap")
        if len(log) == cap:
            hit.append(calls)
            require(x.get("limit") == "queries" and x["queries"] == cap and calls == x["requests"]
                    and x["symbols"] == sum(map(len, log)) and x["longest"] == max(map(len, log))
                    and x["history"] == history and x["transcript"] == fingerprint(list(log.items())),
                    "interrupted acquisition")

    repairs = high["repairs"]
    require(y["queries"] <= ceiling and (active or not repairs), "high budget or control")
    replay(y, table, cfg["limits"], cfg["limits"]["depth"], repairs, relation, checkpoint=checkpoint)
    require(bool(hit) == (y["queries"] > cap), "budget crossing")
    if not hit:
        require(low == high, "noninterrupted policy")
    require(len(low["repairs"]) <= len(repairs), "extra repair")
    for record in (low, high):
        for k, fix in enumerate(record["repairs"]):
            progress = record["trial"]["history"]
            evolved = next((h["rank"] for h in progress if h["rank"] > fix["rank"]), None)
            require(fix == {**repairs[k], "next_rank": evolved}, "dependency probe")


def amplitude(word):
    # (3+4i)^m * i^k computed by integer repeated multiplication.
    a, b = 1, 0
    for _ in range(word.count("0")):
        a, b = 3*a-4*b, 4*a+3*b
    for _ in range(word.count("1") % 4):
        a, b = -b, a
    d = 5**word.count("0")
    require(a*a+b*b == d*d, "phase length")
    return a, b, d


def probability(w):
    a, _, d = amplitude(w)
    f = gcd(d+a, d-a)
    return ((d+a)//f, (d-a)//f)


def rotation_test(cfg, record, case):
    # A finite acquisition tree, used only to replay the bounded experiment.
    h = 2*cfg["limits"]["depth"]
    size = 2**(h+1)-1
    tree = [(probability(bin(i)[3:]), 2*i-1, 2*i) for i in range(1, size+1)]
    for active in (False, True):
        replay_pair(cfg, case, tree, active)
    for key, item in case["learners"].items():
        proof = record["grades"][key]
        trial = item["trial"]
        model = trial["model"]
        require(not item["repairs"] and not trial["training_errors"] and proof["result"] == "exact"
                and trial["longest"] == h and not record["hardware"], "phase fit")
        scale = model["scale"]

        def image(w):
            return [Fraction(p[j], sum(p))*scale for z, j in model["probes"] if (p := probability(w+z))]

        def apply(forms, vector):
            return [sum(Fraction(a, d)*x for a, x in zip(row, vector, strict=True)) for d, row in forms]

        require(image("") == model["initial"] and len(model["prefixes"]) == 3, "initial phase")
        # Both physical and learned images are linear in (1,Re,Im).
        # Three independent prefixes suffice to check the maps on the full space.
        rows = [image(w) for w in model["prefixes"]]
        phase_rows = [(d, a, b) for w in model["prefixes"] for a, b, d in [amplitude(w)]]
        require(det(phase_rows) and det(rows)/scale**3 == Fraction(*proof["minor"]) != 0
                and len(rows[0]) == proof["rank"] == 3, "phase basis")
        for w in model["prefixes"]:
            state = image(w)
            p = probability(w)
            require(apply(model["output"], state) == [Fraction(scale*v, sum(p)) for v in p], "output")
            for u in (0, 1):
                result = image(w+str(u))
                require(apply(model["moves"][u], state) == result
                        and apply(model["inverse"][u], result) == state, "phase intertwining")
    zeros = [list(probability("0"*n)) for n in range(13)]
    over = next(n for n, pair in enumerate(zeros) if sum(pair).bit_length() > cfg["limits"]["numerator_bits"])
    require(record["reference"] == {"zeros": zeros, "first_over": over}
            and all(sum(row) == 5**n for n, row in enumerate(zeros)), "growth")
    require(all(p == {"status": "precision", "scale": scale} for p in case["plans"].values()),
            "rational stop")


def hardware(cfg, raw, case, record, table, programs, bases):
    model = case["learners"][cfg["primary"]]["trial"]["model"]
    ready = record["hardware"]
    plans = case["plans"]
    require(set(plans) == {"unsplit", "split", "recoded"} and
            set(ready) == {k for k, v in plans.items() if v["status"] == "lowered"}, "coverage")
    columns = {}
    split = raw["bases"][plans["split"]["basis"]]
    contrasts(split, cfg["limits"])
    require((split["unsplit"] is None) == (plans["unsplit"]["status"] == "orbit"), "orbit stop")
    require((max(b["bits"] for b in split["blocks"]) > 1) ==
            (plans["recoded"]["status"] == "not ternary"), "multi-bit stop")
    for name, decision in plans.items():
        if decision["status"] == "budget":
            require(decision["wires"] > cfg["limits"]["wires"]
                    or decision["gates"] > cfg["limits"]["events"], "over budget")
        if name not in ready:
            continue
        price = ready[name]
        code = raw["programs"][price["graph"]]
        programs.add(price["graph"])
        identifier = decision["basis"]
        bases.add(identifier)
        basis = raw["bases"][identifier]
        require(fingerprint(basis) == identifier and all(price[k] == decision[k]
                for k in ("wires", "gates", "graph")), "pre-grade binding")
        require(price["wires"] <= cfg["limits"]["wires"] and price["gates"] <= cfg["limits"]["events"]
                and price["rows_per_order"] == 2*len(table), "deployment budget")
        if identifier not in columns:
            for action in basis["moves"]:
                invert(action)
            columns[identifier] = check_values(basis, table, model)
        circuit(model, price, columns[identifier], table, code, case["denominator"], bits=1)


def main():
    cfg, report, raw, sealed = files()
    old = historical()
    finite = {"/".join(t) for t in product(cfg["clocks"], cfg["phases"], cfg["markers"],
                                             cfg["denominators"])}
    require(finite | {"rational/p"} == set(raw["cases"]) == set(sealed["cases"]), "population")
    fresh, seen, programs, bases, answers = {}, set(), set(), set(), set()
    counts, totals = Counter(), Counter()
    for digest, entries in sealed["answers"].items():
        require(fingerprint(entries) == digest, "acquisition seal")
    for key, case in sealed["cases"].items():
        record = raw["cases"][key]
        for method, item in case["learners"].items():
            answers.add(item["trial"]["transcript"])
        if key not in finite:
            rotation_test(cfg, record, case)
            continue
        table, reference_meta = reference(key, cfg)
        require(fingerprint(["observed", table]) == record["behavior"]
                and reference_meta == record["reference"], "two-visit endpoint")
        seen.add(record["behavior"])
        ports = ("joint",) if key.endswith("/joint") else ("p", "g")
        before = sorted({k for view in ports for k in old[fingerprint([view, table])]})
        require(before == record["prior"], "old interfaces")
        if not before:
            fresh.setdefault(record["behavior"], key)
        for active in (False, True):
            replay_pair(cfg, case, table, active)
        checked = {}
        for method, item in case["learners"].items():
            trial, proof = item["trial"], record["grades"][method]
            if "limit" in trial:
                require(proof == {"result": "limit", "reason": trial["limit"]}, "learner stop")
                continue
            require(proof["result"] == "exact" and not trial["training_errors"], "provisional fit")
            digest = fingerprint(trial["model"])
            if digest not in checked:
                certify(trial["model"], proof, table)
                checked[digest] = proof
            require(checked[digest] == proof, "shared certificate")
            counts[method] += 1
        hardware(cfg, raw, case, record, table, programs, bases)
        for method, price in record["hardware"].items():
            for k in ("gates", "wires", "rows_per_order", "contacts", "cursor_bits"):
                totals[method, k] += price[k]
        print("verified", key, len(table), flush=True)
    group = report["groups"]["finite"]
    require(group["distinct"] == len(seen) and sorted(fresh.values()) == report["novel"], "overlap")
    require(answers == set(sealed["answers"]) and len(answers) == report["distinct_transcripts"]
            and programs == set(raw["programs"]) and bases == set(raw["bases"]), "artifact coverage")
    for name, values in group["learners"].items():
        require(values["exact_reversible"] == counts[name], "exact count")
    for name, values in group["hardware"].items():
        for k, v in values["totals"].items():
            require(totals[name, k] == v, "price sum")
    print("M48 OK", len(finite), len(fresh), len(programs), dict(counts))


if __name__ == "__main__":
    main()

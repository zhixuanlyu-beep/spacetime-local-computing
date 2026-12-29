"""M58. Reconstruct finite question, continuation and pricing panels from the released records."""
from collections import Counter
from fractions import Fraction as F
import gzip
from itertools import combinations

from .edition import spec
from .evidence import check, parse
from .finite_trial import compare
from .protocol import ROOT
from .scope_boundary import RAW
from .scope_grammar import ordered, lower
from .scope_policy import coverage
from .scope_service import service


def identify(record):
    book = parse(gzip.decompress((ROOT/"experiments/m55_questions.json.gz").read_bytes()))
    labels, questions = book["targets"], book["questions"]
    values = book["predictions"]
    scale, table = 1 << 15, {}
    for key in questions:
        col = [F(x)*scale for x in values[key]]
        if any(x.denominator != 1 or x < 0 or x > scale for x in col):
            raise ArithmeticError("non-dyadic response")
        table[key] = list(map(int, col))
    by_label = list(zip(*(table[k] for k in questions), strict=True))
    check([len(questions), len(labels), len(set(by_label))], [405, 120, 96])
    traces, distances, pairs = [], Counter(), {}
    for i, actual in enumerate(record["runs"]):
        for key, outcome in actual["raw"].items():
            check(F(outcome)*scale == table[key][i], True)
        path = actual["traces"]["exact"]
        remaining, cost = set(range(120)), 0
        steps = []
        for key, outcome in path["log"]:
            check(F(outcome)*scale == table[key][i], True)
            remaining = {j for j in remaining if table[key][i] == table[key][j]}
            cost += len(key.split(":")[1])
            steps.append([key, len(remaining), cost])
        check(sorted(remaining), path["leaf"])
        traces.append([steps, sorted(remaining)])
    for i, j in combinations(range(120), 2):
        witness = next((k for k in questions if table[k][i] != table[k][j]), "commutes")
        check(record["pair_certificate"][f"{i}/{j}"], witness)
        gap = max(abs(x-y) for x, y in zip(by_label[i], by_label[j], strict=True))
        distances[gap] += 1
        if gap:
            pairs[f"{i}/{j}"] = gap
    closest = min(pairs.values())
    radius = F(closest, 2*scale)
    check([distances[0], str(radius)], [36, "27/512"])
    panel = dict(labels=labels, keys=questions, table=table, scale=scale, traces=traces)
    return panel, {"distances": distances, "closest": [k for k, v in pairs.items() if v == closest],
                   "threshold": str(radius), "equivalent": distances[0], "distinct": len(pairs)}


def wiring(data, summary, cfg):
    probes = parse(gzip.decompress(RAW.read_bytes()))
    setup = spec("M56")
    candidates = ordered(setup)
    examples, budgets, audit = {}, {}, {}
    calls = flipped = 0
    for i in cfg["wired_examples"]:
        source = candidates[i-1]
        views = {}
        for engine in setup["engines"]:
            core = probes[engine][i-1]
            truth = core["truth"]
            physical = data[engine]["services"][str(i)]
            engine_view = {"truth": truth, "open": core["open"]["bad"]}
            for name in ("left", "right"):
                primary = physical[name]
                dual = service(engine, lower(source, engine), truth, name, setup["limits"], dual=True)
                check(dual["bad"], core["open"]["bad"])
                calls += sum(map(len, dual["trials"]))
                flipped += int(not primary["bad"] and bool(dual["bad"]))
                engine_view[name] = [[r["bad"], r["trials"]] for r in (primary, dual)]
            views[engine] = engine_view
        examples[str(i)] = {"source": source.key, "cases": views}
    for engine, blob in data.items():
        goals = sorted(set(x["truth"] for x in probes[engine] if x["truth"] is not None))
        check(len(goals), 64)
        budgets[engine] = {}
        for demand, tests in blob["logs"].items():
            rates = {}
            for method, book in tests.items():
                measured = summary["engines"][engine]["requests"][demand]["policies"][method]
                outcomes = Counter()
                for row in book["rows"]:
                    outcomes[row["result"]] += 1
                    if row["result"] == "deliver":
                        item = book["manifest"][str(row["truth"])]
                        check(item["id"], row["id"])
                        check(item["allowed"], setup["requests"][demand])
                        check(sorted(item["excluded"]), sorted(set(setup["contexts"])-set(item["allowed"])))
                        check([blob["services"][str(item["id"])][n]["bad"]
                               for n in item["allowed"]], [0]*len(item["allowed"]))
                check(outcomes, measured["decisions"])
                base = tests["full"]["work"]
                points = [coverage(book["rows"], goals, base*j//4) for j in range(1, 5)]
                check(points, book["prefixes"])
                check([len(q["delivered"]) for q in points], measured["prefixes"])
                rates[method] = [book["work"], measured["available"], measured["prefixes"],
                                 outcomes["failed"], outcomes["reject"]]
                audit[f"{engine}/{demand}/{method}"] = [r["halt"] for r in points]
            budgets[engine][demand] = rates
    check([len(audit), calls], [126, 3840])
    return {"samples": examples, "budgets": budgets}, {
        "prefixes": audit, "dual_calls": calls, "additional_failures": flipped}


def pricing(receipts, summary):
    grid, losses = {}, {}
    cfg = spec("M57")
    keys = sorted(next(iter(receipts.values()))["front"])
    check(len(keys), 29)
    whole = ["shortest:"+k for k in ("cold", "gap", "lru", "one")]
    stable = visits = 0
    for block, fees in receipts.items():
        for k, v in fees["front"].items():
            check(len(v["state"]), v["words"])
        table = {}
        regrets = {k: [] for k in whole}
        for end in cfg["orders"]:
            offers = fees["orders"][end]
            check(sorted(offers), keys)
            result = compare(offers)
            check(result, summary["conditions"][block+"/"+end])
            lowest = result["best"][0]
            entries = []
            for k in keys:
                row = offers[k]
                visits += row["calls"]
                fixed = sum(row["cost"].values())+sum(row["fees"].values())
                accesses = sum(row["traffic"].values())
                check(fixed+accesses, row["charge"])
                check(row["words"], fees["front"][k]["words"])
                if k in whole:
                    regrets[k].append(row["charge"]-lowest)
                entries.append([fixed, accesses, row["cost"]["training"], row["hits"], row["calls"],
                                row["words"], row["admissions"]])
            table[end] = entries
        score = min(max(cost) for cost in regrets.values())
        stable += int(score == 0)
        losses[block] = {**regrets, "minimum": score}
        grid[block] = table
    check([len(grid), stable, visits], [54, 9, summary["counts"]["visits"]])
    return {"labels": keys, "grid": grid, "orders": cfg["orders"]}, {
        "guarantees": losses, "fixed_without_loss": stable, "visits": visits}

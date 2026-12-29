"""M63. Evaluate one-bank online selection, hindsight and prefix constraints."""
from collections import Counter
import gzip
from hashlib import sha256
import sys

from .edition import spec
from .evidence import canonical, check, parse
from .finite_trial import request, service
from .protocol import ROOT
from .switch_inputs import LOCK, generate
from .switch_oracle import intervals, minimax, optimum, validate
from .switch_store import POLICIES, TRAFFIC, WINDOW, available, cost, execute

PROGRAMS = "3cd2193fee94d9dbeb69d686daa0c21a5c3399cf4d230c30a12064d38a6a68ea"
SEAL = "9ea1fcbcdfa64ae4966a4d270f63fb9449e1818b50f55f138cccb3ba7348ac98"


def material(rebuild=False):
    check(sha256(LOCK.read_bytes()).hexdigest(), SEAL)
    data = gzip.decompress((ROOT/"experiments/m63_programs.json.gz").read_bytes())
    check(sha256(data).hexdigest(), PROGRAMS)
    if rebuild and canonical(generate()) != data:
        raise ArithmeticError("changed tasks or orders")
    return parse(data)


def jobs(corpus, programs):
    out = [request(t, "shortest", programs) for t in corpus["tables"]]
    for item in out:
        call, = item.calls
        if item.parent or call.reverse or call.role != "whole" or call.size > 512:
            raise ValueError("not a single clean call")
    return out


def measure(stream, cap, bank, prefix):
    rules = available(bank)
    actions = [item.calls[0] for item in stream]
    runs = {}
    for rule in (*rules, *POLICIES):
        run = execute(iter(actions), cap, bank, rule)
        if rule in rules:
            _, old = service(iter(stream), ("shortest", rule, ""), cap, (bank[0], max(1, bank[1]), 0))
            check([old["charge"], old["hits"], old["admissions"], old["words"]],
                  [run["charge"], run["counts"]["hits"], run["counts"]["admissions"], run["peak"]["words"]])
        if run["windows"][:4] != prefix[rule]:
            raise ArithmeticError("future information in prefix")
        runs[rule] = run
    matrix = intervals(actions, cap, bank)
    oracle = optimum(matrix, 4)
    for run in runs.values():
        validate(matrix, run)
        if oracle["best"] > run["charge"]:
            raise ArithmeticError("invalid hindsight bound")
    return {"runs": runs, "matrix": matrix, "oracle": oracle,
            "fits": sum(call.size <= cap for call in actions)}


def compare(data, rate):
    prices = {k: cost(v["bill"], rate) for k, v in data["runs"].items()}
    low, best = min((v, k) for k, v in prices.items() if k not in POLICIES)
    return {"prices": prices, "fixed": [low, best], "gap": {p: prices[p]-low for p in POLICIES}}


def summarize(data):
    primary = compare(data, 1)
    runs = data["runs"]
    return {**primary, "oracle": data["oracle"]["best"], "fits": data["fits"],
            "switches": {k: runs[k]["counts"]["switches"] for k in POLICIES},
            "repriced": {str(q): compare(data, q)["gap"] for q in (0, 4)}}


def statistics(conditions):
    stats = {}
    for p in POLICIES:
        count = Counter()
        for item in conditions:
            count["cases"] += 1
            for key, bucket in (("1", item["gap"]), *item["repriced"].items()):
                gap = bucket[p]
                count.update({key+"_wins": int(gap < 0), key+"_losses": int(gap > 0),
                              key+"_ties": int(gap == 0), key+"_net": gap,
                              key+"_saved": max(0, -gap), key+"_excess": max(0, gap)})
            count.update(changes=item["switches"][p], over_oracle=item["prices"][p]-item["oracle"],
                         no_fit=int(item["fits"] == 0))
        stats[p] = dict(count)
    return stats


def score(summaries, groups):
    keys = sorted(summaries)
    extremes = {}
    for p in POLICIES:
        cases = [(summaries[k]["gap"][p], k) for k in keys]
        extremes[p] = {"best": min(cases), "worst": max(cases)}
    groups_seen = {}
    for domain in ("original", "all"):
        counters = Counter()
        for pair in groups.values():
            g = pair[domain]
            counters.update(groups=1, inevitable_static=int(g["static"]["loss"] > 0),
                            inevitable_reveal=int(g["reveal"]["loss"] > 0))
            for policy, charge in g["online_static"].items():
                d = charge-g["static"]["loss"]
                counters.update({policy+"_improved": int(d < 0), policy+"_same": int(d == 0),
                                 policy+"_worse": int(d > 0)})
        groups_seen[domain] = dict(counters)
    return {"totals": statistics(list(summaries.values())), "extremes": extremes, "groups": groups_seen}


def run(cfg, source):
    archive, cases, groups = {}, {}, {}
    totals = Counter()
    for case, corpus in source["cases"].items():
        tasks = jobs(corpus, source["programs"])
        for cap in cfg["gates"]:
            for size, bank in cfg["banks"].items():
                key = f"{case}/{cap}/{size}"
                fixed = available(bank)
                if fixed != available(bank, True):
                    raise ArithmeticError("registered bank changed controller set")
                first = corpus["orders"]["pairs"][:64]
                calls = [tasks[i].calls[0] for i in first]
                prefix = {rule: execute(iter(calls), cap, bank, rule)["windows"]
                          for rule in (*fixed, *POLICIES)}
                columns = {}
                for name in cfg["orders"]:
                    order = corpus["orders"][name]
                    check(order[:64], first)
                    item = measure([tasks[i] for i in order], cap, bank, prefix)
                    cases[key+"/"+name] = summarize(item)
                    columns[name] = item
                    for record in item["runs"].values():
                        totals.update(runs=1, jobs=record["counts"]["calls"],
                                      hits=record["counts"]["hits"], switches=record["counts"]["switches"],
                                      flushed=record["counts"]["flushed"],
                                      traffic=sum(record["bill"].get(k, 0) for k in TRAFFIC))
                groups[key] = {"original": minimax({k: columns[k] for k in ("pairs", "runs", "return")},
                                                    fixed, POLICIES),
                               "all": minimax(columns, fixed, POLICIES)}
                archive[key] = columns
                totals.update(prefixes=len(prefix), conditions=len(columns))
        print("M63", case, len(cases), file=sys.stderr, flush=True)
    folds = {}
    for fold in cfg["folds"]:
        folds[fold] = score({k: v for k, v in cases.items() if k.startswith(fold+"/")},
                            {k: v for k, v in groups.items() if k.startswith(fold+"/")})
    return ({"programs": PROGRAMS, "seal": SEAL, "counts": dict(totals), "folds": folds,
             "overall": score(cases, groups), "conditions": cases, "groups": groups}, archive)


def artifacts():
    result, archive = run(spec("M63"), material(True))
    return result, {"M63-switching.json.gz": canonical(archive)}

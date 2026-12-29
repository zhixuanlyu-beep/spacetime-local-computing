"""M57. Two fresh finite panels, bounded online state, and complete failed comparisons."""
from collections import Counter
import gzip
from hashlib import sha256
import sys

from .edition import spec
from .evidence import canonical, check, parse
from .finite_inputs import LOCK, generate
from .finite_trial import compare, policies, request, service
from .protocol import ROOT

PROGRAMS = "db7e33f93c7404d8217f3e573e2f111741a9aa90c826e568663bbda0ba1355c9"
SEAL = "7cac0369bc63834602c52871a15fd542f39fea78eca1ec121a7064169b671002"


def material(rebuild=False):
    check(sha256(LOCK.read_bytes()).hexdigest(), SEAL)
    raw = gzip.decompress((ROOT/"experiments/m57_programs.json.gz").read_bytes())
    check(sha256(raw).hexdigest(), PROGRAMS)
    if rebuild:
        check(canonical(generate()) == raw, True)
    return parse(raw)


def panel(cfg, source):
    invoices = {}
    jobs = {}
    for case, corpus in source["cases"].items():
        compiled = {name: [request(t, name, source["programs"]) for t in corpus["tables"]]
                    for name in cfg["methods"]}
        for cap in cfg["gates"]:
            for scale, banks in cfg["banks"].items():
                block = f"{case}/{cap}/{scale}"
                before, after = {}, {order: {} for order in cfg["orders"]}
                for policy in policies(cfg):
                    key = ":".join(filter(None, policy))
                    tasks = compiled[policy[0]]
                    for order in cfg["orders"]:
                        inputs = (tasks[k] for k in corpus["orders"][order])
                        prefix, row = service(inputs, policy, cap, banks)
                        if before.setdefault(key, prefix) != prefix:
                            raise ValueError("information from future entered the prefix")
                        after[order][key] = row
                invoices[block] = {"front": before, "orders": after}
        jobs[case] = dict(draws=corpus["draws"], tables=len(corpus["tables"]),
                          substitutions=sum(len(t["macros"]) for t in corpus["tables"]),
                          covered=sum(bool(t["macros"]) for t in corpus["tables"]))
        print("M57 served", case, len(invoices), file=sys.stderr, flush=True)
    return invoices, jobs


def tally(cases):
    out = Counter()
    for r in cases.values():
        out["conditions"] += 1
        out["any_eligible"] += bool(r["eligible"])
        out["any_learned"] += bool(r["passes"])
        out["any_no_book"] += bool(r["no_book"])
        out["whole_best"] += min(r["whole"].values()) == r["best"][0]
        out["cold_best"] += r["whole"]["cold"] == r["best"][0]
        out["gap_best"] += r["whole"]["gap"] == r["best"][0]
        for method in ("gap", "one", "lru"):
            out["eligible_"+method] += method in r["eligible"]
            out["learned_"+method] += method in r["passes"]
            out["no_book_"+method] += method in r["no_book"]
            out[method+"_beats_group"] += r["whole"][method] < r["group"][0]
        for k, diff in r["gap_delta"].items():
            out["gap_less_"+k] += diff < 0
            out["gap_equal_"+k] += diff == 0
            out["gap_more_"+k] += diff > 0
    return dict(out)


def report(cfg, receipts, jobs):
    conditions, sensitivity, stats = {}, {}, Counter()
    for fold in cfg["folds"]:
        for rate in (0, 1, 4):
            for paid in (False, True):
                cases = {}
                for block, invoices in receipts.items():
                    if block.split("/")[0] != fold:
                        continue
                    for order, runs in invoices["orders"].items():
                        cases[block+"/"+order] = compare(runs, rate, paid)
                check(len(cases), 81)
                sensitivity[f"{fold}/{rate}/"+("trained" if paid else "ready")] = tally(cases)
                if rate == 1 and paid:
                    conditions.update(cases)
    for data in receipts.values():
        stats["common_prefixes"] += len(data["front"])
        for batch in data["orders"].values():
            for row in batch.values():
                stats.update(runs=1, jobs=320, visits=row["calls"], hits=row["hits"],
                             gate_work=row["gate_work"], access=sum(row["traffic"].values()),
                             overflow=row["layout_overflow"])
    check(stats["runs"], 4698)
    examples = {}
    for family in cfg["families"]:
        group = {k: v for k, v in conditions.items() if k.split("/")[1] == family}
        examples[family] = {"counts": tally(group),
                            "largest_gap_loss": max((v["whole"]["gap"]-v["best"][0], k)
                                                    for k, v in group.items()),
                            "gap_exceptions": sorted(k for k, v in group.items()
                                                     if v["gap_delta"]["group"] >= 0)}
    return {"programs": PROGRAMS, "seal": SEAL, "corpora": jobs, "counts": stats,
            "conditions": conditions, "sensitivity": sensitivity, "families": examples}


def artifacts():
    cfg = spec("M57")
    invoices, jobs = panel(cfg, material(True))
    return report(cfg, invoices, jobs), {"M57-invoices.json.gz": canonical(invoices)}

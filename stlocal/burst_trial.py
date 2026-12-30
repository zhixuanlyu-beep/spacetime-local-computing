"""Independent post hoc M63 sample. Keep every failure, schedule and price component."""
from argparse import ArgumentParser
from collections import Counter
import gzip
from hashlib import sha256
import json
import sys

from .burst_inputs import LOCK, draw, seal
from .burst_store import VARIANTS, serve
from .edition import spec
from .evidence import canonical, check, parse
from .m63 import jobs
from .promise_bound import bound
from .protocol import ROOT
from .switch_store import available, execute

SEAL = "9c3ba04d966204885ed9c507af6ba063d68659c3c71199b439ca9c43e0da2b4f"
PROGRAMS = "0ee384a7b205297454d3d7b8a8a693ed3d6b18233699f2e5cebb4eacfec802fa"
REPORT = ROOT/"benchmarks/M63-burst.json"
ARCHIVE = ROOT/"benchmarks/M63-burst.json.gz"


def material(rebuild=False):
    check(sha256(LOCK.read_bytes()).hexdigest(), SEAL)
    check(parse(LOCK.read_bytes()), seal())
    data = gzip.decompress((ROOT/"experiments/m63_burst_programs.json.gz").read_bytes())
    check(sha256(data).hexdigest(), PROGRAMS)
    if rebuild and data != canonical(draw()):
        raise ArithmeticError("different follow-up programs")
    return parse(data)


def evaluate(tasks, order, cap, bank, prefix):
    controls = available(bank)
    stream = [tasks[i] for i in order]
    runs = {}
    for policy in (*controls, "switch", *VARIANTS):
        if policy in VARIANTS:
            doc = serve(iter(stream), cap, bank, policy)
            front = [doc["events"][:64], doc["cuts"][:4]]
        else:
            doc = execute(iter(stream), cap, bank, policy)
            front = doc["windows"][:4]
        check(prefix.setdefault(policy, front), front)
        runs[policy] = doc
    reference = bound(tasks, order, cap, bank[0])
    prices = {k: v["charge"] for k, v in runs.items()}
    if min(prices.values()) < reference["best"]:
        raise ArithmeticError("unsafe capacity bound")
    best = min(prices[r] for r in controls)
    data = {"prices": prices, "lower": reference["best"], "fixed": best,
            "counts": runs["burst"]["counts"], "feasible": reference["states"]}
    return data, {"runs": runs, "bound": reference}


def differences(gaps):
    return {"win": sum(x < 0 for x in gaps), "tie": gaps.count(0), "loss": sum(x > 0 for x in gaps),
            "saved": sum(max(0, -x) for x in gaps), "extra": sum(max(x, 0) for x in gaps),
            "net": sum(gaps), "best": min(gaps), "worst": max(gaps)}


def summarize(cases):
    totals = Counter()
    for v in cases:
        c = v["counts"]
        totals.update(jobs=c["calls"], hits=c["hits"], admissions=c["admissions"],
                      blocked=c["blocked"], victims=c["victims"], no_fit=int(c["fits"] == 0))
    versus = {}
    for opponent in ("cold", "one", "lru", "gap", "switch", "protect", "replace", "fixed", "lower"):
        gaps = [v["prices"]["burst"]-(v[opponent] if opponent in v else v["prices"][opponent])
                for v in cases if opponent in v or opponent in v["prices"]]
        if gaps:
            versus[opponent] = differences(gaps)
    return {"sampling": dict(totals), "versus": versus}


def group(rows, modes):
    gaps = {r: [s["prices"][r]-s["fixed"] for s in rows] for r in (*modes, "switch", *VARIANTS)}
    return {"static": min((max(gaps[r]), r) for r in modes),
            "online": {p: max(gaps[p]) for p in ("switch", *VARIANTS)}}


def tally(groups):
    return {p: differences([v["online"][p]-v["static"][0] for v in groups])
            for p in ("switch", *VARIANTS)}


def report():
    cfg = spec("M63")
    corpus = material(True)
    cases, groups, archive = {}, {}, {}
    for case, section in corpus["cases"].items():
        tasks = [job.calls[0] for job in jobs(section, corpus["programs"])]
        for cap in cfg["gates"]:
            for scale, bank in cfg["banks"].items():
                key = f"{case}/{cap}/{scale}"
                prefix = {}
                sample = []
                for kind, order in section["orders"].items():
                    name = key+"/"+kind
                    data, physical = evaluate(tasks, order, cap, bank, prefix)
                    archive[name] = physical
                    cases[name] = data
                    sample.append(data)
                groups[key] = group(sample, available(bank))
        print("M63 burst", case, len(cases), file=sys.stderr, flush=True)
    result = {"programs": PROGRAMS, "seal": SEAL, "conditions": cases, "groups": groups,
              "overall": summarize(list(cases.values())), "regret": tally(list(groups.values()))}
    result["folds"] = {}
    for fold in cfg["folds"]:
        summary = summarize([v for k, v in cases.items() if k.startswith(fold+"/")])
        summary["regret"] = tally([v for k, v in groups.items() if k.startswith(fold+"/")])
        result["folds"][fold] = summary
    result["orders"] = {label: summarize([v for k, v in cases.items() if k.endswith("/"+label)])
                        for label in (*cfg["orders"], "jitter")}
    raw = canonical(archive)
    result["raw_sha256"] = sha256(raw).hexdigest()
    return result, raw


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    result, raw = report()
    if args.write:
        ARCHIVE.write_bytes(gzip.compress(raw, mtime=0, compresslevel=6))
        REPORT.write_text(json.dumps(result, indent=2, sort_keys=True)+"\n", encoding="utf-8")
    else:
        check(result, parse(REPORT.read_bytes()))
        if gzip.decompress(ARCHIVE.read_bytes()) != raw:
            raise ArithmeticError("altered records")
    print("burst", result["overall"]["versus"]["fixed"], result["regret"]["burst"])


if __name__ == "__main__":
    main()

"""M49 post-test. Try the exact continuation on every isolated raw IC success."""
from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import gzip
from hashlib import sha256
import json
from multiprocessing import get_context
import sys

from .delivery_domain import generate
from .delivery_trials import evaluate_batch, successor
from .edition import spec
from .evidence import canonical, check, parse
from .logic import bit_rows
from .m40 import exported
from .native_search import probe
from .protocol import ROOT
from .selectors import gate

PROTOCOL = "f0f1f04a84e405be900c6a3c6003f814318f3f75f07953e8147247568559d7ab"
REPORT = ROOT/"benchmarks/M49-tails.json"
RAW = ROOT/"benchmarks/M49-tails.json.gz"


def binding():
    data = (ROOT/"experiments/m49_tails.json").read_bytes()
    check(sha256(data).hexdigest(), PROTOCOL)
    plan = parse(data)
    for n, name in [(35, "orders"), (49, "delivery")]:
        raw = gzip.decompress((ROOT/f"results/M{n}-{name}.json.gz").read_bytes())
        check(sha256(raw).hexdigest(), plan[f"M{n}_archive"])


def run(group, tree, truth, cfg, ctx):
    single = evaluate_batch(group, tree, truth, [[i] for i in range(16)], cfg["limits"])
    stream = evaluate_batch(group, tree, truth, ctx["streams"], cfg["limits"])
    return {"truth": truth, "validation": single, "service": stream}


def success(row):
    return row["validation"]["passed"] and row["service"]["passed"]


def chunk(args):
    group, fragment = args
    cfg = spec("M49")
    ctx = successor(cfg)
    limits = spec("M27")["limits"]
    samples = tuple(bit_rows(5))
    _, mode, engine = group.split("/")
    zero = 4+int(mode == "direct")
    data = {}
    for ident, tree, expected, old in fragment:
        truth = expected[0]
        check(probe(4, tree, engine, mode, samples, limits), expected)
        record = run(group, tree, truth, cfg, ctx)
        info = data[ident] = {"original": record, "old": old, "probe": expected}
        if not success(record):
            modified = gate(tree, zero+1, zero, engine)
            observed = probe(4, modified, engine, mode, samples, limits)
            updated = run(group, modified, truth, cfg, ctx)
            info["adapter"] = {"tree": modified, "probe": observed, "result": updated,
                               "fixed": observed[0] == truth and success(updated)}
    return group, data


def requests(prior, size=32):
    for name, old in sorted(prior.items()):
        if not name.startswith("4/") or "IC-" not in name:
            continue
        group = name.replace("4/", "raw/")
        catalog = generate(4, group)
        check(len(catalog), len(old["rows"]))
        active = []
        for n, (tree, observed) in enumerate(zip(catalog, old["rows"], strict=True), 1):
            if observed[0] is None:
                continue
            legacy = old["services"].get(str(n))
            active.append((str(n), tree, observed, None if legacy is None else legacy["failed"]))
        for start in range(0, len(active), size):
            yield group, active[start:start+size]


def account(summary, row, tag):
    work = summary[tag]
    work.update(candidates=1, material=row["probe"][2],
                probe=row["probe"][5][0]+row["probe"][6][0])
    record = row["original" if tag != "adapter" else "result"]
    for label in ("validation", "service"):
        batch = record[label]
        work[label+"_passed"] += int(batch["passed"])
        for key, val in batch["installed"].items():
            work[label+"_"+key] += val
        for trip in batch["orders"].values():
            for key, val in trip["charges"].items():
                if key.endswith("_peak"):
                    work[label+"_"+key] = max(work[label+"_"+key], val)
                else:
                    work[label+"_"+key] += val
            for field in ("wrong", "missing", "bad_return"):
                work[label+"_"+field] += len(trip[field])


def summary(rows):
    output = {k: Counter() for k in ("original", "failures", "adapter")}
    coverage, cases = Counter(), {}
    groups = {"all": set(), "pass": set(), "after": set()}
    for key in sorted(rows, key=int):
        row = rows[key]
        source = row["original"]
        account(output, row, "original")
        v, c = (source[k]["passed"] for k in ("validation", "service"))
        condition = ("single" if v else "no_single")+("_stream" if c else "_no_stream")
        groups["all"].add(source["truth"])
        coverage[condition] += 1
        if row["old"] is not None:
            coverage[("old_failed_" if row["old"] else "old_passed_")+condition] += 1
        if success(source):
            groups["pass"].add(source["truth"])
            groups["after"].add(source["truth"])
            continue
        cases.setdefault(condition, key)
        account(output, row, "failures")
        normalized = row["adapter"]
        account(output, normalized, "adapter")
        coverage["normalized_isolated"] += int(normalized["probe"][0] == source["truth"])
        coverage["repaired"] += int(normalized["fixed"])
        if normalized["fixed"]:
            groups["after"].add(source["truth"])
        else:
            cases.setdefault("unrepaired", key)
    return {"counts": dict(coverage), "examples": cases,
            "tables": {k: sorted(values) for k, values in groups.items()},
            "work": {k: dict(bill) for k, bill in output.items()}}


def analyze(workers):
    binding()
    old = exported("M35", "M35-orders.json.gz")
    prefix = exported("M49", "M49-delivery.json.gz")["groups"]
    jobs, data = list(requests(old)), {}

    def merge(iterator):
        for j, (key, records) in enumerate(iterator, 1):
            table = data.setdefault(key, {})
            if set(table) & set(records):
                raise ArithmeticError("duplicate ID")
            table.update(records)
            if not j % 5 or j == len(jobs):
                print("M49 tails", j, "of", len(jobs), key, flush=True, file=sys.stderr)

    if workers == 1:
        merge(map(chunk, jobs))
    else:
        with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn")) as pool:
            merge(pool.map(chunk, jobs))
    panels = {}
    for name, rows in data.items():
        for key, older in prefix[name]["tested"].items():
            check(older, rows[key]["original"])
        panels[name] = summary(rows)
    raw = canonical(data)
    return {"protocol": PROTOCOL, "raw_sha256": sha256(raw).hexdigest(), "groups": panels}, raw


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--write", action="store_true")
    args = p.parse_args()
    if args.workers < 1:
        p.error("positive workers required")
    report, raw = analyze(args.workers)
    if args.write:
        REPORT.write_text(json.dumps(report, indent=2, sort_keys=True)+"\n", encoding="utf-8")
        RAW.write_bytes(gzip.compress(raw, mtime=0))
    else:
        check(report, parse(REPORT.read_bytes()))
        if gzip.decompress(RAW.read_bytes()) != raw:
            raise ValueError("different tail receipts")
    for name, p in report["groups"].items():
        print(name, p["counts"], p["examples"])


if __name__ == "__main__":
    main()

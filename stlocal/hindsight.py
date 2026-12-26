"""Post-primary hindsight benchmark for M36. It can see the whole test stream."""
from argparse import ArgumentParser
import gzip
from hashlib import sha256
import json

from .bundles import choose, installation, intervals, per_call
from .edition import spec
from .evidence import canonical, check, parse, path_for
from .group_probe import recover
from .group_service import bind, execute
from .m36 import bill, SEALED
from .protocol import ROOT
from .segmentation import Block
from .store_search import optimum, problem

REGISTERED = "bd09cfc002e0f0b5e711d936893fb0b078d984d619606e0a0578ded2ec0e452d"
PATH = ROOT/"benchmarks/M36-hindsight.json"
CERTIFICATE = ROOT/"benchmarks/M36-bounds.json.gz"


def unpack(saved, entry):
    programs, plans = recover(saved, entry)
    if any(c.size != 1 for job in plans for _, c in job.forward):
        raise ValueError("single-node tape required")
    return [(job.truth, tuple(Block(c.program, c.sources, c.macro) for _, c in job.forward))
            for job in plans]


def situation(head, data, label, limits):
    name, parts = "groups/"+label, "parts/"+label
    near = data["prefix"][parts]["programs"]
    tasks = unpack(near, data["sets"]["unseen"][parts]["runs"][0])
    prefix = unpack([], {"programs": near, "tape": head[parts]["tape"]})
    saved, _ = recover([], {"programs": data["prefix"][name]["programs"], "tape": []})
    all_keys = {c.program for _, units in prefix for _, c in intervals(limits["width"], units, limits)}
    if not set(saved) <= all_keys:
        raise ValueError("prefix discrepancy")
    pools = {"all": all_keys, "sealed": set(saved),
             "single": {p for p in all_keys if p.output_count == 1}}
    return tasks, pools


def describe(tasks, potential, limits):
    rows, selected = [], {}
    mult, rest = divmod(limits["test"], len(tasks))
    check(rest, 0)
    parent = 0
    for _, blocks in tasks:
        first, count = len(rows), len(blocks)
        parent += 2*(count-1)*mult
        rows.extend([] for _ in blocks)
        for i, c in intervals(limits["width"], blocks, limits):
            p = c.program
            k = selected.setdefault(p, len(selected)) if p in potential else -1
            load = installation(p)
            cost = per_call(p, frozenset())-load
            times = mult if i+c.size == count else 2*mult
            rows[first+i].append((first+i+c.size, k, times, cost, load))
    return tuple(selected), problem(rows, [len(p.gates) for p in selected], parent)


def trial(tasks, pool, method, limits, cap, memo):
    keys, domain = describe(tasks, pool, limits)
    if (domain, cap) not in memo:
        memo[domain, cap] = optimum(domain, cap)
    value, keep, certificate = memo[domain, cap]
    active = frozenset(keys[k] for k in keep)
    layouts = [choose(limits["width"], b, limits, active) for _, b in tasks]
    catalog, tape = bind(limits["width"], tasks, layouts, keys)
    service = execute(method, catalog, tape, limits, keep, cap)
    check(value, service["base"])
    check(value, sum(installation(p) for p in active)+domain.parent+
          sum(choice.work for choice in layouts)*(limits["test"]//len(tasks)))
    data = {"optimum": value, "available": len(pool), "relevant": len(keys),
            "sizes": domain.sizes, "keep": keep, "nodes": len(certificate),
            "lengths": [layout.stats()["lengths"] for layout in layouts], "physical": service}
    return data, certificate


def run():
    reg = (ROOT/"experiments/m36_hindsight.json").read_bytes()
    check(sha256(reg).hexdigest(), REGISTERED)
    source = (ROOT/"experiments/m36_prefix.json").read_bytes()
    check(sha256(source).hexdigest(), SEALED)
    heads = parse(source)["prefix"]
    raw = gzip.decompress((path_for("M36").parent/"M36-groups.json.gz").read_bytes())
    digest = sha256(raw).hexdigest()
    check(digest, parse(path_for("M36").read_bytes())["raw_sha256"]["M36-groups.json.gz"])
    limits = spec("M36")["limits"]
    report, proofs, memo = {}, {}, {}
    for family, data in parse(raw).items():
        costs = bill(data["prefix"], data["sets"]["unseen"], "31", 0, 0)
        # All whole keys in this suffix are fresh. Check capacity invariance.
        whole = min((cost, n, k) for (n, k), cost in costs.items()
                    if not n.startswith(("groups/", "parts/")))
        for cap in limits["capacity"]:
            prices = bill(data["prefix"], data["sets"]["unseen"], str(cap), 0, 0)
            check(whole, min((cost, n, k) for (n, k), cost in prices.items()
                             if not n.startswith(("groups/", "parts/"))))
        for book in ("learned", "no_book"):
            method = "groups/"+book
            tasks, pools = situation(heads[family]["decisions"], data, book, limits)
            prefix = data["prefix"][method]["service"]["base"]
            floor = data["sets"]["unseen"][method]["relaxed"]["suffix"]
            panel = {}
            for kind in parse(reg)["experiments"]:
                cases = {}
                for cap in limits["capacity"]:
                    tag = f"{family}/{book}/{kind}/{cap}"
                    info, proofs[tag] = trial(tasks, pools[kind], method, limits, cap, memo)
                    if floor > info["optimum"]:
                        raise ArithmeticError("optimistic bound exceeded")
                    cases[str(cap)] = {**info, "total": prefix+info["optimum"],
                                       "gap": prefix+info["optimum"]-whole[0]}
                    print(tag, cases[str(cap)]["gap"], info["nodes"], flush=True)
                panel[kind] = cases
            for cap in panel["all"]:
                for cut in ("sealed", "single"):
                    if panel["all"][cap]["optimum"] > panel[cut][cap]["optimum"]:
                        raise ValueError("larger domain increased cost")
            report[family+"/"+book] = {"prefix": prefix, "whole": whole,
                                       "free_suffix": floor, "scenarios": panel}
    evidence = canonical(proofs)
    result = {"protocol": REGISTERED, "main_raw": digest, "panels": report,
              "proofs": sha256(evidence).hexdigest()}
    return result, evidence


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    report, evidence = run()
    if args.write:
        PATH.write_text(json.dumps(report, sort_keys=True, indent=2)+"\n", encoding="utf-8")
        CERTIFICATE.write_bytes(gzip.compress(evidence, mtime=0))
    check(parse(PATH.read_bytes()), report)
    check(sha256(gzip.decompress(CERTIFICATE.read_bytes())).hexdigest(), report["proofs"])
    print("M36 hindsight optimum and physical deployments match")


if __name__ == "__main__":
    main()

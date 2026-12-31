"""M66 follow-up. Certify the advice cost and construct nondisturbing branches."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json

from .evidence import canonical, check, parse
from .hint_certificates import certify, flatten, router
from .protocol import ROOT
from .shared_access import observers, products

REGISTRATION = "1326ba19b13cb8002200b46ff5a53d3470cff2c275c6a5e6d8cfd9f011598534"


def extra(r):
    rows, terms = [], []
    for u in range(4):
        stream = list(observers(r, u, r+2))
        for v in stream:
            rows.append({"u": u, "m": v["m"], "words": sorted(v["words"])})
            terms.append(v["pair"])
    return rows, lambda i, j: products(terms[i][1], terms[j][0])[1]


def anchored(r, rows, overlap):
    counts = Counter()
    for i, row in enumerate(rows):
        m = row["m"]
        if m <= r+1:
            key = ("I"*(r+2-m)+"Z"+"I"*(m-1) if m <= r else "IZ"+"I"*(r-1)+"Z")
            if (key, 0) not in map(tuple, row["words"]):
                raise ArithmeticError("missing forward-only anchor")
            counts["anchored"] += 1
        for j, later in enumerate(rows):
            n = later["m"]
            if row["u"] == later["u"] and 1 <= n-m <= r:
                check(overlap(i, j), 1 << (2*m+2))
                check(overlap(j, i), 0)
                counts["gap_pairs"] += 1
    return dict(counts)


def decisions(data, result):
    rows = data["contexts"]
    first = data["groups"]["all"][0]["advice"]["measurement"]
    tree = router(rows)
    totals, examples = {}, {}
    groups = {"primary": first["tags"], "certified": result["tags"],
              "cut": [b["whole"]["members"] for b in data["groups"]["cut"]
                      if not b["whole"]["local"]],
              "pair": [b["whole"]["members"] for b in data["groups"]["pair"]
                       if b["whole"]["kind"] == "measurement_only"]}
    for name, cases in groups.items():
        counts = Counter()
        archive = []
        for block in cases:
            plan = tree(tuple(sorted(block)))
            counts["groups"] += 1
            if plan:
                leaves, branches, depth = flatten(plan, rows, block)
                counts.update(passed=1, leaves=leaves, branches=branches,
                              routed=int(depth > 0), contexts=len(block))
                counts["depth"] = max(counts["depth"], depth)
            else:
                counts["failed"] += 1
            archive.append({"scope": block, "tree": plan})
        examples[name], totals[name] = archive, dict(counts)
    tree.cache_clear()
    return totals, examples


def build():
    protocol = (ROOT/"experiments/m66_hints.json").read_bytes()
    check(sha256(protocol).hexdigest(), REGISTRATION)
    cfg = parse(protocol)
    raw = gzip.decompress((ROOT/"results/M66-advice.json.gz").read_bytes())
    check(sha256(raw).hexdigest(), cfg["primary"])
    summary, record, counts = {}, {}, Counter()
    for key, data in parse(raw).items():
        result = certify(data)
        totals, trees = decisions(data, result)
        region = anchored(int(key), data["contexts"], lambda i, j: data["opposite"][i][j][1])
        counts.update(region)
        counts["pair_switches"] += totals["pair"].get("passed", 0)
        counts["certified"] += int(result["bounds"][0] == result["bounds"][1])
        summary[key] = {"bounds": result["bounds"], "words": result["words"],
                        "clique": len(result["clique"]), "extensions": result["extensions"],
                        "tests": region, "trees": totals}
        record[key] = {"solution": result, "trees": trees}
    for r in (7, 8, 10):
        region = anchored(r, *extra(r))
        counts.update(region)
        summary[str(r)] = {"tests": region}
    return {"registration": REGISTRATION, "primary": cfg["primary"],
            "capacities": summary, "checks": dict(counts)}, record


SUMMARY = ROOT/"benchmarks/M66-hints.json"
RAW = ROOT/"benchmarks/M66-hints.json.gz"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    summary, data = build()
    content = canonical(data)
    summary["sha256"] = sha256(content).hexdigest()
    if args.write:
        SUMMARY.write_text(json.dumps(summary, indent=2, sort_keys=True)+"\n", encoding="utf-8")
        RAW.write_bytes(gzip.compress(content, mtime=0))
    else:
        check(parse(SUMMARY.read_bytes()), summary)
        if content != gzip.decompress(RAW.read_bytes()):
            raise ValueError("M66-hints records changed")
    print("M66-hints verified", summary["checks"])


if __name__ == "__main__":
    main()

"""M68 exact coefficient and winding audit, including new cyclic currents."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json

from .current_formulas import REAL, audit_moments, averages, masses, prefixes, verify_counts
from .evidence import canonical, check, parse
from .protocol import ROOT

REGISTRATION = "8af800c6ce6bc9f977ba7fbd74ee1ecc6d5531c9c1b7b93e10053f4e0be52c84"
NEW = (10, 11, 13, 17, 19, 23, 25, 27, 33, 37, 40)


def build():
    file = (ROOT/"experiments/m68_current.json").read_bytes()
    check(sha256(file).hexdigest(), REGISTRATION)
    cfg = parse(file)
    raw = gzip.decompress((ROOT/"results/M68-counts.json.gz").read_bytes())
    check(sha256(raw).hexdigest(), cfg["primary"])
    data = parse(raw)
    length = audit_moments(data["line"], 1024)
    shapes, alias = verify_counts(data)
    totals = Counter(moments=length, shapes=shapes, coherent_folds=alias)
    cases, theoretical = {}, {}
    for size in range(1, 41):
        expressions = averages(size)
        check(len({tuple(row) for row in expressions}) == 1, size % 4 == 0)
        theoretical[str(size)] = [[[q.numerator, q.denominator] for q in row] for row in expressions]
    for size in list(map(int, data["cyclic"]))+list(NEW):
        prior = str(size) in data["cyclic"]
        responses = {}
        for k, (a, b) in enumerate(averages(size)):
            for j in range(4):
                key = f"{j}/{k}"
                limit = a*REAL[j]+b*REAL[j-1]
                one = ([v["B"][0] for v in data["cyclic"][str(size)][key]] if prior else
                       list(masses(size, j, k, 256)))
                detail = prefixes(one, limit)
                totals["primary_prefixes" if prior else "new_prefixes"] += detail[0]
                responses[key] = {"limit": [limit.numerator, limit.denominator], "moments": detail,
                                  "mass": one if not prior else []}
        cases[str(size)] = responses
    return {"registration": REGISTRATION, "primary": cfg["primary"],
            "checks": dict(totals), "extra": NEW, "projections": theoretical}, cases


SUMMARY = ROOT/"benchmarks/M68-current.json"
RAW = ROOT/"benchmarks/M68-current.json.gz"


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
            raise ValueError("M68-current records changed")
    print("M68-current verified", summary["checks"])


if __name__ == "__main__":
    main()

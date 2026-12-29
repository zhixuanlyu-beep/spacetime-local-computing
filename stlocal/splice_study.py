"""Audit the downstream effect of fixing only the first pair of visits."""
from argparse import ArgumentParser
from collections import Counter
from fractions import Fraction
import gzip
from hashlib import sha256
import json

from .evidence import canonical, check, parse
from .feedback_equivalence import blind, commute, slide_test
from .feedback_run import linear
from .m19 import archive
from .record_effects import I, ZERO
from .record_station import readings
from .splice_run import PROTOCOL, RAW, REPORT, propagate, protocol


def compare(cases, control, group, name):
    counts = Counter(total=0, changed=0, changed_probability=0, changed_contrast=0,
                     preparations=0)
    per_visit = Counter()
    largest, witness, first = Fraction(), None, None
    for key in sorted(cases):
        for prep in sorted(cases[key]):
            runs = cases[key][prep]
            low, high = runs[control]
            affected = False
            for i, (a, b) in enumerate(zip(low[group], high[group], strict=True), 1):
                if name == "chord" and i == 1:
                    check(a[name], ZERO)
                    check(b[name], I)
                    continue
                x, y = a[name], b[name]
                u, v, re, im, _ = linear((1, x), (-1, y))
                counts["total"] += 1
                counts["changed"] += x != y
                counts["changed_contrast"] += bool(re or im)
                if (control in ("clock", "clock_feedback") or
                        control == "feedback" and name == "chord" and i == 2):
                    if x != y:
                        raise ArithmeticError(("unexpected change", key, prep, control, i, name, x, y))
                if not (u+v or re or im):
                    continue
                counts["changed_probability"] += 1
                per_visit[str(i)] += 1
                affected = True
                if first is None or i < first[2]:
                    first = [key, prep, i]
                for turn, (l, h) in enumerate(zip(readings(x)["pure"], readings(y)["pure"], strict=True)):
                    gap = abs(Fraction(*h)-Fraction(*l))
                    if gap > largest:
                        largest, witness = gap, [key, prep, i, turn, l, h]
            counts["preparations"] += affected
    return {**counts, "per_visit": dict(per_visit), "first": first, "witness": witness,
            "max_gap": [largest.numerator, largest.denominator]}


def report(cases):
    cfg = protocol()
    stats = {}
    for cut in cfg["controls"]:
        stats[cut] = {name: compare(cases, cut, group, name)
                      for group, names in (("pairs", ("u", "port", "g_out", "chord")),
                                           ("detector", ("left", "parity"))) for name in names}
    return {"protocol": PROTOCOL, "raw_sha256": sha256(canonical(cases)).hexdigest(),
            "cuts": stats, "field": commute(), "after_observation": slide_test(),
            "observer": blind(archive("M54-feedback.json.gz")["cases"])}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--replay", action="store_true", help="rerun both physical propagation orders")
    args = parser.parse_args()
    if args.write and args.replay:
        cases = propagate()
        RAW.write_bytes(gzip.compress(canonical(cases), mtime=0))
    else:
        cases = parse(gzip.decompress(RAW.read_bytes()))
    doc = report(cases)
    if args.write:
        REPORT.write_text(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True)+"\n")
    else:
        check(doc, parse(REPORT.read_bytes()))
        if args.replay:
            check(propagate(), cases)
    print("M54 splice verified", doc["observer"])


if __name__ == "__main__":
    main()

"""M64-access. Reproduce the signed visibility tests and complementary phase readout."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json

from .access_fringe import fringes
from .access_law import symbolic
from .access_vectors import vectors
from .edition import spec
from .evidence import canonical, check, parse
from .m64 import lessons
from .protocol import ROOT

REGISTRATION = "399bdc7c8ebeef7d91707db1eb31dcfbb1a24159019cb0ed988af4c44b272608"
PRIMARY = "2fcba113f9538c11695280d4ccd97eeb4f2dec87ad89fcb5cfbddf79bb9b9102"
SUMMARY = ROOT/"benchmarks/M64-access.json"
RAW = ROOT/"benchmarks/M64-access.json.gz"


def build():
    check(sha256((ROOT/"experiments/m64_access.json").read_bytes()).hexdigest(), REGISTRATION)
    raw = gzip.decompress((ROOT/"results/M64-readout.json.gz").read_bytes())
    check(sha256(raw).hexdigest(), PRIMARY)
    cfg = spec("M64")
    records = {}
    report = dict(protocol=REGISTRATION, primary=PRIMARY)
    for kind in ("symbolic", "zero", "plus", "mixed"):
        rows, totals = {}, Counter()
        for r in range(1, 129 if kind == "symbolic" else 7):
            for u in range(4):
                trial = symbolic(r, u) if kind == "symbolic" else vectors(r, u, kind)
                rows[f"{r}/{u}"] = trial
                totals.update(trial["counts"])
        report[kind] = dict(totals)
        records[kind] = rows
    records["fringe"], report["fringe"] = fringes(cfg, lessons(cfg, None), parse(raw)["source"])
    packed = canonical(records)
    report["sha256"] = sha256(packed).hexdigest()
    return report, packed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    summary, packed = build()
    if args.write:
        SUMMARY.write_text(json.dumps(summary, sort_keys=True, indent=2)+"\n")
        RAW.write_bytes(gzip.compress(packed, mtime=0))
    else:
        check(parse(SUMMARY.read_bytes()), summary)
        if gzip.decompress(RAW.read_bytes()) != packed:
            raise ValueError("access record changed")
    print("M64-access verified", summary["symbolic"], summary["fringe"])


if __name__ == "__main__":
    main()

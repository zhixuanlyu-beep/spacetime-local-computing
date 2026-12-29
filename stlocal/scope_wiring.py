"""Rewire a Boolean-equivalent consumer. Compare raw frames and finite screening sets."""
from argparse import ArgumentParser
from collections import Counter
import gzip
from hashlib import sha256
import json
import sys

from .edition import spec
from .evidence import canonical, check, parse
from .protocol import ROOT
from .scope_grammar import Source, lower, ordered
from .scope_panels import PREDICTION, PROTOCOL, panel, predict, primary
from .scope_service import service

SEAL = "92b65f816bdce3a8c7329991636f346c9613601612d6c73d7db9e3a70a75be7d"
REPORT = ROOT/"benchmarks/M56-wiring.json"
REPLAYS = ROOT/"benchmarks/M56-wiring.json.gz"


def restore():
    probes, raw = primary()
    previous = gzip.decompress(PREDICTION.read_bytes())
    check(sha256(previous).hexdigest(), SEAL)
    check(parse(previous), predict(probes, raw))
    return probes, raw, parse(previous)


def tiny(cfg, engine):
    """A constant, already computed guard. The consumer only reads x0."""
    if engine == "reversible":
        return {}
    out = {}
    for slot in ("front", "back", "typed"):
        t = lower(Source(0, 2, 0, slot), engine)
        for guard in (0, 1):
            tree = t[0], t[1], 5+guard, t[3]
            for side in ("left", "right"):
                for dual in (False, True):
                    key = f"{slot}/{guard}/{side}/{int(dual)}"
                    out[key] = service(engine, tree, guard*65535, side, cfg["limits"], dual=dual)
    return out


def projection(small, source, truth, side, dual):
    """Lift four measured (x0,y) pairs at each guard value to the physical addresses."""
    mask = 0
    for row in range(32):
        guard = truth >> (row//2) & 1
        case = small[f"{source.slot}/{guard}/{side}/{int(dual)}"]
        local = (row & 16) | (row & 1)
        if case["bad"] >> local & 1:
            mask |= 1 << row
    return mask


def physical(cfg, probes):
    records = {}
    for engine in cfg["engines"]:
        results = {}
        for pos, (src, info) in enumerate(zip(ordered(cfg), probes[engine], strict=True), 1):
            if info["truth"] is None:
                continue
            candidate = lower(src, engine)
            results[str(pos)] = {name: service(engine, candidate, info["truth"], name, cfg["limits"],
                                               dual=True) for name in ("left", "right")}
        records[engine] = {"cases": results, "small": tiny(cfg, engine)}
        print("M56 dual", engine, len(results), file=sys.stderr, flush=True)
    return records


def evaluate(cfg, probes, raw, forecast, records):
    output = {}
    candidates = ordered(cfg)
    for engine in cfg["engines"]:
        old = raw[engine]["services"]
        measured = records[engine]["cases"]
        small = records[engine]["small"]
        check(sorted(old), sorted(measured))
        changed = {}
        for name in ("left", "right"):
            before = forecast[engine]["primary"][name]
            invalid = []
            count = Counter()
            for i in sorted(old, key=int):
                m, n = old[i][name], measured[i][name]
                pos = int(i)-1
                unrestricted = forecast[engine]["unrestricted"][i]
                info = probes[engine][pos]
                count.update(old_bad=int(bool(m["bad"])), new_bad=int(bool(n["bad"])),
                             new_bad_rows=n["bad"].bit_count(), old_bad_rows=m["bad"].bit_count(),
                             new_uncovered=int(bool(n["bad"]) and not n["bad"] & before["mask"]),
                             predicted_wrong=int(n["bad"] != unrestricted),
                             fixed=int(bool(m["bad"]) and not n["bad"]),
                             calls=sum(map(len, n["trials"])))
                if small:
                    for flag, data in ((False, m), (True, n)):
                        pred = projection(small, candidates[pos], info["truth"], name, flag)
                        count["kernel_mismatch"] += int(pred != data["bad"])
                        count["kernel_checks"] += 1
                if not m["bad"] and n["bad"]:
                    invalid.append([int(i), info["truth"], n["first"]])
                if not m["bad"] and not n["bad"]:
                    count.update(joint_pass=1, cost_original=sum(m["cost"]),
                                 cost_dual=sum(n["cost"]))
            after = panel([cases[name]["bad"] for cases in measured.values()])
            changed[name] = {"counts": dict(count), "old": before, "new": after, "lost": invalid}
        output[engine] = changed
    return {"protocol": PROTOCOL, "prediction": SEAL, "engines": output,
            "raw_sha256": sha256(canonical(records)).hexdigest()}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--cached", action="store_true")
    args = parser.parse_args()
    if args.write and args.cached:
        parser.error("cannot generate evidence from a cache")
    cfg = spec("M56")
    probes, raw, forecast = restore()
    data = parse(gzip.decompress(REPLAYS.read_bytes())) if args.cached else physical(cfg, probes)
    report = evaluate(cfg, probes, raw, forecast, data)
    if args.write:
        REPLAYS.write_bytes(gzip.compress(canonical(data), mtime=0))
        REPORT.write_text(json.dumps(report, indent=2, sort_keys=True)+"\n")
    else:
        check(report, parse(REPORT.read_bytes()))
        if canonical(data) != gzip.decompress(REPLAYS.read_bytes()):
            raise ValueError("changed dual observations")
    print("M56 matches dual archive", sum(len(v["cases"]) for v in data.values()))


if __name__ == "__main__":
    main()

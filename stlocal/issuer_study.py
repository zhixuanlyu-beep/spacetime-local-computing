"""Post-registered check of the cyclic scheduler against the sealed M46 study."""
from argparse import ArgumentParser
from collections import Counter
import gzip
from hashlib import sha256
import json

from .chamber_runs import inputs
from .edition import spec
from .evidence import canonical, check, parse
from .issuer_checks import POLICIES, front, inspect, issue, order_check
from .local_issuer import Issuer
from .m19 import archive
from .protocol import ROOT
from .pulse_order import precedence
from .pulse_runs import run

PROTOCOL = "617d9fb3afc886bae6266114bbc617c10b62d9628aeec6ccfeb05830fbd90def"
REPORT = ROOT/"benchmarks/M46-local.json"
RAW = ROOT/"benchmarks/M46-local.json.gz"


def trial(ring, seed, b, pairs, preparations, reference):
    start = ring.entrance(seed)
    board = Issuer(ring, b)
    before = precedence(ring, start, b, pairs+ring.n+1)
    samples = {f"{clock}/{q}": {} for clock, q in preparations}
    for p, priority in enumerate(POLICIES):
        path, undo, frames = issue(board, start, pairs, priority)
        order_check(before, path, undo)

        def inspect_front(index, packet):
            front(board, b, frames[index], packet)

        for clock, q in preparations:
            key = f"{clock}/{q}"
            row = run(ring, seed, b, clock, q, pairs, (path, undo, {}), inspect_front)
            del row["issuer"]
            if reference is not None and p < 2:
                check(row, {k: v for k, v in reference[key][p].items() if k != "issuer"})
            if p:
                for k in ("arrivals", "returns"):
                    check(row[k], samples[key]["low"][k])
            samples[key][priority] = row
    return samples


def analyze():
    check(sha256((ROOT/"experiments/m46_local.json").read_bytes()).hexdigest(), PROTOCOL)
    cfg = spec("M46")
    primary = archive("M46-pulses.json.gz")
    data = {"small": {}, "larger": {}}
    small, large = Counter(), Counter()
    pairs, prep = cfg["stream"]["pairs"], cfg["stream"]["preparations"]
    for group, key, ring, word in inputs(spec("M43")):
        for b in (0, 1):
            name = f"{key}/{b}"
            if group == "small":
                row = inspect(ring, ring.entrance(word), b, cfg["ideal_limit"])
                for k in ("ideals", "arcs"):
                    check(row[k], primary["ideals"][name][k])
                small.update({k: v for k, v in row.items() if k != "width"})
                small["cases"] += 1
                small["max_width"] = max(small["max_width"], row["width"])
                data["small"][name] = row
            else:
                old = {f"{c}/{q}": primary["streams"][f"{name}/{c}/{q}"] for c, q in prep}
                samples = trial(ring, word, b, pairs, prep, old)
                data["larger"][name] = samples
                for records in samples.values():
                    low, high = records["first"], records["defer"]
                    delta = high["work"]-low["work"]
                    large["comparisons"] += 1
                    large["different_end"] += low["end"] != high["end"]
                    large["different_work"] += bool(delta)
                    large["saved_by_first"] += delta
                    large["max_delta"] = max(large["max_delta"], delta)
                    large["max_width"] = max(large["max_width"], ring.n+7)
                    for row in records.values():
                        large.update(runs=1, closures=pairs)
                        large.update({k: int(row[k]) for k in ("work", "actual_waits", "other_inverse",
                                                             "different_halves", "outside")})
    raw = canonical(data)
    return {"protocol": PROTOCOL, "raw_sha256": sha256(raw).hexdigest(),
            "small": small, "larger": large}, raw


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    result, raw = analyze()
    if args.write:
        REPORT.write_text(json.dumps(result, indent=2, sort_keys=True)+"\n", encoding="utf-8")
        RAW.write_bytes(gzip.compress(raw, mtime=0))
    else:
        check(result, parse(REPORT.read_bytes()))
        if raw != gzip.decompress(RAW.read_bytes()):
            raise ValueError("different token audit")
    print("M46 local", result)


if __name__ == "__main__":
    main()

"""M71. All-length class cover, exact early calibration and storage repricing."""
import argparse
from collections import Counter
from copy import deepcopy
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from random import Random

from .binding_cache import ONLINE
from .edition import spec
from .evidence import canonical, check, parse
from .m71 import ARCHIVE, common, scenarios
from .protocol import ROOT
from .retention_tapes import sealed
from .sign_catalog import ZERO, costs, extend, palette, reachable
from .sign_learning import fits
from .sign_material import value

REGISTRATION = "4d9f1bc9805d85290f4cf41a3878f2abc04992461ba015afb8a6c60173ddbe72"


def direct(n, mask):
    """Build each column explicitly as four measured bits and a label."""
    space = {0}
    for k in range(1, n):
        if mask >> k & 1:
            continue
        x = [1, 0, 0, 0]
        for i in (k-1, k+1):
            if i and (i == n or mask >> i & 1):
                x[1+(i-1) % 3] ^= 1
        word = 16+8*x[1]+4*x[2]+2*x[3]+int(k == 1)
        space |= {w ^ word for w in space}
    return tuple(sorted(space))


def follow(table, n, mask):
    i = mask >> 2 & 1
    for k in range(3, n+1):
        i = table["edges"][i][1 if k == n else (mask >> k) & 1]
    return table["states"][i][0][-1]


def closures(known, tests):
    profiles, table = reachable()
    coverage, identical = {}, {}
    def inspect(n, m):
        u = direct(n, m)
        if u != follow(table, n, m) or u not in profiles:
            raise ArithmeticError(("incomplete reachable set", n, m))
        return u

    for n in range(4, 14):
        for m in range(1, 1 << n, 4):
            u = inspect(n, m)
            coverage.setdefault(u, n)
            if n == 13 and len(u) == 16 and 1 not in u:
                identical.setdefault(fits(u)[0], m)
            tests["exhaustive"] += 1
    if len(coverage) != len(profiles):
        raise ArithmeticError("short enumeration missed a profile")
    for u, (n, m) in profiles.items():
        if inspect(n, m) != u or coverage[u] != n:
            raise ArithmeticError("wrong shortest example")
    for key, item in known.items():
        n, m = map(int, key.split("/"))
        check(inspect(n, m), item["device"]["pairs"])
        tests["published"] += 1
    for n in (14, 17, 23, 32, 64, 127, 256, 1024):
        rng = Random(710500+n)
        for _ in range(64):
            inspect(n, 1 | rng.getrandbits(n-2) << 2)
            tests["later"] += 1
    cover, clique = palette(profiles)
    check(sorted(identical), sorted(cover))
    if not clique or any(len(v) != 16 for v in clique):
        raise ArithmeticError("no sharp lower bound for arbitrary maps")
    stale = {}
    for left, a in identical.items():
        for right, b in identical.items():
            if left != right:
                wrong = [x for x in range(16) if value(left, x) != value(right, x)]
                check(len(wrong), 8)
                stale[f"{a}/{b}"] = wrong
    records = costs(profiles)
    tests.update(states=len(table["states"]), tables=len(records), stale=len(stale),
                 exact=sum(bool(row["fits"]) for row in records),
                 calibration_nodes=sum(len(row["tree"]) for row in records))
    # Without a trusted size, even a perfect transcript could be drawn
    # from the all-pairs instrument. Conversely a size alone need not be
    # enough outside this apparatus family.
    all_pairs = profiles[tuple(range(32))]
    minimum = [r for r in records if len(r["pairs"]) == 2]
    if len(minimum) != 1 or minimum[0]["expect"][-1] != "0":
        raise ArithmeticError("unexpected size-two model")
    code = minimum[0]["tree"][0][1]
    if code != 2 or value(code, 8) != 0 or (0, 17) in profiles:
        raise ArithmeticError("out-of-family negative control")
    return ({"automaton": table, "profiles": records, "clique": clique, "errors": stale},
            {"parities": cover, "same_length": {str(k): v for k, v in identical.items()},
             "unrestricted": all_pairs, "fault": {"pairs": [0, 17], "unsafe_mask": code}})


def improve(original):
    """Same released draws, same support and verifier, earlier complete certification."""
    packs = deepcopy(original)
    progress = {}
    for name, pack in packs.items():
        counts = Counter()
        for item, tapes in zip(pack["tasks"], pack["visits"], strict=True):
            D = len(item["pairs"])
            mean = sum(Fraction(D, D-(1 << j)) for j in range(D.bit_length()-1))
            expected = item["fixed"]+(item["R"]+5)*mean
            item["expected"] = [expected.numerator, expected.denominator]
            for t in tapes:
                counts.update(before=len(t["shots"]), visits=1)
                space = ZERO
                for k, w in enumerate(t["shots"], 1):
                    space = extend(space, w)
                    if len(space) == D:
                        break
                check(space, item["pairs"])
                if k < len(t["shots"]):
                    counts["shortened"] += 1
                counts["after"] += k
                t["shots"] = t["shots"][:k]
                t["C"] = item["fixed"]+k*(item["R"]+5)
        progress[name] = dict(counts)
    return packs, progress


def winners(runs, n, h):
    prices = {p: runs[p]["bill"]["total"]+(0 if p == "cold" else n*h) for p in ONLINE}
    return [p for p in prices if prices[p] == min(prices.values())]


def differences(cfg, before, after):
    counts, worst = Counter(), {}
    for k, original in before.items():
        old, new = original["runs"], after[k]["runs"]
        n = int(k.split("/")[2])
        for h in cfg["hint"]:
            counts["rank_changes"] += int(winners(old, n, h) != winners(new, n, h))
            counts["price_cases"] += 1
        for mode, row in old.items():
            b, a = row["bill"], new[mode]["bill"]
            check([b["delivered"], b["refused"]], [a["delivered"], a["refused"]])
            delta = a["total"]-b["total"]
            if mode not in ("gap", "oracle"):
                check(row["path"], new[mode]["path"])
            if mode != "gap" and delta > 0:
                raise ArithmeticError("static or future-aware plan became more expensive")
            counts[mode+"_path_changes"] += int(row["path"] != new[mode]["path"])
            counts[mode+"_dearer"] += int(delta > 0)
            counts[mode+"_more_misses"] += int(a["calibrated"] > b["calibrated"])
            if mode not in worst or delta > worst[mode][0]:
                worst[mode] = [delta, k]
    return {"comparisons": dict(counts), "largest_increases": worst}


def build():
    source = (ROOT/"experiments/m71_anytime.json").read_bytes()
    check(sha256(source).hexdigest(), REGISTRATION)
    raw = gzip.decompress((ROOT/"results"/ARCHIVE).read_bytes())
    check(sha256(raw).hexdigest(), parse(source)["primary"])
    tests = Counter()
    cfg = spec("M71")
    instruments = parse(gzip.decompress((ROOT/"results/M70-signs.json.gz").read_bytes()))
    proof, notes = closures(instruments["instruments"], tests)
    packs, progress = improve(sealed(cfg))
    records, results = scenarios(cfg, packs)
    check(common(cfg, records)["prefixes"], 1200)
    change = differences(cfg, parse(raw)["scenarios"], records)
    tests.update(results["checks"])
    return ({"registration": REGISTRATION, "primary": parse(source)["primary"],
             "checks": dict(tests), "catalogue": notes, "tapes": progress, **change,
             "worst": results["worst"]},
            {**proof, "replay": records, "tapes": packs, "tariffs": results["by_tariff"]})


SUMMARY = ROOT/"benchmarks/M71-anytime.json"
RAW = ROOT/"benchmarks/M71-anytime.json.gz"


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
            raise ValueError("M71-anytime records changed")
    print("M71-anytime verified", summary["checks"])


if __name__ == "__main__":
    main()

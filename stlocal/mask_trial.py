"""M69. Independent checks of all exact-recovery decisions and random availability."""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from math import comb

from .evidence import canonical, check, parse
from .mask_criterion import check_tail, no_hand, probabilities, witness
from .protocol import ROOT
from .record_access import optimal, stimulus

REGISTRATION = "da9f6a8361509f6be240e9acaab725e57d100a6931f78d2c243ace1b109032c9"


def reduced_blocks(n):
    """Trace out y for opposite inputs, group the difference by its orthogonal blocks."""
    diff = defaultdict(Counter)
    for j, sign in ((0, 1), (2, -1)):
        parts = defaultdict(dict)
        for (word, y), (a, b) in stimulus(n, j).items():
            if b:
                raise ArithmeticError("unexpected imaginary column")
            parts[y][word] = a
        for y, group in parts.items():
            for x, u in group.items():
                for z, v in group.items():
                    diff[y][x, z] += sign*u*v
    cert = []
    for y, block in sorted(diff.items()):
        half = {(x, z): v for (x, z), v in block.items() if v and not x & 1}
        if any(v and (x ^ z) & 1 == 0 or block[z, x] != v for (x, z), v in block.items()):
            raise ArithmeticError("not an off-diagonal Hermitian block")
        if not half:
            continue
        # Rank one of this off-diagonal block and its squared singular value.
        x0, z0 = next(iter(half))
        for (x, z), v in half.items():
            if v*half[x0, z0] != half[x, z0]*half[x0, z]:
                raise ArithmeticError("more than one singular value")
        cert.append(sum(v*v for v in half.values()))
    return cert


def build():
    file = (ROOT/"experiments/m69_masks.json").read_bytes()
    check(sha256(file).hexdigest(), REGISTRATION)
    cfg = parse(file)
    raw = gzip.decompress((ROOT/"results/M69-records.json.gz").read_bytes())
    check(sha256(raw).hexdigest(), cfg["primary"])
    previous = parse(raw)["access"]
    weights = cfg["probability"]
    checks, prices, masks, curves, variants = Counter(), Counter(), {}, {}, {}
    rank = {}
    for n in range(1, 14):
        words, good = [], Counter()
        for mask in range(1 << n):
            opt, lite, pair = (witness(n, mask) if mask & 1 else [None]*3)
            words.append([opt, lite, pair])
            if n < 13:
                value = previous[str(n)][mask]["visible"]
                check(value[0] == value[1], opt is not None)
                check(value[0] == 0, not mask & 1)
                checks["seen"] += 1
            else:
                actual, _ = optimal(n, mask)
                check(opt is not None, actual == 1)
                checks["new"] += 1
            if opt is not None:
                good[mask.bit_count(), lite is not None] += 1
                prices[str(opt.bit_count())] += 1
                checks["exact"] += 1
                checks["needs_count_parity"] += int(lite is None)
                checks["saves_by_count"] += int(lite is not None and
                                                opt.bit_count() < lite.bit_count())
            elif pair:
                checks["collisions"] += 1
            else:
                checks["lost_source"] += 1
        rank[n] = good
        masks[str(n)] = words
    for a, b in weights:
        curve = {}
        for n, full, lite, den in probabilities(a, b, 1024):
            if n <= 13:
                direct = Counter()
                for (size, easy), count in rank[n].items():
                    mass = count*a**size*(b-a)**(n-size)
                    direct.update(full=mass, lite=mass*int(easy))
                check([full, lite, den], [direct["full"], direct["lite"], b**n])
                checks["weighted"] += 1
            if n >= 2:
                check_tail(a, b, n, full, lite, den)
                checks["bounds"] += 2
            if n <= 16 or not n & (n-1):
                curve[str(n)] = [full, lite, den]
        curves[f"{a}/{b}"] = curve
    for n in range(1, 1025):
        if n > 16 and n & (n-1):
            continue
        lo, hi, den = no_hand(n)
        if not (0 <= lo <= hi < den and (hi-lo)*10**12 < den):
            raise ArithmeticError("inconclusive count-free distance")
        if n <= 7:
            direct = reduced_blocks(n)
            check(direct, [16*comb(n-1, r)*comb(n-1, r-1) for r in range(1, n)])
            checks["density_blocks"] += len(direct)
        variants[str(n)] = [lo, hi, den]
        checks["enclosures"] += 1
    return ({"registration": REGISTRATION, "primary": cfg["primary"], "checks": dict(checks),
             "parity_bits": dict(prices)}, {"witnesses": masks, "availability": curves,
                                           "inaccessible_clock": variants})


SUMMARY = ROOT/"benchmarks/M69-masks.json"
RAW = ROOT/"benchmarks/M69-masks.json.gz"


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
            raise ValueError("M69-masks records changed")
    print("M69-masks verified", summary["checks"])


if __name__ == "__main__":
    main()

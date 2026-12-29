"""Independent forward probability flow for M55. Standard library only."""
from collections import defaultdict
from fractions import Fraction
from functools import lru_cache
import gzip
from hashlib import sha256
import json
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ONE = 1 << 112
S = 32768
R = S*27//512


def load(file):
    b = (ROOT/file).read_bytes()
    return json.loads(gzip.decompress(b) if file.endswith(".gz") else b)


def require(test, msg):
    if not test:
        raise ValueError(msg)


@lru_cache(maxsize=4096)
def weights(point, n):
    """Work outward from the nearest count, testing the entire allowed band."""
    if point in (0, S):
        return [(0 if point == 0 else n, ONE, ONE)]
    a, b = point, S-point
    mid = (n*a+S//2)//S
    start = comb(n, mid)*pow(a, mid)*pow(b, n-mid)
    result = []
    for step in (-1, 1):
        k, numerator = mid, start
        while 0 <= k <= n and abs(k*S-point*n) < R*n:
            if step == 1 or k != mid:
                low = (numerator*ONE) >> (15*n)
                high = -((-numerator*ONE) >> (15*n))
                result.append((k, low, high))
            if step == 1:
                numerator = (numerator*(n-k)*a)//((k+1)*b)
            else:
                numerator = (numerator*k*b)//((n-k+1)*a)
            k += step
    return result


class CounterCheck:
    def __init__(self, book, cert):
        self.fixed = ["none:0", "none:00", "none:000"]
        self.questions = book["questions"]
        self.points = {}
        self.ids = cert["representatives"]
        self.all = (1 << len(self.ids))-1
        self.rules = {p["questions"]: p["actions"] for p in cert["policies"]}
        for q in self.questions:
            values = [Fraction(book["predictions"][q][i])*S for i in self.ids]
            require(all(x.denominator == 1 for x in values), "non-dyadic table")
            self.points[q] = [int(x) for x in values]

    @lru_cache(maxsize=32768)
    def active(self, mask):
        return tuple(i for i in range(len(self.ids)) if mask & (1 << i))

    @lru_cache(maxsize=50000)
    def next_set(self, q, node, kept):
        # Every largest containing set has a minimum predicted value.
        row = self.points[q]
        pool = self.active(node)
        groups = {sum(1 << k for k in pool if 0 <= row[k]-row[j] < 2*R) for j in pool}
        return min((m for m in groups if m & kept == kept), key=lambda m: (-m.bit_count(), m))

    def bounds(self, budget, ident, n, reject_early=False):
        label = self.ids.index(ident)
        frontier = {(self.all, self.all): (ONE, ONE)}
        success = [0, 0]
        for step in range(budget):
            pending = defaultdict(lambda: [0, 0])
            for (node, alive), (lo, hi) in frontier.items():
                q = (self.fixed[step] if step < 3 else
                     self.questions[self.rules[budget][f"{node:x}/{budget-step}"]])
                points = self.points[q]
                options = weights(points[label], n)
                if not options:
                    continue
                # The tuple of compatible labels is constant until a threshold
                # is crossed. For each integer k re-evaluate the membership bit
                # when necessary. All k are weighted separately.
                ranges = defaultdict(int)
                for j in self.active(alive):
                    start = max(0, ((points[j]-R)*n)//S+1)
                    stop = min(n+1, ((points[j]+R)*n+S-1)//S)
                    if start < stop:
                        ranges[start] |= 1 << j
                        ranges[stop] |= 1 << j
                changes = sorted(ranges.items(), reverse=True)
                keep = 0
                for k, a, b in sorted(options):
                    while changes and changes[-1][0] <= k:
                        keep ^= changes.pop()[1]
                    require(keep & (1 << label), "excluded correct observation")
                    child = self.next_set(q, node, keep)
                    dest = success if child.bit_count() == 1 else pending[child, keep]
                    dest[0] += (lo*a)//ONE
                    dest[1] += (hi*b+ONE-1)//ONE
            frontier = pending
            if reject_early:
                upper = success[1]+sum(hi for _, hi in frontier.values())
                if upper*100 < 99*ONE:
                    return 0, upper
            if not frontier:
                break
        require(not frontier, "unresolved branch")
        return tuple(success)


def verify():
    book = load("experiments/m55_questions.json.gz")
    cert = load("benchmarks/M55-adaptive.json.gz")
    report = load("benchmarks/M55-shots.json")
    raw = gzip.decompress((ROOT/"benchmarks/M55-shots.json.gz").read_bytes())
    require(sha256(raw).hexdigest() == report["raw_sha256"], "wrong results")
    ledger = json.loads(raw)
    unit = report["unit"]
    test = CounterCheck(book, cert)
    result = {}
    for item in cert["policies"]:
        size = item["questions"]
        summary, rows = report["policies"][str(size)], ledger[str(size)]
        chosen = summary["minimum"]["n"]
        require(len(rows["failed"]) == chosen-1, "missing smaller allocation")
        for n, (who, hi) in enumerate(rows["failed"], 1):
            _, upper = test.bounds(size, who, n, True)
            require(100*hi < 99*unit and 100*upper < 99*ONE, ("counterexample", size, who, n))
        for key, n in (("minimum", chosen), ("next", chosen+1)):
            record = []
            for i, who in enumerate(test.ids):
                lo, hi = test.bounds(size, who, n)
                left, right = rows[key][i]
                require(lo*unit <= right*ONE and hi*unit >= left*ONE,
                        ("disjoint intervals", size, who, n))
                if key == "minimum":
                    require(lo*100 >= 99*ONE, "no confidence guarantee")
                record.append((lo, hi))
            require(summary[key]["lower"] == min(a for a, b in rows[key]), "bad worst case")
            require(summary[key]["upper"] == min(b for a, b in rows[key]), "bad worst case")
            if key == "next":
                require(min(hi for _, hi in record)*100 < 99*ONE, "no reversal")
        result[size] = chosen
        print("verified all smaller allocations and both endpoints", size, chosen, flush=True)
    return result


if __name__ == "__main__":
    print("M55 forward count check OK", verify())

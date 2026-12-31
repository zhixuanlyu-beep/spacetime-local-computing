"""M69. Check finite and fresh histories by pair sums without the simulator."""
from collections import Counter, defaultdict
from functools import lru_cache
import gzip
from hashlib import sha256
import json
from math import prod
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def need(ok, problem):
    if not ok:
        raise ValueError(problem)


def unpack(path, digest):
    raw = gzip.decompress((ROOT/path).read_bytes())
    need(sha256(raw).hexdigest() == digest, path)
    return json.loads(raw)


@lru_cache(None)
def pairs(n, capacity):
    """Count path pairs arriving at the same hand. A cell sees one rotation
    per 1 in its residue class. Only the difference between exponents matters.
    """
    groups = defaultdict(list)
    for w in range(1 << n):
        turns = [0]*capacity
        for i in range(n):
            turns[i % capacity] += (w >> i) & 1
        sign = 1-2*((w & (w >> 1)).bit_count() & 1)
        groups[w.bit_count()].append((w, turns, sign))
    table = Counter()
    for x, group in groups.items():
        for u, left, a in group:
            for v, right, b in group:
                degrees = tuple(sorted(abs(p-q) for p, q in zip(left, right) if p != q))
                key = x, (u ^ v) & 1, (u ^ v) >> (n-1), degrees
                table[key] += a*b
    return table


def prediction(n, capacity, a, d, j):
    # d^k cos(k theta) for cos(theta)=a/d.
    co = [1, a]
    for _ in range(2, n+1):
        co.append(2*a*co[-1]-d*d*co[-2])
    out = [[0]*(n+1) for _ in range(2)]
    for (x, phase, last, turns), weight in pairs(n, capacity).items():
        unit = d**(n-sum(turns))*prod(co[k] for k in turns)
        scale = weight*unit*((1, 0, -1, 0)[j] if phase else 1)
        out[0][x] += scale
        out[1][x] += -scale if last else scale
    return out


def smallest(n, mask):
    received = (1 << n) | mask
    missing = ((1 << n)-1) ^ mask
    candidate = received
    opt = lite = None
    while True:
        neighbors = candidate & ~1
        effect = (neighbors << 1) ^ (neighbors >> 1) ^ -(candidate & 1)
        if not (effect ^ 2) & missing:
            pair = candidate.bit_count(), candidate
            if opt is None or opt > pair:
                opt = pair
            if not candidate & 1 and (lite is None or lite > pair):
                lite = pair
        if candidate == 0:
            return [None if item is None else item[1] for item in (opt, lite)]
        candidate = (candidate-1) & received


def audit():
    report = json.loads((ROOT/"results/M69.json").read_bytes())
    check = json.loads((ROOT/"benchmarks/M69-masks.json").read_bytes())
    sig = report["raw_sha256"]["M69-records.json.gz"]
    need(check["primary"] == sig, "different prior records")
    data = unpack("results/M69-records.json.gz", sig)
    more = unpack("benchmarks/M69-masks.json.gz", check["sha256"])
    stats = Counter()
    for time, block in data["rail"].items():
        capacity = 2*(int(time)+1)
        for key, trial in block["runs"].items():
            a, d, j = map(int, key.split("/"))
            for n, item in enumerate(trial[:8], 1):
                direct = prediction(n, capacity, a, d, j)
                joint = [[v*d**n for v in row] for row in direct]
                need(joint == item["joint"], (key, time, n))
                stats["return" if n > capacity else "fresh"] += 1
    for key, group in data["fresh"].items():
        a, d = map(int, key.split("/"))
        for j in range(4):
            for n, item in enumerate(group["density"][str(j)][:8], 1):
                need(prediction(n, n, a, d, j) == item["joint"], ("channel", n, a, d, j))
                stats["channel"] += 1
    for time, words in more["witnesses"].items():
        n = int(time)
        need(len(words) == 1 << n, "missing masks")
        for m, (opt, lite, pair) in enumerate(words):
            if not m & 1:
                need((opt, lite, pair) == (None,)*3, "missing input")
                continue
            need(smallest(n, m) == [opt, lite], (n, m, "nonminimal parity"))
            stats["minimal"] += 1
            if opt is not None:
                need(pair is None, "spurious ambiguity")
                continue
            x, y = pair
            need((x ^ y) & 2 and not (x | y) & m and max(x, y) < 1 << n, "bad collision")
            need(x.bit_count() == y.bit_count(), "different residual count")
            for i in range(1, n+1):
                if i == n or m >> i & 1:
                    need(not ((x ^ y) & (5 << (i-1))).bit_count() % 2, "different neighbors")
            stats["witnesses"] += 1
    return dict(stats)


if __name__ == "__main__":
    print("M69 independent path-pair and recovery checks", audit())

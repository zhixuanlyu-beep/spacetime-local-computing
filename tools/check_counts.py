"""M68. Sum full paths in the physical count coordinate. Standard library only."""
from collections import Counter, defaultdict
from functools import lru_cache
import gzip
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def demand(test, reason):
    if not test:
        raise ValueError(reason)


@lru_cache(None)
def paths(n, c0, c1, k, j):
    """Each word specifies n initial bits and one final output bit."""
    out = []
    for value in range(1 << (n+1)):
        count = n*c0-(c0-c1)*(value >> 1).bit_count()
        sign = (value & (value >> 1)).bit_count() % 2
        phase = ((value >> n)*j+k*count+sign*2) % 4
        out.append((value & 1, count, (1, 0, -1, 0)[phase], (0, 1, 0, -1)[phase]))
    return out


def expected(n, size, c0, c1, k, j):
    vector = defaultdict(lambda: [0, 0])
    for b, count, x, y in paths(n, c0, c1, k, j):
        unit = vector[b, count % size]
        unit[0] += x
        unit[1] += y
    return [[b, t, *v] for (b, t), v in sorted(vector.items()) if any(v)]


def audit():
    source = json.loads((ROOT/"results/M68.json").read_bytes())
    payload = gzip.decompress((ROOT/"results/M68-counts.json.gz").read_bytes())
    signature = sha256(payload).hexdigest()
    demand(source["raw_sha256"]["M68-counts.json.gz"] == signature, "changed count data")
    data = json.loads(payload)
    stats = Counter()
    for device in data["device"]:
        s, t, word, prefix = device["layout"]
        demand(s-word.bit_count() == 3 and len(prefix) == t-3, "nonmatching layout")
        counts = [t+5-("0"+prefix+suffix).count("01") for suffix in ("10", "01")]
        demand(counts == device["center"], "center counts")
        length = t+5
        for order, reverse in device["schedules"]:
            demand(sorted(order) == sorted(reverse) == sorted(list(range(t+s+7))*length), "address set")
            demand(order != reverse[::-1], "rollback by replay")
        for name, pair in device["runs"].items():
            size, k, j = map(int, name.split("/"))
            for path in pair:
                for n, item in enumerate(path, 1):
                    want = expected(n, size, *counts, k, j)
                    demand(item["hand"] == want, ("trajectory sum", name, n))
                    demand(len(item["center"]) == length and len(item["marks"]) == 3, "permission")
                    stats["surfaces"] += 1
                    stats["path_terms"] += 1 << (n+1)
    paths.cache_clear()
    for key, case in data["line"].items():
        for n, row in case["weights"].items():
            n = int(n)
            demand(sum(row) == 2 << n, "lost mass")
            for power, name in ((1, "Y"), (2, "Y2")):
                want = sum(w*(n-2*x)**power for x, w in enumerate(row))
                demand(want == case[name][n-1], ("moment", key, n))
                stats["moments"] += 1
    for name, circuit in data["counters"].items():
        N, gates = int(name), circuit["program"]
        w = N.bit_length()-1
        demand(circuit["gates"] == len(gates), "gate bill")
        for n in range(N):
            bits = [(n >> i) & 1 for i in range(w)]+[0]*circuit["scratch"]
            for orientation, target in ((gates, (n+1) % N), (reversed(gates), n)):
                for ports in orientation:
                    demand(1 <= len(ports) <= 3, "carry arity")
                    bits[ports[-1]] ^= int(all(bits[j] for j in ports[:-1]))
                demand(sum(b << i for i, b in enumerate(bits)) == target, "dirty pointer")
            stats["increments"] += 1
    return dict(stats)


if __name__ == "__main__":
    print("M68 full-path verification OK", audit())

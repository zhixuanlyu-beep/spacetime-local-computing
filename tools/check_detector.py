"""Independent M52 verifier. Fast-path ordering and four Fourier modes only.

No stlocal imports. Keep two columns of Gaussian integers for the incoming
particle, and trace out every variable except the detector parity.
"""
from collections import Counter
from functools import lru_cache
import gzip
from hashlib import sha256
import json
from math import gcd
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def order(s, t, word):
    # Word positions 0..s-2 describe the other path. Topologically sort just
    # the remaining open chain once. Equal neighboring counts restore its arrows.
    pred = [set() for _ in range(t)]
    for i in range(t-1):
        j = (word >> (s-1+i)) & 1
        pred[i+1-j].add(i+j)
    path, done = [], set()
    while len(done) < t:
        v = next(i for i in range(t-1, -1, -1) if i not in done and pred[i] <= done)
        done.add(v)
        if v:
            path.append(v)
    return tuple(path)


def add(table, k, a, b):
    x, y = table.get(k, (0, 0))
    if x+a or y+b:
        table[k] = x+a, y+b
    else:
        table.pop(k, None)


def transform(src, i, n, detector, k, q, mix):
    dst = {}
    for (pos, p, g, d), (a, b) in src.items():
        if i == n:
            h = g ^ int(pos == n-1)
            # In a Fourier sector the two arms pick up i to the power
            # k times (2+h) or (3-h), and arm 1 also receives i^q.
            for out in (0, 1):
                phase0 = k*(2+h) % 4
                phase1 = (k*(3-h)+q+2*(p ^ out)) % 4
                turns = ((a, b), (-b, a), (-a, -b), (b, -a))
                x, y = turns[phase0]
                u, v = turns[phase1]
                add(dst, (pos, out, h ^ out, d), x+u, y+v)
            continue
        other = (2*i-1)-pos if pos in (i-1, i) else pos
        if i != detector or not mix:
            flag = d ^ int(i == detector and other == i-1)
            add(dst, (other, p, g, flag), a, b)
        else:
            # (I + SWAP) + i(I - SWAP), even when both local bits are zero.
            add(dst, (pos, p, g, d ^ int(pos == i-1)), a-b, b+a)
            add(dst, (other, p, g, d ^ int(other == i-1)), a+b, b-a)
    return dst


def block(a, b):
    aa = bb = x = y = d = e = 0
    for key in a.keys() | b.keys():
        r, s = a.get(key, (0, 0))
        u, v = b.get(key, (0, 0))
        d += r*r+s*s
        e += u*u+v*v
        if key[-1]:
            aa += r*r+s*s
            bb += u*u+v*v
            x += r*u+s*v
            y += r*v-s*u
    if d == 0 or d != e:
        raise ArithmeticError("column norms diverged")
    return aa, bb, x, y, d


@lru_cache(maxsize=4096)
def sweep(path, detector, k, q, mix, visits):
    n = len(path)
    a = {(0, 0, 0, 0): (1, 0)}
    b = {(n-1, 0, 0, 0): (1, 0)}
    rows = []
    for layer in range(visits):
        for i in path:
            if i == n and layer % 3:
                continue
            a = transform(a, i, n, detector, k, q, mix)
            b = transform(b, i, n, detector, k, q, mix)
            if i == detector:
                rows.append(block(a, b))
    return tuple(rows)


def predict(s, t, seed, x, clock, q, mix, visits):
    path = order(s, t, seed)
    detector = x-(s+3)
    if not 1 <= detector < t-1 or clock not in ("z", "k1"):
        raise ValueError("invalid detector or preparation")
    modes = range(4) if clock == "z" else (1,)
    traces = [sweep(path, detector, k, q, mix, visits) for k in modes]
    results = []
    for sample in zip(*traces, strict=True):
        if len({z[-1] for z in sample}) != 1:
            raise ArithmeticError("different Fourier weights")
        totals = list(map(sum, zip(*sample, strict=True)))
        divisor = gcd(*totals)
        results.append([v//divisor for v in totals])
    return results


def ratio(n, den):
    factor = gcd(n, den)
    return [n//factor, den//factor]


def inventory(geometry):
    result = set()
    for domain in ("additional", "exhaustive"):
        for s, t in geometry[domain]:
            n = s+t-2
            words = range(2**n)
            if domain == "additional":
                mask = 2**n-1
                odd = int(("10"*((n+1)//2))[-n:], 2)
                words = (0, mask, odd, mask-odd)
            result.update(f"{s}/{t}/{word}/{site}" for word in words
                          for site in range(s+4, s+t+2))
    return result


def verify(records, visits):
    counts = Counter()
    for key, device in records.items():
        s, t, seed, x = map(int, key.split("/"))
        counts["devices"] += 1
        if set(device["effects"]) != {"z/0", "z/1", "k1/0", "k1/1"}:
            raise ValueError(f"missing setting at {key}")
        responds = False
        for setting, stored in device["effects"].items():
            clock, q = setting.split("/")
            for mix, name in ((True, "scatter"), (False, "swap")):
                rows = predict(s, t, seed, x, clock, int(q), mix, visits)
                if rows != stored[name]:
                    raise ValueError(f"different effect at {key}, {setting}, {name}")
                counts[name] += len(rows)
                if not mix:
                    if any(a[2] or a[3] for a in rows):
                        raise ValueError("control interference")
                    continue
                values, signals = [], []
                for u, v, a, b, d in rows:
                    mean = ratio(u+v, 2*d)
                    pure = [ratio(u+v+2*z, 2*d) for z in (a, -b, -a, b)]
                    signals.append(len({tuple(r) for r in pure}) > 1)
                    counts["phase_sensitive"] += signals[-1]
                    counts["complete"] += [1, 1] in pure and [0, 1] in pure
                    values.append({"pure": pure, "mixed": mean})
                responds |= any(signals)
                counts["responding"] += any(signals)
                counts["loses_response"] += any(x and not y for x, y in zip(signals, signals[1:]))
                if stored["readings"] != values:
                    raise ValueError(f"different probabilities at {key}, {setting}")
        counts["devices_responding"] += responds
    return dict(counts)


def main():
    cfg = json.loads((ROOT/"experiments/m52.json").read_bytes())
    doc = json.loads((ROOT/"results/M52.json").read_bytes())
    name = "M52-records.json.gz"
    raw = gzip.decompress((ROOT/"results"/name).read_bytes())
    if sha256(raw).hexdigest() != doc["raw_sha256"][name]:
        raise ValueError("changed effects archive")
    records = json.loads(raw)
    if set(records) != inventory(cfg["geometry"]):
        raise ValueError("unexpected geometry")
    counts = verify(records, cfg["geometry"]["visits"])
    for field in ("devices", "phase_sensitive", "complete", "responding"):
        if counts[field] != doc["result"]["counts"][field]:
            raise ValueError(f"different summary: {field}")
    if counts["swap"] != counts["scatter"] or counts["scatter"] != doc["result"]["counts"]["observations"]:
        raise ValueError("mismatched number of visits")
    print("M52 independent Fourier reconstruction OK", counts)


if __name__ == "__main__":
    main()

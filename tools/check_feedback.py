"""Independent M54 reconstruction by Fourier modes and material passes.

No stlocal imports. The closed chamber is contracted at its first sample.
This predicts local marginal effects but executes no physical chamber pulses.
"""
from collections import defaultdict
from functools import lru_cache
import gzip
from hashlib import sha256
import json
from math import gcd, lcm
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def order(t, bits):
    # A right-to-left run of arrows reverses the order of that interval.
    out = []
    start = 0
    for j in range(t):
        if not bits >> j & 1:
            out.extend(range(j, start-1, -1))
            start = j+1
    if sorted(out) != list(range(t)):
        raise ValueError("incorrect fast word")
    return [i for i in out if i]


def add(out, key, value):
    out[key] += value
    if not out[key]:
        del out[key]


def advance(state, actor, n, detector, k, q, control, forced=None):
    out = defaultdict(complex)
    for (pos, p, g, d), z in state.items():
        if actor == n:
            a = g ^ int(control != "matter" and pos == n-1)
            h = (a if control != "shape" else 0) if forced is None else forced
            f = 0 if control in ("clock", "clock_feedback") else k
            u = 1j**(f*(2+h) % 4)
            v = (1-2*p)*1j**((f*(3-h)+q) % 4)
            for y in (0, 1):
                b = a if control in ("feedback", "clock_feedback") else a ^ y
                add(out, (pos, y, b, d), z*(u+(1-2*y)*v))
            continue
        swap = 2*actor-1-pos if pos in (actor-1, actor) else pos
        if actor == detector and control != "swap":
            for x, amp in ((pos, 1+1j), (swap, 1-1j)):
                add(out, (x, p, g, d ^ int(x == actor-1)), amp*z)
        else:
            add(out, (swap, p, g, d ^ int(actor == detector and swap == actor-1)), z)
    return dict(out)


def project(columns, scale, observation):
    a, b = columns
    rows = defaultdict(lambda: [0, 0, 0j])
    for key in a.keys() | b.keys():
        x, y = a.get(key, 0), b.get(key, 0)
        aa, bb, z = (x.conjugate()*x).real, (y.conjugate()*y).real, x.conjugate()*y
        for name, number in {"norm": 1, **observation(*key)}.items():
            row = rows[name]
            row[0] += aa*number
            row[1] += bb*number
            row[2] += z*number
    if rows.pop("norm") != [scale, scale, 0]:
        raise ArithmeticError("Gram matrix changed")
    results = {}
    for name, (u, v, z) in rows.items():
        nums = (u, v, z.real, z.imag)
        if not all(int(k) == k for k in nums):
            raise ArithmeticError("non-integer amplitude product")
        results[name] = (*map(int, nums), scale)
    return results


@lru_cache(maxsize=2048)
def sector(t, bits, site, k, q, control, pairs, pin=None):
    # One factor of two per scattering and per contracted chamber. The
    # absolute sums in a projected inner product are bounded by 3*scale.
    if pairs > 6:
        raise ValueError("integer products may exceed binary64 bounds")
    n = t-1
    phase_order = order(t, bits)
    columns = [{(x, 0, 0, 0): 1} for x in (0, n-1)]
    pairs_out, detector = [], []
    scale = 1

    def opening(pos, p, g, d):
        u = int(pos == n-1)
        a = g if control == "matter" else g ^ u
        first = (a if control != "shape" else 0) if forced is None else forced
        return {"u": u, "g_in": g, "both": u*g, "drive": a, "chord": first,
                "F1": 1+first, "F2": 2-first, "C": 2}

    for r in range(3*pairs):
        forced = pin if r == 0 else None
        for actor in phase_order:
            if actor == n:
                if r % 3:
                    continue
                row = project(columns, scale, opening)
            columns = [advance(v, actor, n, site, k, q, control, forced) for v in columns]
            if actor == n or actor == site and control != "swap":
                scale *= 4
            if actor == n:
                row.update(project(columns, scale, lambda x, p, g, d: {"port": p, "g_out": g}))
                pairs_out.append(row)
            elif actor == site:
                detector.append(project(columns, scale, lambda x, p, g, d: {"left": x == site-1, "parity": d}))
    return {"pairs": pairs_out, "detector": detector}


def combine(rows, tagged):
    result = {}
    for field in rows[0]:
        values = [r[field] for r in rows]
        d = lcm(*(z[4] for z in values))
        nums = [sum(z[j]*(d//z[4]) for z in values) for j in range(4)]
        if tagged:
            nums[2:] = [0, 0]
        nums.append(d*len(values))
        factor = gcd(*nums)
        result[field] = [n//factor for n in nums]
    return result


def predict(s, t, word, x, clock, q, control, pairs, pin=None):
    if clock not in ("z", "k1") or not 1 <= x-s-3 < t-1 or not 0 <= word < 1 << (s+t-2):
        raise ValueError("bad configuration")
    cases = [sector(t, word >> (s-1), x-s-3, k, q, "base" if control == "tag" else control, pairs, pin)
             for k in (range(4) if clock == "z" else (1,))]
    return {group: [combine(rows, control == "tag") for rows in
                    zip(*(c[group] for c in cases), strict=True)] for group in cases[0]}


def verify(cases, cfg):
    g = cfg["geometry"]
    devices = {f"{r['s']}/{r['t']}/{w}/{x}" for r in g["rings"] for w in r["words"] for x in r["sites"]}
    preps = {f"{clock}/{q}" for clock in g["clocks"] for q in g["q"]}
    if set(cases) != devices:
        raise ValueError("device coverage differs")
    counts = defaultdict(int)
    for key, data in cases.items():
        if set(data["effects"]) != preps:
            raise ValueError("missing preparation")
        for prep, runs in data["effects"].items():
            clock, q = prep.split("/")
            if runs.keys() != cfg["controls"].keys():
                raise ValueError("missing comparison")
            for control, run in runs.items():
                ref = predict(*map(int, key.split("/")), clock, int(q), control, g["pairs"])
                for group in ("pairs", "detector"):
                    for j, (want, got) in enumerate(zip(ref[group], run[group], strict=True), 1):
                        if got != want:
                            raise ValueError(("different measurement", key, prep, control, group, j, want, got))
                        counts[group] += 1
                        counts["matrices"] += len(want)
                        if group == "pairs":
                            counts[control] += bool(want["chord"][2] or want["chord"][3])
    return dict(counts)


def main():
    cfg = json.loads((ROOT/"experiments/m54.json").read_bytes())
    report = json.loads((ROOT/"results/M54.json").read_bytes())
    name = "M54-feedback.json.gz"
    raw = gzip.decompress((ROOT/"results"/name).read_bytes())
    if sha256(raw).hexdigest() != report["raw_sha256"][name]:
        raise ValueError("archive modified")
    counts = verify(json.loads(raw)["cases"], cfg)
    if counts["base"] != report["result"]["observations"]["chord"]["base"]["contrast"]:
        raise ValueError("invalid chord summary")
    print("M54 Fourier effects OK", counts)


if __name__ == "__main__":
    main()

"""Audit M46 via independent gluing, clock eigenmodes and three-period windows."""
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
from check_active import fingerprint
from check_chambers import I, charge, export, field, integer, spectral, step
from check_observer_graphs import load, require
from pulse_paths import PRIORITIES, WORDS, ideal_audit, paths, transport


@lru_cache(maxsize=8)
def optics(q, u):
    return spectral(f"{q}/off/none", u)


def partial(q, u, r, z):
    if not r:
        return [{i: 1} for i in range(32)]
    if r == 7:
        return optics(q, u)
    out = []
    for v in range(32):
        g = v//2 % 2 ^ u
        part = WORDS[g][:(r, z)[g]]
        col = {}
        for i in range(2):
            p = i
            j = v//4 % 4
            for c in part:
                j = (j+int(c == "FW"[p])) % 4
                p ^= int(c == "C")
            col[p+2*g+4*j+(v & 16)] = (-1)**(v % 2*i)
        out.append(col)
    return out


def optics_check(hashes, traces):
    count = 0
    ranks = [(0, 0), *product(range(1, 7), repeat=2), (7, 7)]
    for q, u, (r, z) in product(range(4), range(2), ranks):
        cols = partial(q, u, r, z)
        require(hashes[f"{q}/{u}/{r}/{z}"] == fingerprint(export(cols)), "column amplitudes")
        adjoint = [{} for _ in cols]
        for j, col in enumerate(cols):
            for k, a in col.items():
                adjoint[k][j] = a.conjugate()
        scale = 1 if not r else 4 if r == 7 else 2
        for i, col in enumerate(cols):
            require(step(adjoint, col) == {i: scale}, "column orthogonality")
        count += 1
    require(len(hashes) == count, "coordinate count")
    for q, angle, policy in product(range(4), range(4), ("off", "keep", "erase")):
        source = {4*j+2*g+16*g*int(policy == "keep"): I[(g*angle-j) % 4]
                  for j, g in product(range(4), range(2))}
        state = step(optics(q, 0), source)
        out = defaultdict(complex)
        for i, a in state.items():
            out[i & ~2] += a
            out[i | 2] += (-1)**(i//2 % 2)*a
        values = [sum(charge(a) for j, a in out.items() if j % 4 == k) for k in range(4)]
        require(sum(values) == 64 and values == traces[str(q)][policy][angle], "fringe")
    return count


def returns(t, setup, arrivals):
    clock, q = setup.split("/")
    pos = arrivals[0], (arrivals[0]+1) % (t-1)
    states = [{k+2*g: I[j]*a for k, a in field(clock).items() for g in (0, 1)} for j in range(2)]
    digests = []
    for n, origin in enumerate(arrivals):
        present = {(k//2 % 2) ^ int(source == origin)
                   for source, state in zip(pos, states, strict=True) for k in state}
        require(present == {0, 1}, "both selector values present")
        for i in range(2):
            states[i] = step(optics(int(q), int(pos[i] == origin)), states[i])
            require(sum(charge(a) for a in states[i].values()) == (8 if clock == "k1" else 2)*4**(n+1),
                    "component norm")
        digests.append(fingerprint([integer(x) for x in states]))
    return digests


def validate_streams(key, b, cases, main, totals, times):
    t = int(key.split("/")[1])
    for i, (seq, undo, info) in enumerate(paths(key, b, times)):
        common = transport(key, b, seq)
        common.update(path=fingerprint([seq, undo]), other_inverse=seq[::-1] != undo,
                      actual_waits=common["conditional"])
        for setup, rows in cases.items():
            expected = dict(common, returns=returns(t, setup, common["arrivals"]))
            require(rows[PRIORITIES[i]] == expected, "local priority "+key)
            if i < 2:
                require(main[f"{key}/{b}/{setup}"][i] == dict(expected, issuer=info), "finite priority")
            totals.update(work=common["work"], runs=1, closures=times, actual_waits=common["conditional"],
                          different_halves=common["different_halves"], other_inverse=common["other_inverse"],
                          outside=common["outside"])
    for rows in cases.values():
        early, late = rows["first"], rows["defer"]
        d = late["work"]-early["work"]
        totals.update(comparisons=1, different_end=early["end"] != late["end"], different_work=d != 0,
                      saved_by_first=d)
        totals["max_delta"] = max(totals["max_delta"], d)
        totals["max_width"] = max(totals["max_width"], sum(map(int, key.split("/")[:2]))+11)


def main():
    core = json.loads((ROOT/"results/M46.json").read_bytes())
    token = json.loads((ROOT/"benchmarks/M46-local.json").read_bytes())
    for name, sha in (("m46", core["protocol"]), ("m46_local", token["protocol"])):
        require(sha256((ROOT/f"experiments/{name}.json").read_bytes()).hexdigest() == sha, "protocol")
    raw = load("results/M46-pulses.json.gz", core["raw_sha256"]["M46-pulses.json.gz"])
    local = load("benchmarks/M46-local.json.gz", token["raw_sha256"])
    report = core["result"]
    charts = optics_check(raw["gram_charts"], report["fringes"])
    negative = report["collision"]
    require(negative["black"] == [25, 25 ^ 3] and negative["site"] == 1
            and negative["norm_squared_plus_minus"] == {"naive": [2, 0], "flagged": [1, 1],
                                                        "two_way": [1, 1]}, "collision")
    require(set(raw["ideals"]) == set(local["small"]) and len(local["small"]) == 392,
            "small cohort")
    totals, verified, large = Counter(), Counter(), Counter()
    for name, item in raw["ideals"].items():
        key, b = name.rsplit("/", 1)
        rec = local["small"][name]
        stats = ideal_audit(key, int(b), item, rec)
        totals.update({k: v for k, v in stats.items() if k not in ("nodes", "orders")})
        verified.update({k: v for k, v in rec.items() if k != "width"})
        verified["cases"] += 1
        verified["max_width"] = max(verified["max_width"], rec["width"])
    require(verified == token["small"] and all(report["small"][k] == v for k, v in totals.items()),
            "small totals")
    require(len(local["larger"]) == 40 and len(raw["streams"]) == 80, "live cohort")
    for name, cases in local["larger"].items():
        key, b = name.rsplit("/", 1)
        validate_streams(key, int(b), cases, raw["streams"], large, 12)
    require(large == token["larger"], "live totals")
    print("M46 independent recheck", charts, "charts", dict(totals), dict(large))


if __name__ == "__main__":
    main()

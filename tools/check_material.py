"""Independent M33 channel audit using rational addresses, without stlocal."""
from collections import Counter
from fractions import Fraction
from functools import lru_cache
import gzip
from hashlib import sha256
import json
from math import lcm
from pathlib import Path

if __package__:
    from .check_twins import Explicit, equal
else:
    from check_twins import Explicit, equal

ROOT = Path(__file__).resolve().parents[1]


class Flight:
    """Follow a labeled lane. Denominator one represents a black station."""
    def __init__(self, s, t, d):
        self.s, self.t, self.d = s, t, d
        self.n = s+t+4
        self.geometry = Explicit(s, t, "mirror", 3)
        self.address = [(j, 0, bit) for j in range(self.n) for bit in (0, 1)]
        for edge in range(self.n):
            width = 2*d if edge <= s else d
            self.address.extend((edge, Fraction(j, width), bit)
                                for j in range(1, width) for bit in (0, 1))
        self.index = {point: j for j, point in enumerate(self.address)}
        self.lanes = len(self.address)

    @lru_cache(maxsize=131072)
    def step(self, point, x):
        j, offset, bit = point
        if x == 0 or x == self.s+1:
            # lo and hi are consecutive fast edges in *clockwise* order.
            if x == 0:
                lo, hi, single = self.n-2, self.n-1, 0
                near = (self.n-2, 1)
            else:
                lo, hi, single = x, x+1, self.s
                near = (x-1, x+2)
            if offset:
                if j == lo:
                    return single, offset/2, bit
                if j == hi:
                    return single, (offset+1)/2, bit
                if j == single:
                    if 2*offset == 1:
                        return hi, 0, bit
                    return (lo, 2*offset, bit) if 2*offset < 1 else (hi, 2*offset-1, bit)
                return point
            if j == hi:
                return single, Fraction(1, 2), bit
        else:
            near = ((x-1) % self.n, (x+1) % self.n)
            if offset:
                if j == x:
                    return near[0], offset, bit
                return (x, offset, bit) if j == near[0] else point
        if j == x:
            return near[bit], 0, bit
        return (x, 0, bit) if j == near[bit] else point

    def track(self, seed, events, priority=None):
        state, positions = seed, list(self.address)
        for x in events:
            options = self.geometry.options(state)
            if priority is not None:
                equal(x, (min, max)[priority](options))
            equal(x in options, True)
            state = self.geometry.edit(state, x)
            equal(self.geometry.legal(state), True)
            positions = [self.step(p, x) for p in positions]
        outputs = [self.index[p] for p in positions]
        equal(sorted(outputs), list(range(self.lanes)))
        return state, outputs

    def profile(self, name, word):
        active = set()
        for k, (j, x, _) in enumerate(self.address):
            if name == "full" or name == "fast" and (not x or j > self.s):
                active.add(k)
            if name == "mixed" and (k*(k+3)+word+5*self.s+7*self.t) % 11 < 4:
                active.add(k)
        return sum(1 << k for k in active)


def inverse(mapping):
    image = [None]*len(mapping)
    for j, v in enumerate(mapping):
        image[v] = j
    return image


def push(word, mapping):
    return sum(1 << dst for src, dst in enumerate(mapping) if word & (1 << src))


def cycles(mapping):
    seen, lengths = set(), []
    for i in range(len(mapping)):
        if i in seen:
            continue
        j, steps = i, 0
        while j not in seen:
            seen.add(j)
            steps += 1
            j = mapping[j]
        equal(i, j)
        lengths.append(steps)
    return sorted(lengths)


def verified_runs(world, row, seed, word):
    for j, route in enumerate(row["closed"]):
        end, targets = world.track(seed, route)
        equal(end, seed)
        equal(inverse(targets), row["map"])
        for key, sample in row["named"].items():
            data = world.profile(key, word)
            expected = push(data, targets)
            result = sample["runs"][j]
            equal(data, sample["input"])
            equal(expected, sample["output"])
            equal(expected, result["payload"])
            equal(result["status"], "ok")
            equal(result["restored"], True)
            equal(result["counts"], [route.count(x) for x in range(world.n)])
            if j == 0 and key == "fast":
                narrow = sample["narrow"]
                first = next(i for i, x in enumerate(route) if x in world.geometry.centers)
                equal([narrow["status"], narrow["events"], narrow["rejected"]],
                      ["capacity", first, route[first]])
                before, partial = world.track(seed, route[:first])
                equal(narrow["state"], world.geometry.code(before))
                equal(narrow["payload"], push(data, partial))
        if "basis" in row:
            equal(targets, row["basis"]["outputs"])
    lengths = cycles(targets)
    equal(lengths, row["cycles"])
    equal(lcm(*lengths), row["order"])
    first = next(([k, j] for k, j in enumerate(targets) if k < 2*world.n <= j), None)
    equal(row["hidden"], first)
    return targets


def verified_free(world, row, seed, word, targets):
    for j, route in enumerate(row["free"]):
        start, entry = world.track(seed, route["prefix"], j)
        end, loop = world.track(start, route["events"], j)
        equal(end, start)
        equal(inverse(entry), route["entry"])
        equal(inverse(loop), route["loop"])
        equal([entry[targets[i]] for i in range(world.lanes)], [loop[k] for k in entry])
        if "long" not in row:
            continue
        run = row["long"][j]
        equal(run["order"], row["order"])
        equal(run["trial"]["status"], "ok")
        equal(len(run["periods"]), row["order"])
        equal(run["entry"]["state"], world.geometry.code(start))
        x = original = push(world.profile("mixed", word), entry)
        equal(original, run["entry"]["payload"])
        for k, frame in enumerate(run["periods"], 1):
            x = push(x, loop)
            equal(x, frame["payload"])
            equal(x == original, frame["same_material"])
            equal(frame["tag_advance"], [k, k])
            equal(frame["same_tagged"], False)
        equal(x, original)
        equal(run["trial"]["payload"], x)
        equal(run["trial"]["events"], len(route["prefix"])+row["order"]*len(route["events"]))


def audit(cfg, result, data):
    panel = cfg["geometry"]
    stats, seen = Counter(), set()
    for s, t in panel["arcs"]:
        for d in panel["D"]:
            world = Flight(s, t, d)
            for w in range(1 << (s+t-2)):
                key = f"{s}/{t}/{w}/{d}"
                seen.add(key)
                row = data[key]
                equal(len(row["closed"]), 2)
                equal(len(row["free"]), 2)
                equal(set(row["named"]), set(cfg["named"]["profiles"]))
                equal("basis" in row, d == 1 or s == t == 2)
                equal("long" in row, [s, t] in cfg["named"]["long"]["arcs"] and
                      w in (0, (1 << (s+t-2))-1))
                start = world.geometry.seed(w)
                targets = verified_runs(world, row, start, w)
                verified_free(world, row, start, w, targets)
                stats.update(entries=1, projected_lanes=world.lanes,
                             long_runs=len(row.get("long", [])),
                             basis_inputs=world.lanes if "basis" in row else 0,
                             hidden=int(row["hidden"] is not None))
    equal(set(data), seen)
    for key, value in stats.items():
        equal(value, result["counts"][key])
    return dict(stats)


def main():
    cfg = (ROOT/"experiments/m33.json").read_bytes()
    results = json.loads((ROOT/"results/M33.json").read_bytes())
    name = "M33-material.json.gz"
    raw = gzip.decompress((ROOT/"results"/name).read_bytes())
    equal(sha256(cfg).hexdigest(), results["protocol"])
    equal(sha256(raw).hexdigest(), results["raw_sha256"][name])
    print(audit(json.loads(cfg), results["result"], json.loads(raw)))


if __name__ == "__main__":
    main()

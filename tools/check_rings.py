"""Independent M30 audit using local inequalities and rational gray coordinates.

Standard library only. Does not import the graph implementation, its gray
grid codec, the analytic envelope, or the experimental harness.
"""
from collections import Counter
from fractions import Fraction
import gzip
from hashlib import sha256
from itertools import product
import json
from math import gcd
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HALF = Fraction(1, 2)


def equal(x, y):
    if x != y:
        raise ValueError(f"M30 audit disagreement: {str(x)[:120]} vs {str(y)[:120]}")


def inputs():
    summary = json.loads((ROOT/"results/M30.json").read_bytes())
    cfg = (ROOT/"experiments/m30.json").read_bytes()
    equal(summary["protocol"], sha256(cfg).hexdigest())
    name = "M30-rings.json.gz"
    data = gzip.decompress((ROOT/"results"/name).read_bytes())
    equal(sha256(data).hexdigest(), summary["raw_sha256"][name])
    return json.loads(cfg), summary["result"], json.loads(data)


def least(r, word, b, h):
    """Repeated local constraint relaxation, initialized only at the endpoints."""
    size = 2*r-2
    values = [b]+[0]*(size-1)+[b+h]
    for _ in range(size+2):
        previous = values.copy()
        for j in range(size):
            tail, head = (j+1, j) if word & (1 << j) else (j, j+1)
            values[tail] = max(values[tail], previous[head])
            values[head] = max(values[head], previous[tail]-1)
        if values[0] > b or values[-1] > b+h:
            return None
        if values == previous:
            counters = Counter({0: b, -1: b})
            for i, n in enumerate(values, 1):
                counters[i if i <= r else i-(2*r+1)] = n
            return +counters
    raise ValueError("local constraints did not settle")


def line(bits):
    return {Fraction(i, len(bits)+1): value for i, value in enumerate(bits, 1) if value}


def redistribute(left, middle, right, single):
    """Treat gray particles as nonzero measures at dyadic interior coordinates."""
    merged = {x/2: v for x, v in left.items()}
    merged.update({(x+1)/2: v for x, v in right.items()})
    if middle:
        merged[HALF] = middle
    a = {2*x: v for x, v in single.items() if x < HALF}
    b = {2*x-1: v for x, v in single.items() if x > HALF}
    return a, single.get(HALF, 0), b, merged


class State:
    def __init__(self, r, word, gray, center, legacy=False):
        self.r = r
        self.b = [-1]+[1-2*((word >> x) & 1) for x in range(2*r-2)]+[1, 1]
        self.particles = [0]*len(self.b)
        for x in range(-r, r+1):
            if legacy:
                self.particles[x] = center if x == 0 else int(x in (-3, -5))
            elif center is not None:
                self.particles[x] = center if x == 0 else (x*x+3*x+1) % 4
        self.gray = [{} for _ in self.b]
        self.gray[1] = line(gray)
        self.d = 0

    def key(self):
        return self.b, self.particles, self.gray, self.d

    def copy(self):
        result = object.__new__(State)
        result.r, result.d = self.r, self.d
        result.b, result.particles, result.gray = self.b.copy(), self.particles.copy(), self.gray.copy()
        return result

    def population(self):
        return (sum(x.bit_count() for x in self.particles)
                + sum(v.bit_count() for row in self.gray for v in row.values()))

    def step(self, x, limit):
        if abs(x) > self.r:
            raise ValueError("outside domain")
        equal([self.b[x-1], self.b[x]], [-1, 1])
        if self.d and x in (-2, -1, 0):
            equal(self.d, 1 if x == -2 else -1)
            self.d = -self.d
        u, v = x-1, (x+1) % len(self.b)
        colors = self.particles
        if x == 0 and self.d:
            u = -2
            equal(self.b[u], -1)
            self.b[u] = 1
            values = redistribute(self.gray[u], colors[-1], self.gray[-1], self.gray[0])
            if any(t.denominator > limit for row in (values[0], values[2], values[3]) for t in row):
                return "capacity"
            self.gray[u], colors[-1], self.gray[-1], self.gray[0] = values
        else:
            self.gray[u], self.gray[x] = self.gray[x], self.gray[u]
        # Two independent two-lane exchanges.
        left, middle, right = colors[u], colors[x], colors[v]
        colors[u] = (left & 2)+(middle & 1)
        colors[v] = (right & 1)+(middle & 2)
        colors[x] = (left & 1)+(right & 2)
        self.b[x-1], self.b[x] = 1, -1
        if (abs(sum(self.b)) == len(self.b) or self.d and
                (self.b[-2] == self.b[-1] == -self.d or all(v == self.d for v in self.b[:-2]))):
            return "cycle"
        return "ok"

    def play(self, order, status, rejected, limit):
        state = self.copy()
        for x in order:
            equal(state.step(x, limit), "ok")
        equal(self.population(), state.population())
        if status == "ok":
            equal([order.count(0), order[-1]], [1, 0])
            equal([state.b[-2], state.b[-1], state.b[0], state.d], [1, 1, -1, self.d])
            equal(rejected, None)
        else:
            equal(order.count(0), 0)
            equal(state.copy().step(rejected, limit), status)
        return state

    def word(self):
        return sum(1 << i for i, sign in enumerate(self.b[1:-2]) if sign == -1)


def audit(row, outcome, length, legacy=False):
    r, word = row["r"], row["word"]
    state = State(r, word, row.get("gray", []), row.get("m"), legacy)
    equal(state.word(), word)
    equal(outcome["restored"], [True, True])
    observed, h = Counter(), 0
    expected_status = "complete"
    limit = outcome["limit"]
    for b, turn in enumerate(outcome["returns"], 1):
        before = state.d
        state.d = row["targets"][b-1] if "targets" in row else before ^ (state.particles[0] & 1)
        equal([state.d, state.d ^ before], [turn["on"], turn["signal"]])
        h += state.d
        predicted = least(r, word, b, h)
        equal(predicted is not None, turn["predict_available"])
        left = state.play(turn["order"], turn["status"], turn["rejected"][0], limit)
        right = state.play(turn["alternate"], turn["other"], turn["rejected"][1], limit)
        equal(left.word(), turn["word"])
        equal(turn["status"], turn["other"])
        if turn["status"] != "ok":
            expected_status = turn["status"]
            equal(len(outcome["returns"]), b)
            if expected_status == "capacity":
                equal(turn["exact"], None)
            else:
                equal(predicted, None)
            break
        equal(left.key(), right.key())
        observed.update(turn["order"])
        equal(Counter(turn["order"]), Counter(turn["alternate"]))
        equal(observed, predicted)
        equal(turn["exact"], True)
        equal(left.word().bit_count()+h, word.bit_count())
        state = left
    else:
        equal(len(outcome["returns"]), length)
    equal(outcome["status"], expected_status)
    equal(outcome["matched"], expected_status != "capacity")
    equal(outcome["counter_bits"], 8*(2*r+1)*len(outcome["returns"]))


def panel_keys(cfg, panel):
    for r in cfg["radii"]:
        n = 2*r-2
        if panel == "exhaustive":
            for word, switches in product(range(2**n), product(range(2), repeat=3)):
                yield (r, word, switches)
        elif panel == "horizon":
            step = min(i for i in range(3, n+3, 2) if gcd(i, n) == 1)
            values = set()
            for m, stride in product((0, 1, 2, n//2, n-1, n), (1, -1, step)):
                start = n-1 if stride < 0 else 0
                values.add(sum(2**((start+stride*j) % n) for j in range(m)))
            for word in values:
                m = word.bit_count()
                yield r, word, (1,)*(1+m)
                yield r, word, (0, 1)*m+(0, 0, 1)
        else:
            values = {0, 2**n-1, (4**(n//2)-1)//3, 2**(n//2)-1,
                      sum(2**i for i in range(n) if i*(3+i) % 7 in (0, 1, 6))}
            for word, m, gray in product(values, range(4), ((), (0, 2, 2))):
                yield r, word, m, gray


def retrospective(rows):
    source = json.loads(gzip.decompress((ROOT/"results/M29-scales.json.gz").read_bytes()))
    counts = Counter()
    for j, (old, item) in enumerate(zip(source["pressure"], rows, strict=True)):
        k, r, u = old["k"], old["radius"], old["m"]
        v = u ^ old["signal"]
        word = 0
        for idx in range(1, 2*r-1):
            x = idx if idx <= r else idx-(2*r+1)
            sign = old["seam"] if x == r else (x % 2 == (1 if x > 0 else 0))
            if not sign:
                word |= 1 << (idx-1)
        equal([j, word, True], [item["row"], item["word"], item["ok"]])
        one = least(r, word, k, u*k)
        total = least(r, word, 2*k, (u+v)*k)
        equal(item["phase"], "entrance" if one is None else "continuation" if total is None else "feasible")
        if "first" in old:
            a = Counter(source["trajectories"][old["first"]]["forward"])
            equal(one, a)
        if "second" in old:
            equal(total, a+Counter(source["trajectories"][old["second"]]["forward"]))
        elif "at_32" in item:
            seed = {"r": r, "word": word, "m": u, "gray": old["gray"], "targets": [u]*k+[v]*k}
            audit(seed, item["at_32"], 2*k, legacy=True)
        else:
            equal(old["status"], item["phase"])
        counts[item["category"]] += 1
    return counts


def verify(cfg, summary, data):
    retro = retrospective(data["retrospective"])
    equal(dict(retro), summary["retrospective"]["groups"])
    print("retrospective", dict(retro))
    for panel in ("exhaustive", "horizon", "matter"):
        expected = set(panel_keys(cfg["panels"][panel], panel))
        stages = Counter()
        counts = Counter()
        accepted, expanded = 0, 0
        for row in data[panel]:
            key = row["r"], row["word"]
            if panel == "matter":
                key += row["m"], tuple(row["gray"])
                n = cfg["panels"][panel]["returns"]
            else:
                key += (tuple(row["targets"]),)
                n = len(row["targets"])
            expected.remove(key)
            outcome = row["measured"]
            audit(row, outcome, n)
            stages[outcome["status"]] += 1
            counts["events"] += sum(len(t["order"]) for t in outcome["returns"] if t["status"] == "ok")
            counts["completed"] += sum(t["status"] == "ok" for t in outcome["returns"])
            accepted += outcome["matched"]
            if outcome["status"] == "capacity":
                audit(row, row["expanded"], n)
                expanded += row["expanded"]["matched"]
        equal(len(expected), 0)
        s = summary[panel]
        equal((accepted, expanded, dict(stages)), (s["matched"], s["expanded_matched"], s["outcomes"]))
        for k, value in counts.items():
            equal(s["comparisons"][k], value)
        print(panel, dict(stages), dict(counts), expanded, "successful retries")


if __name__ == "__main__":
    verify(*inputs())

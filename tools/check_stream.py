"""Standalone M59 reader. Reconstruct whole cuts algebraically from event counts.

Uses only standard Python and delivered files. No stlocal imports, orientation
tables, transition code, stored step stack or clock as a transition input.
"""
from collections import Counter
from itertools import product
from hashlib import sha256
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def require(condition, field):
    if not condition:
        raise ValueError(f"M59 independent check failed at {field}")


class Coordinates:
    def __init__(self, s, t, word, bits, queues=(0, 0), enabled=True):
        self.s, self.t, self.n = s, t, s+t+4
        self.path = list(range(s+1))+list(range(s+3, self.n-2))
        pol = [int(x) for x in f"{word:0{s+t-2}b}"[::-1]]
        self.origin = [1]+pol[:s-1]+[0]+pol[s-1:]
        self.end = ((self.n-2, self.n-1, 0), (s+3, s+2, s+1))
        # Read the fast rim in each direction, including its two delay lines.
        towards = [j for j in range(t-1) if self.origin[s+1+j]]
        away = [j for j in range(t-1) if j not in towards]
        top = "".join(bits[j] for j in reversed(towards))+f"{queues[1]:03b}"
        bottom = "".join(bits[j] for j in away)+f"{queues[0]:03b}"
        self.rings = [top+bottom, bottom+top]
        self.length = len(top+bottom)
        self.count = self.length-((top+bottom+top[0]).count("01") if enabled else 0)
        self.totals = [self.length if s+3 <= j <= self.n-2 else self.count for j in range(self.n)]
        self.lists, self.internal = [], []
        for (f, w, c), stream in zip(self.end, self.rings, strict=True):
            order, inside = [], []
            cursor = 0
            while cursor < self.length:
                attach = enabled and stream[cursor-1]+stream[cursor] == "01"
                if attach:
                    order.extend([f, w, f, c])
                    inside.extend([(0, -1), (2, 1), (1, 0), (3, 1)])
                else:
                    order.extend([f, w, c])
                    inside.extend([(0, -1), (2, -1), (1, -1)])
                cursor += 1+attach
            require(cursor == self.length and order.count(c) == self.count, "unclosed arc")
            self.lists.append(order)
            self.internal.append(inside)

    def polarity(self, k):
        return [p+k[j]-k[j+1] for p, j in zip(self.origin, self.path, strict=True)]

    def ready(self, k, reverse=False):
        # Every rim edge excludes one of the two stations. Only the
        # indicated letter on each triangle may participate.
        allowed = set(range(self.n))
        for j, p in zip(self.path, self.origin, strict=True):
            b = p+k[j]-k[j+1]
            allowed.discard(j+(b if reverse else 1-b))
        for chamber, order in zip(self.end, self.lists, strict=True):
            f, w, c = chamber
            index = (k[f]+k[w]+k[c]-reverse) % len(order)
            for x in chamber:
                if x != order[index]:
                    allowed.discard(x)
        return allowed

    def decode(self, k):
        """Directions from differences, matter from a single rotated circular string."""
        s, n = self.s, self.n
        pol = self.polarity(k)
        require(all(x in (0, 1) for x in pol), "polarity")
        black = sum(v << j for v, j in zip(pol, self.path, strict=True))
        chords, hands = [], 0
        for side, ((f, w, c), phases) in enumerate(zip(self.end, self.internal, strict=True)):
            code, ch = phases[(k[f]+k[w]+k[c]) % len(phases)]
            if side:
                black |= (3-code) << (s+1)
            else:
                black |= (code >> 1) << (n-2) | (code & 1) << (n-1)
            chords.append(ch)
            hands |= (k[f] % 4 + 4*(k[c] % 4)) << (4*side)
        f = k[n-2] % self.length
        w = self.rings[0][f:]+self.rings[0][:f]
        fast = pol[s+1:]
        d = sum(fast)
        a, b = w[-3:], w[d:d+3]
        z = k[s+3] % self.length
        require(w[d+3:]+w[:d+3] == self.rings[1][z:]+self.rings[1][:z], "rotated B")
        first, last = iter(w[:d][::-1]), iter(w[d+3:-3])
        tape = "".join(next(first if p else last) for p in fast)
        return (black, tuple(chords), (int(a, 2), int(b, 2)), int(tape[::-1], 2), hands)

    def follow(self, high, visits):
        choose = max if high else min
        k, path, reads, peak = [0]*self.n, [], [], 0
        limit = sum(self.totals) if visits is None else self.n*(2*visits+3*self.n)
        while len(path) < limit:
            available = self.ready(k)
            if visits is None:
                available = {x for x in available if k[x] < self.totals[x]}
            peak = max(peak, len(available))
            x = choose(available)
            k[x] += 1
            path.append(x)
            if x == 0 and visits is not None:
                f = k[self.n-2]
                q = self.decode(k)[2][0]
                old = reads[-1][1] if reads else 0
                reads.append([len(path), f, f % 4, k[0] % 4, f-old-1, q])
                if k[0] == visits:
                    break
        if visits is None:
            require(k == self.totals and self.decode(k)[:-1] == self.decode([0]*self.n)[:-1],
                    "failed full turn")
            return peak
        require(k[0] == visits, "stalled")
        left, undo = k.copy(), []
        for _ in path:
            x = (min if high else max)(j for j in self.ready(left, True) if left[j])
            left[x] -= 1
            undo.append(x)
        return dict(events=len(path), counts=k, stop=self.decode(k), read=reads, path=path,
                    undo=undo, inverse_reorders=undo != path[::-1])


def roots(s, t, delayed):
    queues = list(product((0, 2, 3, 4, 6, 7), repeat=2)) if delayed else [(0, 0)]
    for w, data, q in product(range(1 << (s+t-2)), range(1 << (t-1)), queues):
        bits = format(data, f"0{t-1}b")
        yield (w, bits, q), Coordinates(s, t, w, bits, q)


def components(s, t, entries):
    """Cover unbounded histories once per decoded cut, ignoring hand translations."""
    known = set()
    degrees = [Counter(), Counter()]
    mass, active = Counter(), [0, 0, 0]
    for row, ((word, bits, q), model) in zip(entries["runs"], roots(s, t, True), strict=True):
        runs = [model.follow(high, model.count) for high in (False, True)]
        require(row == [word, bits, *q, model.count, *(r["events"] for r in runs),
                        *(r["inverse_reorders"] for r in runs)], "small free stop")
        pending = [[0]*model.n]
        while pending:
            k = pending.pop()
            core = model.decode(k)[:-1]
            if core in known:
                continue
            known.add(core)
            mass[sum(x.bit_count() for x in (*core[2], core[3]))] += 1
            active[sum(v >= 0 for v in core[1])] += 1
            for rev in (False, True):
                legal = model.ready(k, rev)
                require(legal, "empty frontier")
                degrees[rev][len(legal)] += 1
                for x in legal:
                    dst = k.copy()
                    dst[x] += -1 if rev else 1
                    pending.append(dst)
    audit = entries["audit"]
    require(len(known) == audit["cuts"] and active == audit["active"] and
            list(map(list, sorted(mass.items()))) == audit["mass"], "unique cuts")
    for rev, hist in enumerate(degrees):
        require(list(map(list, sorted(hist.items()))) == audit["choices"][rev], "choice histogram")
        require(sum(k*v for k, v in hist.items()) == audit["edges"][rev], "edge count")
        require(sum(k*(k-1)*v//2 for k, v in hist.items()) == audit["squares"][rev], "squares")
    return len(known)

def example(entry, enabled=True, count=None):
    model = Coordinates(entry["s"], entry["t"], entry["word"], entry["cells"], enabled=enabled)
    require(entry["quotas"] == model.totals and entry["inputs"] == model.rings, "period")
    for high, run in enumerate(entry["runs"]):
        expected = model.follow(high, count or 3*model.count+1)
        if count is None:
            del expected["path"], expected["undo"]
        require(json.loads(json.dumps(expected)) == run, "stop, hands or opposite order")


def audit():
    head = json.loads((ROOT/"results/M59.json").read_bytes())
    path = "M59-streams.json.gz"
    material = gzip.decompress((ROOT/"results"/path).read_bytes())
    require(sha256(material).hexdigest() == head["raw_sha256"][path], "archive digest")
    data = json.loads(material)
    cfg = json.loads((ROOT/"experiments/m59.json").read_bytes())
    summary = head["result"]
    cuts = sum(components(s, t, data["closure"][f"{s}/{t}"]) for s, t in cfg["closure_sizes"])
    require(cuts == summary["closure"]["cuts"], "closure census")
    total = 0
    for s, t in product(cfg["cycle_sizes"], repeat=2):
        record = data["turns"][f"{s}/{t}"]
        counts = Counter()
        for row, ((w, b, _), model) in zip(record["rows"], roots(s, t, False), strict=True):
            m = model.length-model.count
            counts[b.count("1"), m] += 1
            require(row == [w, b, m, model.follow(False, None)], "period or frontier")
            total += 1
        require([[i, j, n] for (i, j), n in sorted(counts.items())] == record["by_mass"], "density")
    require(total == summary["returns"], "turn census")
    for item in data["larger"]:
        example(item)
    for key, cases in data["comparisons"].items():
        for b, case in cases.items():
            example(case, key == "rise", cfg["witness"]["closures"])
            final = case["runs"][0]["read"][-1]
            require(final[1] == summary["witnesses"][key][b]["fast"], "comparison")
    print(f"M59 independent coordinates OK. {cuts} cuts, {total} turns, "
          f"{len(data['larger'])} stress pairs, both orders of all local hand examples.")


if __name__ == "__main__":
    audit()

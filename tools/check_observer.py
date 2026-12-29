"""M61 independent reader. Only stdlib. No call to a site action, guard or pulse.

One description uses relative occurrence heights for the permissions.
Another uses a rotating circular string and two Gaussian-integer columns
for amplitudes. Both ignore the recorded event order when predicting a read.
"""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import gzip
import json
from math import gcd
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def need(ok, where):
    if not ok:
        raise ValueError(f"M61 check failed at {where}")


def reads(t, pos, n):
    if pos == "absent":
        return []
    if pos == "dense":
        return list(range(1, n+1))
    line = [i == pos for i in range(t+5)]
    return [j for j in range(1, (t+5)*n+1) if line[(t-2+j) % (t+5)]]


class Counts:
    def __init__(self, s, t, word):
        n = s+t+4
        m, self.o, self.e = taps = n, n+1, n+2
        self.size = n+3
        links = [(1, 0), (s, s+1)]
        links += [(i+1, i) if word >> (i-1) & 1 else (i, i+1) for i in range(1, s)]
        links += [(i, i+1) for i in range(s+3, n-2)]
        for clique in ((n-2, n-1, 0), (s+3, s+2, s+1), taps):
            links.extend(combinations(clique, 2))
        links.append((n-4, m))
        links.extend((i, j) for i in (n-3, n-2) for j in taps)
        self.links = links
        self.touch = [[] for _ in range(self.size)]
        for x, y in links:
            self.touch[x].append((y, 0))
            self.touch[y].append((x, 1))

    def can(self, h, x, back=False):
        for j, sign in self.touch[x]:
            if h[j]-h[x] != sign-back:
                return False
        return True

    def closure(self):
        root = (0,)*self.size
        pending, seen, before = [root], {root}, []
        hist = [Counter(), Counter()]
        while pending:
            h = pending.pop()
            if self.can(h, self.o):
                before.append(h)
            for back in (False, True):
                choices = [x for x in range(self.size) if self.can(h, x, back)]
                need(choices, "deadlock")
                hist[back][len(choices)] += 1
                for x in choices:
                    child = list(h)
                    child[x] += -1 if back else 1
                    z = tuple(v-child[self.o] for v in child)
                    if z not in seen:
                        seen.add(z)
                        pending.append(z)
        limits = []
        for j in range(9, 55, 9):
            attainable = [sum(h)+(j-1)*self.size+1 for h in before if min(h)+j >= 1]
            limits.append([min(attainable), max(attainable)])
        return dict(states=len(seen), degrees=[list(map(list, sorted(v.items()))) for v in hist],
                    edges=[sum(n*v for n, v in h.items()) for h in hist],
                    squares=[sum(n*(n-1)*v//2 for n, v in h.items()) for h in hist],
                    links=len(self.links), maximum_degree=max(map(len, self.touch))), limits

    def projection(self, fires, n, high):
        # Free trajectory and retraction from its endpoint counts.
        h, work, order, undo = [0]*self.size, [], [], []
        finish, target = (self.e, fires[-1]) if fires else (self.o, n)
        priority = list(range(self.size))
        if high:
            priority.reverse()
        while h[finish] < target:
            x = next(i for i in priority if self.can(h, i))
            h[x] += 1
            order.append(x)
            if x == self.o and h[x] in fires:
                work.append(len(order))
        left = h.copy()
        for _ in order:
            x = next(i for i in reversed(priority) if left[i] and self.can(left, i, True))
            left[x] -= 1
            undo.append(x)
        return dict(stop=h, work=work, reordered=order[::-1] != undo, path=order, undo=undo)

    def check_cut(self, cut):
        h, work = [0]*self.size, []
        for pos, x in enumerate(cut["order"], 1):
            need(self.can(h, x), "extreme order")
            h[x] += 1
            if x == self.o and h[x] % 9 == 0:
                work.append(pos)
        need(h == cut["counts"] and work == cut["work"] and cut["order"][-1] == self.o,
             "extreme stop")


def readout(packet, t, cap, scale):
    bins = defaultdict(lambda: [0, 0])
    for (word, k, reg), (z, radical) in packet.items():
        v = (int(word[t-2]) << cap)+reg
        # Inputs small enough for exact Gaussian integer arithmetic in doubles.
        for value in (z, radical):
            need(abs(value.real)+abs(value.imag) < 2**23, "exact coordinate range")
        bins[v][0] += int((z*z.conjugate()+2*radical*radical.conjugate()).real)
        bins[v][1] += int((2*z*radical.conjugate()).real)
    need(sum(v[0] for v in bins.values()) == scale and
         not sum(v[1] for v in bins.values()), "packet norm")
    common = gcd(scale, *(q for pair in bins.values() for q in pair))
    return [scale//common, [[i, p//common, q//common]
                            for i, (p, q) in sorted(bins.items()) if p or q]]


def reduction(entry, times):
    """Canonical cut after a sweep. Rotate the word and update only the rising edge."""
    t, cap, hand = entry["layout"][1], entry["capacity"], entry["hand"]
    basis = range(4) if hand == "z" else [int(hand[1])]
    packet = {(entry["prefix"]+end+"000000", k, 0): (1j**(lane*entry["source"]), 0j)
              for lane, end in enumerate(("10", "01")) for k in basis}
    unit, result = len(packet), []
    for j in range(1, max(times, default=0)+1):
        new = defaultdict(lambda: [0j, 0j])
        for (line, k, reg), (a, b) in packet.items():
            phase = 1 if line[-4:-2] == "01" else 1j**k
            word = line[1:]+line[0]
            if j not in times:
                new[word, k, reg] = [a*phase, b*phase]
                continue
            ports = word[t-3:t-1]
            outcomes = ("10", "01") if ports in ("10", "01") else (ports,)
            for out in outcomes:
                if len(outcomes) == 1:
                    u, v = 2*b, a
                elif ports == out == "01":
                    u, v = -a, -b
                else:
                    u, v = a, b
                y = word[:t-3]+out+word[t-1:]
                r = 0 if not cap else ((2*reg) % (1 << cap)) + ((reg >> (cap-1)) ^ int(out[-1]))
                row = new[y, k, r]
                row[0] += phase*u
                row[1] += phase*v
        packet = {key: value for key, value in new.items() if any(value)}
        if j in times:
            unit *= 2
            result.append(readout(packet, t, cap, unit))
    return result

def audit():
    root = json.loads((ROOT/"results/M61.json").read_bytes())
    fn = "M61-observer.json.gz"
    raw = gzip.decompress((ROOT/"results"/fn).read_bytes())
    need(sha256(raw).hexdigest() == root["raw_sha256"][fn], "digest")
    book = json.loads(raw)
    shape = Counts(3, 4, 0)
    report, limits = shape.closure()
    need(report == root["result"]["audit"] and limits == root["result"]["work"], "orientation bounds")
    for i, pair in enumerate(book["extremes"]):
        for side, cut in enumerate(pair):
            shape.check_cut(cut)
            need(len(cut["order"]) == limits[i][side], "not sharp")
    schedules = {}
    cases = count = 0
    for key, group in book["tables"].items():
        for entry in group:
            s, t, w = entry["layout"]
            p, cap = entry["position"], entry["capacity"]
            n = 54 if p == "absent" else 18 if p == "dense" else 6
            times = reads(t, p, n)
            need(entry["fires"] == times and entry["active"] == [len(times)]*3, "activation")
            need(entry["cost"] == [(2+int(cap > 0))*len(times), max(cap-1, 0)*len(times)], "cost")
            for high, run in enumerate(entry["runs"]):
                address = s, t, w, p, high
                if address not in schedules:
                    schedules[address] = Counts(s, t, w).projection(times, n, high)
                expected = schedules[address]
                need(set(run) >= {"work", "stop", "reordered"} and
                     all(expected[name] == value for name, value in run.items()), "schedule")
            need(reduction(entry, times) == entry["joint"], (key, cases))
            cases += 1
            count += len(times)
    need(cases == 424 and count == 2592, "inventory")
    print(f"M61 independently reconstructed {cases} pairs, {count} joint reads and 12 sharp cuts.")


if __name__ == "__main__":
    audit()

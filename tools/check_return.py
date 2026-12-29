"""Read M60 without importing its simulation, pulse compiler or amplitude code.

Only Python's standard library and the independent M59 count coordinates are used.
"""
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path

if __package__:
    from .check_stream import Coordinates
else:
    from check_stream import Coordinates

ROOT = Path(__file__).resolve().parents[1]


def require(ok, message):
    if not ok:
        raise ValueError(f"M60 independent reader: {message}")


def load(path, digest):
    raw = gzip.decompress((ROOT/path).read_bytes())
    require(sha256(raw).hexdigest() == digest, path)
    return json.loads(raw)


class Word(Coordinates):
    """The address of a possible previous or next event, from its counts alone."""
    def __init__(self, s, t, word, bits):
        super().__init__(s, t, word, bits)
        self.neighbours = [[] for _ in self.totals]
        for j, p in zip(self.path, self.origin, strict=True):
            self.neighbours[j].append((j, p, 0))
            self.neighbours[j+1].append((j, p, 1))
        self.chambers = {}
        for triangle, letters in zip(self.end, self.lists, strict=True):
            for site in triangle:
                self.chambers[site] = (*triangle, letters)
        self.rises = [[i+1 for i, b in enumerate(w) if b == "1" and w[i-1] == "0"]
                      for w in self.rings]

    def sign(self, k, x):
        possible = 3
        if x in self.chambers:
            f, w, c, letters = self.chambers[x]
            i = (k[f]+k[w]+k[c]) % len(letters)
            possible = int(letters[i] == x)+2*int(letters[i-1] == x)
        for j, p, expected in self.neighbours[x]:
            possible &= 1 if p+k[j]-k[j+1] == expected else 2
        if possible == 3:
            raise ArithmeticError("ambiguous owner")
        return (0, 1, -1)[possible]

    def check_order(self, sites, arm, frozen):
        counts, signs = [0]*self.n, []
        for x in sites:
            d = self.sign(counts, x)
            require(d >= 0, "unintended inverse")
            counts[x] += d
            signs.append(d)
        require(counts == self.totals == arm["counts"] and signs == arm["signs"], "visits")
        require(self.rises == arm["openings"], "attachments")
        state = self.decode(counts)
        require(state[:-1] == self.decode([0]*self.n)[:-1], "material return")
        require((state[-1] & (243 if frozen else 255)) == arm["hand_delta"], "hand shift")
        for x, d in zip(reversed(sites), reversed(signs), strict=True):
            require(self.sign(counts, x) == -d, "wrong inverse")
            counts[x] -= d

    def alignment(self, sites):
        counts = [0]*self.n
        gap = issued = active = 0
        history = [0]*self.origin[:self.s+1].count(0)
        for i in range(self.length):
            for x in sites:
                issued += 1
                d = self.sign(counts, x)
                if d < 0:
                    return ["reverse", issued, x, active, gap]
                counts[x] += d
                active += d
            history = history[1:]+[int(i+1 in self.rises[1])]
            sent = iter(history)
            route = [1 if x else next(sent) for x in self.origin[:self.s+1]]
            if route != self.polarity(counts)[:self.s+1]:
                gap = gap or i+1
        if counts != self.totals:
            return ["end", issued, -1, active, gap]
        require(self.decode(counts)[:-1] == self.decode([0]*self.n)[:-1], "full turn")
        return ["return", issued, -1, active, gap]


def probabilities(normal, blind, phase, preparation, name):
    """Independent inner product, with a separate vector for each of the two paths."""
    blocked = name == "blind" or name.startswith("blind_")
    mode = name.removeprefix("blind_")
    device = blind if blocked else normal
    ticks = [0, 0] if mode == "clock" else [m.count for m in device]
    k = 0 if preparation == "z" else int(preparation[1:])
    # Prepare a shift eigenvector or a localized column, on A.C only.
    v = [int(j == 0) if preparation == "z" else (1, -1j, -1, 1j)[(k*j) % 4]
         for j in range(4)]
    cross = sum(complex(v[(j-ticks[0]) % 4]).conjugate()*v[(j-ticks[1]) % 4]
                for j in range(4))
    signal = (cross*(1j**phase)).real/sum(abs(z)**2 for z in v)
    left = 1 if mode in ("mixed", "tag", "mixer") else 1+signal
    require(left in (0, 1, 2), "unexpected visibility")
    p = (int(left), 2-int(left))
    read = [sum(w for w, m in zip(p, normal) if m.count % 4 == j) for j in range(4)]
    opens = [[sum(w for w, m in zip(p, normal) if i in m.rises[side])
              for i in range(1, normal[0].length+1)] for side in (0, 1)]
    return dict(left=p[0], read=read, openings=opens)


def inspect(entry, s, word):
    configurations = {}
    for name, physical in entry["devices"].items():
        script = physical["program"]
        hidden = name.startswith("blind")
        addresses = []
        for step in script["actions"]:
            if step[0] == "act":
                require(step[2] == -1, "unexpected coherent control")
                addresses.append(step[1])
        outer = [["hide", s+5]] if hidden else []
        require(script["actions"] == outer+[["act", x, -1] for x in addresses]+outer, "script")
        require(script["rail_cells"] == 9*hidden and script["access_cells"] == 0, "channels")
        if "searches" in entry:
            search = entry["searches"][script["kind"]]
            require(addresses == search["sites"] and search["status"] == "found", "compiler")
        else:
            require(addresses == [6, 7, 8, 9, 10, 5, 1, 2, 3, 0, 4]*9, "common sweep")
        entries = []
        for arm, b in zip(physical["arms"], ("110", "101"), strict=True):
            driven = b[:2]+"0" if hidden else b
            require(arm["original"] == b and arm["active"] == driven, "input encoding")
            model = Word(s, 4, word, driven)
            model.check_order(addresses, arm, name.endswith("clock"))
            entries.append(model)
        configurations[name] = entries
        different = [i+1 for i, (a, b) in enumerate(zip(*(v["signs"] for v in physical["arms"]),
                                                        strict=True)) if a != b]
        require(different == physical["different_actions"], "idle positions")
    effects = Counter()
    require(len(entry["experiments"]) == 20, "missing preparations")
    for prep, modes in entry["experiments"].items():
        hand, r = prep.split("/")
        require(len(modes) == 12, "missing controls")
        for mode, outcome in modes.items():
            require(outcome == probabilities(configurations["normal"], configurations["blind"],
                                             int(r), hand, mode), (word, prep, mode))
        for key in ("left", "read", "openings"):
            effects[key] += modes["normal"][key] != modes["blind"][key]
        effects["paired"] += 1
        effects["runs"] += len(modes)
        for mode in ("clock", "tag"):
            effects[mode] += modes["normal"] != modes[mode]
    return effects


def audit():
    root = json.loads((ROOT/"results/M60.json").read_bytes())
    base = load("results/M60-common.json.gz", root["raw_sha256"]["M60-common.json.gz"])
    totals = Counter()
    for word in range(16):
        totals.update(inspect(base[str(word)], 2, word))
    require(dict(totals) == root["result"]["effects"], "effect summary")
    report = json.loads((ROOT/"benchmarks/M60-align.json").read_bytes())
    aux = load("benchmarks/M60-align.json.gz", report["sha256"])
    inspect(aux["joint"], 3, 0)
    require(aux["joint"]["experiments"] == base["0"]["experiments"], "different phases")
    rows, kinds = 0, Counter()
    for name, item in aux["physical"].items():
        s, t, w = map(int, name.split("/"))
        full = True
        for data, lo, hi in item["rows"]:
            model = Word(s, t, w, data)
            for schedule, actual in zip(item["orders"], (lo, hi), strict=True):
                require(sorted(schedule) == list(range(model.n)), "address inventory")
                require(model.alignment(schedule) == actual, ("handshake", name, data))
                kinds[actual[0]] += 1
                full &= actual[0] == "return"
            rows += 1
        require(full == (s-w.bit_count() == 3), ("unexpected universal schedule", name))
    require(rows == 7610, "missing alignment inputs")
    print(f"M60 independent checks OK. {totals['runs']} runs, {rows} inputs, {dict(kinds)}.")


if __name__ == "__main__":
    audit()

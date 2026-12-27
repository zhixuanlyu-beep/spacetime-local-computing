"""Rebuild all terminal-query transcripts and signatures from the M34 certificate."""
from collections import Counter, deque
from functools import lru_cache
import gzip
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
from check_observer_graphs import audit, load, require


def digest(data):
    return sha256(json.dumps(data, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


def read(table, word):
    j = 0
    for symbol in word:
        j = table[j][int(symbol)+1]
    return tuple(table[j][0])


def refinement(table):
    """Depth h colors characterize all observations on suffixes of length <= h."""
    groups, counts = {}, []
    classes = [groups.setdefault(tuple(v), len(groups)) for v, _, _ in table]
    while True:
        counts.append(len(set(classes)))
        if counts[-1] == len(table):
            return counts
        groups = {}
        classes = [groups.setdefault((classes[i], classes[a], classes[b]), len(groups))
                   for i, (_, a, b) in enumerate(table)]
        require(len(groups) > counts[-1], "nonminimal reference machine")


def compare(a, b):
    frontier = deque([(0, 0, "")])
    visited = set()
    while frontier:
        x, y, w = frontier.popleft()
        if (x, y) in visited:
            continue
        visited.add((x, y))
        if a[x][0] != b[y][0]:
            return w, None
        for k in (1, 2):
            frontier.append((a[x][k], b[y][k], w+str(k-1)))
    require(len({x for x, y in visited}) == len(a) == len(visited) == len(b), "equivalence")
    return None, [y for x, y in sorted(visited)]


def signatures(sensor, trial, h):
    suffixes = ["".join(w) for k in range(h+1) for w in product("01", repeat=k)]
    answers, calls = {}, 0
    ids = {}
    actual, access = [], []
    def index(w):
        nonlocal calls
        values = []
        for s in suffixes:
            answers[w+s] = sensor(w+s)
            calls += 1
            values.append(answers[w+s])
        sig = tuple(values)
        if sig not in ids:
            ids[sig] = len(ids)
            access.append(w)
        return ids[sig]
    index("")
    for prefix in access:
        actual.append([list(sensor(prefix)), index(prefix+"0"), index(prefix+"1")])
    require(actual == trial["machine"] and access == trial["representatives"], "blind discovery")
    require(digest(list(answers.items())) == trial["transcript"], "physical query response")
    require(len(answers) == trial["queries"] and calls == trial["requests"], "query count")
    require(sum(map(len, answers)) == trial["symbols"], "drive counts")
    require(max(map(len, answers)) == len(trial["longest"]), "maximum depth")
    require(all(read(actual, word) == bins for word, bins in answers.items()), "fit")
    expected = list(range(len(actual)))
    reversible = all(sorted(r[j] for r in actual) == expected for j in (1, 2))
    require(trial["permutation"] == reversible, "permutation check")
    return actual


def main():
    cfg = json.loads((ROOT/"experiments/m37.json").read_bytes())
    ref = load("benchmarks/M34-observers.json.gz", cfg["observers_sha256"])["devices"]
    summary = json.loads((ROOT/"benchmarks/M37-discovery.json").read_bytes())
    guessed = load("benchmarks/M37-guesses.json.gz", summary["frozen"])["cases"]
    checked = load("benchmarks/M37-discovery.json.gz", summary["details"])
    require(set(guessed) == set(ref), "all devices")
    codes, totals = set(), Counter()
    depths = {}
    for view, (_, den) in cfg["views"].items():
        needed = Counter()
        for dev, panels in guessed.items():
            name = dev+"/"+view
            source = ref[dev][view]
            counts = refinement(source)
            needed[len(counts)-1] += 1
            oracle = lru_cache(None)(lambda w: read(source, w))
            checks = checked["results"][name]
            successes = []
            for h in range(6):
                trial = panels[view][str(h)]
                candidate = signatures(oracle, trial, h)
                verdict = checks["trials"][str(h)]
                word, labels = compare(candidate, source)
                require((word is None) == verdict["exact"] == (h >= len(counts)-1), "all-word verdict")
                if word is None:
                    successes.append(str(h))
                    require(labels == verdict["map"], "isomorphism")
                else:
                    require(verdict["word"] == word and tuple(verdict["expected"]) == read(source, word)
                            and tuple(verdict["learned"]) == read(candidate, word), "counterexample")
                totals["queries"] += trial["queries"]
                totals["learners"] += 1
            oracle.cache_clear()
            chosen = successes[-1] if successes else None
            require(chosen == checks["chosen"], "chosen depth")
            if chosen:
                table = panels[view][chosen]["machine"]
                code = digest([view, table])
                require(checks["program"] == code, "compiled guess")
                if code not in codes:
                    record = checked["compiled"][code]
                    audit({"numbering": list(range(len(table))), **record}, table, den)
                    codes.add(code)
            else:
                require(checks["program"] is None, "no false program")
        depths[view] = dict(sorted(needed.items()))
    require(codes == set(checked["compiled"]), "compiled inventory")
    lanes = summary["material"]["sources"]
    require(len(lanes) == len(set(lanes)) == summary["length"], "drive lanes")
    for word, case in checked["material"].items():
        require(all(int(symbol) == (case["payload"] >> lanes[i] & 1)
                    for i, symbol in enumerate(word)), "material word")
        for row in case["priorities"]:
            require(len(row["at"]) == len(word) and row["at"][-1] == row["inverse"] == row["forward"],
                    "cut and rollback")
    print("Exact required depths", depths)
    print("M37 discovery checked", dict(totals), "distinct compiled graphs", len(codes))


if __name__ == "__main__":
    main()

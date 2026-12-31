"""Independent, standard-library audit of M66 and its advice certificates."""
from collections import Counter
import gzip
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def require(condition, why):
    if not condition:
        raise ValueError(why)


def read(path):
    return json.loads((ROOT/path).read_bytes())


def turn(z, n):
    x, y = z
    return ((x, y), (-y, x), (-x, -y), (y, -x))[n % 4]


def rewind(pair, r, u, m):
    """Invert recorded O and M on each column. Result includes a factor two."""
    outputs = []
    for state in pair:
        back = {}
        for k, (a, b) in state.items():
            q = k >> r
            require(q in (0, 3), "unsupported B,D")
            j = q & 1
            reg = (k & ((1 << r)-1)) >> 1 | (((k ^ j) & 1) << (r-1))
            for old in range(2):
                pos = (old*3 << r)+reg
                x, y = back.get(pos, (0, 0))
                p, s = turn((a, b), old*(2*j+u))
                back[pos] = x+p, y+s
        require(all(not ((x | y) & 1) for x, y in back.values()), (r, u, m, "inverse"))
        outputs.append({k: (x//2, y//2) for k, (x, y) in back.items() if x or y})
    return outputs


def product(v, w, r):
    # Overlap of label one at v with label zero at w. Trace B for local access.
    parts = [[0, 0], [0, 0]]
    for k, (a, b) in v.items():
        if k in w:
            p = parts[(k >> r) & 1]
            x, y = w[k]
            p[0] += a*x+b*y
            p[1] += a*y-b*x
    return [sum(c*c for p in parts for c in p), sum(sum(p)**2 for p in zip(*parts))]


def catalogue(row, states, r):
    """Verify generators directly; certify completeness by the local purity."""
    identity = (0, 0)
    expected = {identity: (0, 0)}
    closure = expected.copy()
    for split, name in enumerate(("flags", "words")):
        for word, flip in row[name]:
            require(len(word) == r+2 and word[0] == "I" and set(word) <= set("IXYZ"), word)
            x = int("".join("1" if c in "XY" else "0" for c in word), 2)
            z = int("".join("1" if c in "YZ" else "0" for c in word), 2)
            phase = (word.count("Y")+2*flip) % 4
            require((x, z) not in expected, "duplicate Pauli")
            expected[x, z] = phase, split
            if (x, z) in closure:
                continue
            for label, state in enumerate(states):
                for k, amp in state.items():
                    sign = phase+2*((k & z).bit_count()+label*split)
                    require(turn(amp, sign) == state.get(k ^ x), (word, flip, "eigenvalue"))
            for (i, j), (p, s) in list(closure.items()):
                closure[i ^ x, j ^ z] = (p+phase+2*(j & x).bit_count()) % 4, s ^ split
    require(expected == closure, "non-closed catalogue")
    for state in states:
        weights = [0, 0]
        for k, (x, y) in state.items():
            weights[k >> (r+1)] += x*x+y*y
        scale = 2 << row["m"]
        require(sum(weights) == scale, "normalization")
        require(len(closure)*scale**2 == (2 << r)*sum(w*w for w in weights),
                "unaccounted Pauli coefficient")


def lower_bound(group, edges, clique, target):
    """Independent rejection of (target-1) colors, also for non-clique bounds."""
    require(set(clique) <= set(group), "foreign obstruction")
    require(all(j in edges[i] for i, j in combinations(clique, 2)), "not a clique")
    if len(clique) == target:
        return
    colors = {v: k for k, v in enumerate(clique)}

    def possible(rest):
        if not rest:
            return True
        banned = {v: {colors[w] for w in edges[v] if w in colors} for v in rest}
        v = max(rest, key=lambda w: (len(banned[w]), len(edges[w]), -w))
        for k in range(min(len(set(colors.values()))+1, target-1)):
            if k not in banned[v]:
                colors[v] = k
                if possible(rest-{v}):
                    return True
                del colors[v]
        return False

    require(len(clique) < target and not possible(set(group)-set(clique)), "lower bound failed")


def partition(sol, scope, edges, words=None):
    a, b = sol["bounds"]
    require(a <= b == len(sol["tags"]), "tag costs")
    require(sorted(i for block in sol["tags"] for i in block) == sorted(scope), "partition")
    for k, members in enumerate(sol["tags"]):
        require(members and all(j not in edges[i] for i, j in combinations(members, 2)), "conflict")
        if words:
            require(all(tuple(sol["programs"][k]) in words[i] for i in members), "wrong decoder")
    lower_bound(scope, edges, sol["clique"], a)


def route(tree, flags, words, members):
    require(tree and members, "dead control")
    if "word" in tree:
        require(all(tuple(tree["word"]) in words[i] for i in members), "incorrect leaf")
        return 0
    p, f = tree["flag"]
    high = [i for i in members if flags[i][p] != f]
    low = [i for i in members if flags[i][p] == f]
    return 1+max(route(sub, flags, words, block) for sub, block in
                 zip(tree["children"], (low, high), strict=True))


def audit_r(r, data, extra):
    rows, matrix, totals = data["contexts"], data["opposite"], Counter()
    require(len(rows) == len(matrix) == 96, "scope")
    cols = []
    for index, row in enumerate(rows):
        m, u = row["m"], row["u"]
        require((u, m-1) == divmod(index, 24), "reordered")
        pair = [{k: (x, y) for k, x, y in v} for v in row["vectors"]]
        expected = cols[-1] if m > 1 else [
            {0: (1, 0), 3 << r: turn((1, 0), u+2*a)} for a in (0, 1)]
        require(rewind(pair, r, u, m) == expected, "source")
        catalogue(row, pair, r)
        cols.append(pair)
        totals["contexts"] += 1
    for i, cell in enumerate(matrix):
        require(len(cell) == len(rows), "truncated")
        for j, both in enumerate(cell):
            require(both == product(cols[i][1], cols[j][0], r), (r, i, j, "overlap"))
            totals["directed"] += 1
    flags = [dict(row["flags"]) for row in rows]
    words = [set(map(tuple, row["words"])) for row in rows]
    ids = range(len(rows))
    ready = [v for v in ids if words[v]]
    local = [{j for j in ids if matrix[i][j][0] or matrix[j][i][0]} for i in ids]
    parity = [{j for j in ids if not words[i].intersection(words[j])} for i in ids]
    partition(extra["solution"], ready, local)
    for name, trials in data["groups"].items():
        for trial in trials:
            for scope in ("whole", "ready"):
                if scope not in trial:
                    continue
                item = trial[scope]
                group = item["members"]
                common = set.intersection(*(words[i] for i in group))
                invisible = any(not words[i] for i in group)
                for k, field in enumerate(("local", "full")):
                    bad = next(([i, j] for i in group for j in group if matrix[i][j][k]), None)
                    require(item[field] == bad, "wrong conflict")
                kind = ("word" if common else "hidden_member" if invisible else
                        "conflict" if item["local"] else "measurement_only")
                require(kind == item["kind"], "wrong classification")
                if common:
                    require(tuple(item["word"]) in common, "bad common word")
                totals["groups"] += 1
            if "advice" in trial:
                group = trial["ready"]["members"]
                partition(trial["advice"]["measurement"], group, local)
                partition(trial["advice"]["word"], group, parity, words)
                totals["partitions"] += 2
    for name in ("certified", "cut", "pair"):
        cases = extra["trees"][name]
        if name == "certified":
            expected = extra["solution"]["tags"]
        else:
            expected = [t["whole"]["members"] for t in data["groups"][name]
                        if t["whole"]["local"] is None and
                        (name == "cut" or t["whole"]["kind"] == "measurement_only")]
        require([v["scope"] for v in cases] == expected, name)
        for case in cases:
            d = route(case["tree"], flags, words, case["scope"])
            totals["trees"] += 1
            totals["branched"] += int(d > 0)
    return totals


def audit():
    raw = gzip.decompress((ROOT/"results/M66-advice.json.gz").read_bytes())
    annex = gzip.decompress((ROOT/"benchmarks/M66-hints.json.gz").read_bytes())
    note = read("benchmarks/M66-hints.json")
    require(sha256(raw).hexdigest() == note["primary"] ==
            read("results/M66.json")["raw_sha256"]["M66-advice.json.gz"], "primary")
    require(sha256(annex).hexdigest() == note["sha256"], "annex")
    extra, totals = json.loads(annex), Counter()
    for r, record in json.loads(raw).items():
        totals.update(audit_r(int(r), record, extra[r]))
    return dict(totals)


if __name__ == "__main__":
    print("M66 independent audit OK", audit())

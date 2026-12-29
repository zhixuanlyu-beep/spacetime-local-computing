"""Independent M55 audit of all candidate responses, finite separations and queries.

Standard library only. The two input columns propagate in each frequency
sector. Hidden-marker sockets affect the final partial trace only.
"""
from collections import Counter
from fractions import Fraction
from functools import lru_cache
import gzip
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
from check_feedback import advance


def amplitudes(kind, questions):
    mode, clock, drive = kind.split("/")
    frequencies = (1,) if clock == "k1" else range(4)
    sums = {s: [0, 0, 0, 0, 0] for s in questions}
    for k in frequencies:
        initial = [{(x, 0, 0, 0): 1} for x in (0, 2)]
        prefix = {"": (initial, 1)}
        for bits in questions:
            vec, power = prefix[bits[:-1]]
            row = []
            for v in vec:
                # Plain first station, controlled phase, measured station, F.
                w = advance(v, 1, 3, 2, k, int(drive), mode)
                if bits[-1] == "1":
                    w = {i: z*1j if i[0] == 2 else z for i, z in w.items()}
                w = advance(w, 2, 3, 2, k, int(drive), mode)
                if len(bits) % 3 == 1:
                    w = advance(w, 3, 3, 2, k, int(drive), mode)
                row.append(w)
            power *= 16 if len(bits) % 3 == 1 else 4
            if 16*power >= 1 << 53:
                raise OverflowError("out of exact integral range")
            prefix[bits] = row, power
            values = sums[bits]
            for pos in row[0].keys() | row[1].keys():
                if not pos[3]:
                    continue
                a, b = row[0].get(pos, 0), row[1].get(pos, 0)
                for phi in range(4):
                    x = a+1j**phi*b
                    values[phi] += int(x.real*x.real+x.imag*x.imag)
            values[-1] += 2*power
    return {w: tuple(Fraction(v, scale) for v in nums)
            for w, (*nums, scale) in sums.items()}


def grid_check(book, cfg):
    raw = book["predictions"]
    words = ["0"*n for n in range(1, cfg["queries"]["horizon"]+1)]
    words += [("0"*i+"1"+"0"*(len(w)-i-1)) for w in list(words) for i in range(len(w))]
    words.sort(key=lambda w: (len(w), w))
    states = cfg["device"]
    launch = cfg["queries"]["launch"]
    labels = [f"{a}/{b}/{c}" for a, b, c in product(states["types"], states["angles"], states["marker"])]
    expected = [f"{n}:{w}" for n, w in sorted(product(launch, words),
                                               key=lambda p: (len(p[1]), launch.index(p[0]), p[1]))]
    if labels != book["targets"] or expected != book["questions"] or set(expected) != set(raw):
        raise ValueError("missing label or question")
    tables = {kind: amplitudes(kind, words) for kind in states["types"]}
    for q in expected:
        flag, w = q.split(":")
        for label, got in zip(labels, raw[q], strict=True):
            kind, angle, tag = label.rsplit("/", 2)
            values = tables[kind][w]
            expected_p = values[int(angle)] if flag == tag else (values[0]+values[2])/2
            if str(expected_p) != got:
                raise ValueError(("incorrect prediction", label, q, got, expected_p))
    return len(labels)*len(expected)


@lru_cache(None)
def observed(p, bits):
    return p if bits == "exact" else str(int(Fraction(p)*(1 << int(bits))+Fraction(1, 2)))


def policy(book, cfg, bits):
    initial = cfg["queries"]["initial"]
    grid = book["predictions"]
    answers = {q: [observed(v, bits) for v in row] for q, row in grid.items()}

    def descend(node, live, depth):
        def score(q):
            sizes = Counter(answers[q][i] for i in live)
            return max(sizes.values()), sum(v*v for v in sizes.values())
        if depth < len(initial):
            key = initial[depth]
        else:
            key = min(book["questions"], key=score)
            if score(key)[0] == len(live):
                if node != {"leaf": live}:
                    raise ValueError("wrong final grouping")
                return 1
        if node["query"] != key:
            raise ValueError("different question would win")
        out = 0
        if set(node["answers"]) != {answers[key][i] for i in live}:
            raise ValueError("missing answer")
        for value, child in node["answers"].items():
            group = [i for i in live if answers[key][i] == value]
            out += descend(child, group, depth+1)
        return out
    return descend(book["trees"][str(bits)], list(range(len(book["targets"]))), 0)


def check(book, cfg, records):
    cells = grid_check(book, cfg)
    grid, questions = book["predictions"], book["questions"]
    counts = {str(b): policy(book, cfg, b) for b in cfg["queries"]["precision"]}
    if len(records["runs"]) != len(book["targets"]):
        raise ValueError("missing physical run")
    restored = 0
    for i, run in enumerate(records["runs"]):
        required = set()
        for b in cfg["queries"]["precision"]:
            t = book["trees"][str(b)]
            path = []
            while "query" in t:
                q = t["query"]
                required.add(q)
                v = observed(grid[q][i], b)
                path.append([q, v])
                t = t["answers"][v]
            if run["traces"][str(b)] != {"leaf": t["leaf"], "log": path} or i not in t["leaf"]:
                raise ValueError("bad physical transcript")
        wit = book["witness"]
        if wit and i in wit["ids"]:
            required.update([wit["question"], *wit["passive"]])
        if run["raw"] != {q: grid[q][i] for q in required}:
            raise ValueError("missing or inconsistent physical answer")
        restored += len(required)
    equivalent = {"shape/k1/0", "clock/z/1", "clock_feedback/k1/0"}
    for i, j in combinations(range(len(book["targets"])), 2):
        a, x, y = book["targets"][i].rsplit("/", 2)
        b, u, v = book["targets"][j].rsplit("/", 2)
        cert = next((q for q in questions if grid[q][i] != grid[q][j]), None)
        if cert is None and a in equivalent and b in equivalent and (x, y) == (u, v):
            cert = "commutes"
        if cert != records["pair_certificate"][f"{i}/{j}"]:
            raise ValueError("invalid pair certificate")
    return {"predictions": cells, "leaves": counts, "physical": restored}


def main():
    cfg = json.loads((ROOT/"experiments/m55.json").read_bytes())
    book = gzip.decompress((ROOT/"experiments/m55_questions.json.gz").read_bytes())
    records = gzip.decompress((ROOT/"results/M55-questions.json.gz").read_bytes())
    doc = json.loads((ROOT/"results/M55.json").read_bytes())
    if (sha256(book).hexdigest() != doc["result"]["sealed"] or
            sha256(records).hexdigest() != doc["raw_sha256"]["M55-questions.json.gz"]):
        raise ValueError("wrong M55 archive")
    print("M55 independent catalogue OK", check(json.loads(book), cfg, json.loads(records)))


if __name__ == "__main__":
    main()

"""Exact M55 lower bounds and robust panels. No optimization package needed."""
from fractions import Fraction
import gzip
from itertools import combinations
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    data = (ROOT/path).read_bytes()
    return json.loads(gzip.decompress(data) if path.endswith(".gz") else data)


def require(truth, explanation):
    if not truth:
        raise ValueError(explanation)


def prove(tree, rows, costs, columns, budget, *, dominance):
    """A branch excludes or pays for one question. Leaf labels are integer dual weights."""
    seen = 0

    def descend(node, active, live, limit):
        nonlocal seen
        seen += 1
        if node == []:
            require(limit < 0, "invalid budget leaf")
            return
        if dominance:
            # All questions cost one here. On remaining obligations an
            # equal-cost superset can always replace a dominated question.
            ranked = sorted(((q, cover & live) for q, cover in active.items()),
                            key=lambda item: (-item[1].bit_count(), item[0]))
            keep = {}
            for q, cover in ranked:
                if cover and not any(cover | other == other for other in keep.values()):
                    keep[q] = cover
            active = keep
        if len(node) == 3:
            q, skip, use = node
            require(type(q) is int and q in active, "invalid proof branch")
            others = {k: v for k, v in active.items() if k != q}
            descend(skip, others, live, limit)
            descend(use, others, live & ~active[q], limit-costs[q])
            return
        if len(node) == 1:
            need = rows[tuple(node[0])]
            require(live & need and not any(mask & need for mask in active.values()), "false missing pair")
            return
        require(len(node) == 2, "unknown proof node")
        scale, weights = node
        require(type(scale) is int and scale > 0, "scale must be positive")
        obligations = []
        for i, j, mass in weights:
            mask = rows[i, j]
            require(live & mask and type(mass) is int and mass > 0, "bad dual weight")
            obligations.append((mask, mass))
        require(sum(v for _, v in obligations) > scale*limit, "insufficient lower bound")
        for q, cover in active.items():
            load = sum(v for need, v in obligations if need & cover)
            require(load <= scale*costs[q], "infeasible dual weight")

    descend(tree, columns, (1 << len(rows))-1, budget)
    return seen


def verify(book, margin, proof, fixed):
    queries = book["questions"]
    ids = margin["representatives"]
    raw = book["predictions"]
    grid = [list(map(Fraction, raw[q])) for q in queries]
    found = {tuple(row[i] for row in grid) for i in range(len(book["targets"]))}
    require({tuple(row[i] for row in grid) for i in ids} == found and len(ids) == len(found),
            "incorrect representatives")
    delta = Fraction(margin["delta"])
    require(delta > 0 and Fraction(proof["delta"]) == delta == 2*Fraction(margin["critical"]),
            "inconsistent tolerance")
    a, b = margin["hardest"]
    require(a in ids and b in ids and a != b, "invalid upper witness")
    for q, row in zip(queries, grid, strict=True):
        mid = Fraction(margin["midpoints"][q])
        require(mid == (row[a]+row[b])/2 and abs(row[a]-row[b]) <= delta, "bad midpoint")
    panels = {name: [(queries.index(q), Fraction(item["gap"])) for q, item in plan["queries"].items()]
              for name, plan in margin["panels"].items()}
    panel = proof["panel"]
    panels["optimal"] = [(queries.index(q), delta) for q in panel]
    require(len(set(panel)) == proof["preparations"] == len(panel), "incorrect panel size")
    length = [len(q.split(":")[1]) for q in queries]
    require(proof["visits"] == sum(length[i] for i, _ in panels["optimal"]), "incorrect input cost")
    pins = {queries.index(q) for q in fixed}
    for name, params in panels.items():
        require(pins <= {k for k, _ in params} and all(g >= delta for _, g in params), "invalid policy")
        for i, j in combinations(ids, 2):
            if not any(abs(grid[k][i]-grid[k][j]) >= g for k, g in params):
                raise ValueError(("missed pair", name, i, j))

    rows = {tuple(pair): 1 << k for k, pair in enumerate(proof["projection"])}
    require(len(rows) == len(proof["projection"]), "duplicate obligations")
    for i, j in rows:
        require(i in ids and j in ids and i != j, "invalid class pair")
        require(all(abs(grid[k][i]-grid[k][j]) < delta for k in pins), "already covered")
    columns = {k: sum(mask for (i, j), mask in rows.items() if abs(row[i]-row[j]) >= delta)
               for k, row in enumerate(grid) if k not in pins}
    small = prove(proof["preparations_tree"], rows, [1]*len(queries), columns,
                  len(panel)-len(pins)-1, dominance=True)
    short = prove(proof["visits_tree"], rows, length, columns,
                  proof["visits"]-sum(length[k] for k in pins)-1, dominance=False)
    return {"classes": len(ids), "threshold": margin["critical"], "minimum": len(panel),
            "visits": proof["visits"], "certificate_nodes": [small, short]}


def main():
    question = read("experiments/m55_questions.json.gz")
    fixed = read("experiments/m55.json")["queries"]["initial"]
    summary = read("benchmarks/M55-margin.json")
    proof = read("benchmarks/M55-cover.json.gz")
    print("M55 margin and lower bounds OK", verify(question, summary, proof, fixed))


if __name__ == "__main__":
    main()

"""M55 supplement. Tight catalogue error threshold and finite-shot panels."""
from fractions import Fraction
from functools import reduce
from math import lcm
from operator import or_

import numpy as np

from .question_study import bound
from .question_tree import leaves


def masks(matrix):
    return [int.from_bytes(row.tobytes(), "little") for row in
            np.packbits(matrix, axis=1, bitorder="little")]


def schedule(options, required, coverage, all_pairs, weights, lengths=None):
    """Stable tie breaking. Questions can be revisited at a tighter tolerance."""
    used = {q: weights[0] for q in required}
    covered = reduce(or_, (coverage[w][q] for q, w in used.items()), 0)
    choices = [(qid, w, coverage[w][qid]) for qid in range(options) for w in reversed(weights)]
    while covered != all_pairs:
        best, cost, choice = 0, 1, None
        for q, w, mask in choices:
            gain = (mask & ~covered).bit_count()
            if lengths is None:
                charge = 1
            else:
                gain *= w*w
                charge = lengths[q]
            if gain*cost > best*charge:
                best, cost, choice = gain, charge, (q, w, mask)
        if choice is None:
            raise ArithmeticError("uncoverable pair")
        q, w, mask = choice
        used[q] = min(w, used.get(q, w))
        covered |= mask

    def rest(q):
        return reduce(or_, (coverage[w][j] for j, w in used.items() if q != j), 0)

    for q in reversed(list(used)):
        if q not in required and rest(q) == all_pairs:
            del used[q]
    for q in used:
        others = rest(q)
        used[q] = max(w for w in weights if others | coverage[w][q] == all_pairs)
    return used


def packing(required, answer, ids, i, j):
    """Each pair in the packing requires a different additional question."""
    costs = masks(answer.T)
    locked = sum(1 << x for x in required)
    packed = []
    for k in sorted(range(len(costs)), key=lambda z: costs[z].bit_count()):
        if not locked & costs[k]:
            locked |= costs[k]
            packed.append([ids[i[k]], ids[j[k]]])
    return packed


def panels(book, initial):
    questions = book["questions"]
    ids = sorted(min(leaf) for leaf in leaves(book["trees"]["exact"]))
    values = [[Fraction(book["predictions"][q][k]) for k in ids] for q in questions]
    scale = lcm(*(v.denominator for row in values for v in row))
    if scale >= 1 << 60:
        raise OverflowError("insufficient count width")
    data = np.array([[int(v*scale) for v in row] for row in values], dtype=np.int64)
    i, j = np.triu_indices(len(ids), 1)
    gaps = np.abs(data[:, i]-data[:, j])
    distance = gaps.max(axis=0)
    index = int(distance.argmin())
    delta = int(distance[index])
    if not delta:
        raise ValueError("physically indistinguishable catalogue rows in distinct leaves")
    witness = [ids[i[index]], ids[j[index]]]
    weights = {delta}
    w = delta
    while w <= scale:
        weights.add(w)
        w *= 2
    w = scale
    while w >= delta:
        weights.add(w)
        w //= 2
    weights = sorted(weights)
    coverage = {v: masks(gaps >= v) for v in weights}
    required = [questions.index(q) for q in initial]
    packed = packing(required, gaps >= delta, ids, i, j)
    lengths = [len(q.split(":")[1]) for q in questions]
    all_pairs = (1 << len(distance))-1
    results = {}
    for name in ("uniform", "weighted"):
        greedy = schedule(len(questions), required, coverage, all_pairs,
                          weights if name == "weighted" else [delta],
                          lengths if name == "weighted" else None)
        panel = {}
        for q, v in greedy.items():
            margin = Fraction(v, scale)
            panel[questions[q]] = {"gap": str(margin), "shots": bound(margin, len(greedy))}
        results[name] = {"queries": panel, "order": list(panel), "size": len(panel),
                         "visits": sum(lengths[q] for q in greedy),
                         "shots": sum(r["shots"] for r in panel.values()),
                         "visits_99": sum(len(q.split(":")[1])*r["shots"] for q, r in panel.items())}
    return {"scale": scale, "representatives": ids, "pairs": len(distance), "hardest": witness,
            "at_minimum": int(np.sum(distance == delta)), "delta": str(Fraction(delta, scale)),
            "critical": str(Fraction(delta, 2*scale)), "panels": results,
            "packing": packed, "lower_bound": len(packed)+len(required)}


def decode(book, result, policy, outcomes):
    """Use open intervals. Reject answers with no unique compatible behavior."""
    panel = result["panels"][policy]["queries"]
    if outcomes.keys() != panel.keys():
        raise ValueError("exactly one response per panel question required")
    values = {q: Fraction(x) for q, x in outcomes.items()}
    if not all(0 <= x <= 1 for x in values.values()):
        raise ValueError("reply outside [0,1]")
    candidates = list(result["representatives"])
    for q, item in panel.items():
        g = Fraction(item["gap"])
        candidates = [i for i in candidates
                      if 2*abs(Fraction(book["predictions"][q][i])-values[q]) < g]
    return candidates[0] if len(candidates) == 1 else None

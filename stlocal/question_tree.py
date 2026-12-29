"""M55. Deterministic, target-independent query selection and closed-loop traversal."""
from collections import defaultdict
from itertools import combinations

from .question_model import predictions, quantize


def partition(ids, answers):
    bins = defaultdict(list)
    for i in ids:
        bins[answers[i]].append(i)
    return dict(bins)


def build(items, questions, initial, cells):
    """Minimize worst remaining bucket, then collision count. Questions are presorted."""
    def grow(group, step):
        if step < len(initial):
            key = initial[step]
            buckets = partition(group, cells[key])
        else:
            best, key = None, None
            for q in questions:
                bins = partition(group, cells[q])
                if len(bins) == 1:
                    continue
                sizes = [len(b) for b in bins.values()]
                score = (max(sizes), sum(v*v for v in sizes))
                if best is None or score < best:
                    best, key, buckets = score, q, bins
                    if best[0] == 1:
                        break
            if key is None:
                return {"leaf": group}
        return {"query": key, "answers": {v: grow(g, step+1) for v, g in buckets.items()}}

    return grow(items, 0)


def walk(tree, respond):
    """The learner receives an answer only after selecting the node's fixed question."""
    transcript = []
    while "leaf" not in tree:
        q = tree["query"]
        value = respond(q)
        transcript.append([q, value])
        if value not in tree["answers"]:
            raise ValueError(("observation outside model class", q, value))
        tree = tree["answers"][value]
    return tree["leaf"], transcript


def leaves(tree):
    if "leaf" in tree:
        yield tree["leaf"]
    else:
        for node in tree["answers"].values():
            yield from leaves(node)


def prefix_example(questions, table, cfg):
    """Hold the initial word fixed. Prefer a kick that beats equal-length passive waiting."""
    initial = cfg["initial"]
    pairs = list(combinations(range(len(table[initial[0]])), 2))
    matched = [(a, b) for a, b in pairs if all(table[q][a] == table[q][b] for q in initial)]
    fallback = None
    for question in questions:
        socket, word = question.split(":")
        if socket != "none" or "1" not in word or not word.startswith("000"):
            continue
        passive = ["none:"+"0"*j for j in range(1, len(word)+1)]
        for a, b in matched:
            if table[question][a] == table[question][b]:
                continue
            strict = all(table[q][a] == table[q][b] for q in passive)
            witness = {"ids": [a, b], "question": question, "passive": passive,
                       "before_passive_separation": strict,
                       "expected": [table[question][a], table[question][b]]}
            if strict:
                return witness
            if fallback is None:
                fallback = witness
    return fallback


def design(cfg):
    targets, questions, table = predictions(cfg)
    policy = cfg["queries"]
    trees = {}
    for bits in policy["precision"]:
        cells = {q: [quantize(v, bits) for v in row] for q, row in table.items()}
        trees[str(bits)] = build(list(range(len(targets))), questions, policy["initial"], cells)
    return {"targets": targets, "questions": questions, "predictions": table, "trees": trees,
            "witness": prefix_example(questions, table, policy)}

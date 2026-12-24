"""Observation-only finite search. No workload names, generator or file access."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations, permutations, product
import operator

import numpy as np


@lru_cache(maxsize=None)
def shapes(nodes):
    """Ordered full ternary trees. None is a bare source."""
    if nodes == 0:
        return (None,)
    result = []
    for left in range(nodes):
        for center in range(nodes-left):
            right = nodes-1-left-center
            result.extend(product(shapes(left), shapes(center), shapes(right)))
    return tuple(result)


@lru_cache(maxsize=None)
def layout(nodes, shape):
    """Postorder instructions over leaf positions, then intermediate values."""
    steps = []
    leaves = iter(range(2*nodes+1))

    def emit(tree):
        if tree is None:
            return next(leaves)
        children = tuple(emit(t) for t in tree)
        steps.append(children)
        return 2*nodes + len(steps)

    emit(shapes(nodes)[shape])
    return tuple(steps)


@dataclass(frozen=True)
class Term:
    width: int
    shape: int
    keys: tuple
    leaves: tuple

    def __post_init__(self):
        if (self.width not in (5, 6, 7) or len(self.keys) != self.width//2
                or any(type(k) is not int or k not in range(6) for k in self.keys)
                or self.shape not in range(len(shapes(len(self.keys))))
                or len(self.leaves) != 2*len(self.keys)+1
                or set(self.leaves) != set(range(self.width))
                or any(type(x) is not int for x in self.leaves)
                or any(len(set(ins)) != 3 for ins in self.wiring())):
            raise ValueError("invalid ordered motif graph")

    def wiring(self):
        names = self.leaves + tuple(range(self.width, self.width+len(self.keys)))
        return tuple(tuple(names[i] for i in args) for args in layout(len(self.keys), self.shape))

    def rank(self, gate_counts):
        costs = tuple(gate_counts[k] for k in self.keys)
        return (sum(costs) - len(costs) + 1, sum(costs) + sum(costs[:-1]),
                self.shape, self.keys, self.leaves)

    def bit(self, row, masks):
        data = list(row)
        for k, (a, b, c) in zip(self.keys, self.wiring(), strict=True):
            l, r = masks[k]
            temp = (l >> (2*data[a]+data[b])) & 1
            data.append((r >> (2*temp+data[c])) & 1)
        return data[-1]


def assignments(n, nodes):
    count = 2*nodes+1
    if count == n:
        yield from permutations(range(n))
    elif count == n+1:
        for row in product(range(n), repeat=count):
            if len(set(row)) == n:
                yield row
    else:
        raise ValueError("unsupported number of leaves")


def leaf_matrix(nodes, choices, steps):
    valid = np.ones(len(choices), dtype=bool)
    for args in steps:
        for i, j in combinations(args, 2):
            if max(i, j) < 2*nodes+1:
                valid &= choices[:, i] != choices[:, j]
    return choices[valid]


def source_tables(width):
    mask = (1 << 64)-1
    lanes = (2**width + 63)//64
    tables = []
    for p in range(width):
        truth = sum(1 << i for i in range(1 << width) if i & (1 << (width-1-p)))
        tables.append([(truth >> (64*j)) & mask for j in range(lanes)])
    return np.array(tables, dtype=np.uint64)


def search(width, tables, masks, gate_counts):
    """Evaluate a batch of complete truth vectors for every allowed wiring.

    The same candidate computation serves all targets of one width. The number of
    table comparisons is counted separately from the number of constructed terms.
    """
    if (width not in (5, 6, 7) or len(masks) != 6 or len(gate_counts) != 6
            or not tables or len(set(tables)) != len(tables)
            or any(type(t) is not int or not 0 <= t < 1 << (1 << width) for t in tables)):
        raise ValueError("unsupported or duplicate observation")
    nodes = width//2
    leaves = np.asarray(tuple(assignments(width, nodes)), dtype=np.int8)
    reference = source_tables(width)
    ops = {6: operator.xor, 8: operator.and_, 14: operator.or_}
    parts = [(ops[a], ops[b]) for a, b in masks]
    targets = [(t, np.uint64(t & ((1 << 64)-1)), np.uint64(t >> 64)) for t in tables]
    count, high_comparisons = 0, 0
    summaries, answers = [], defaultdict(list)
    for index, tree in enumerate(shapes(nodes)):
        rows = layout(nodes, index)
        bindings = leaf_matrix(nodes, leaves, rows)
        values = list(reference[bindings.T])
        totals = Counter()
        for keys in product(range(6), repeat=nodes):
            data = values.copy()
            for k, (a, b, c) in zip(keys, rows, strict=True):
                first, second = parts[k]
                data.append(second(first(data[a], data[b]), data[c]))
            out = data[-1]
            count += len(bindings)
            for truth, lo, hi in targets:
                hits = np.flatnonzero(out[:, 0] == lo)
                if width == 7 and len(hits):
                    high_comparisons += len(hits)
                    hits = hits[out[hits, 1] == hi]
                if len(hits):
                    t = Term(width, index, keys, tuple(map(int, bindings[hits[0]])))
                    answers[truth].append((t, len(hits)))
                    totals[truth] += len(hits)
        summaries.append({"tree": tree, "postorder": rows, "bindings": len(bindings),
                          "labelings": 6**nodes, "accepted": sum(totals.values())})
    for entries in answers.values():
        entries.sort(key=lambda pair: pair[0].rank(gate_counts))
    return ({"candidates": count, "low_word_comparisons": count*len(tables),
             "high_word_comparisons": high_comparisons, "shapes": summaries},
            {t: answers[t] for t in tables})


def scalar_domain(masks, gate_counts):
    """Independent five-input traversal with scalar bits and a separate shape order."""
    domain = []
    for slot in (2, 1, 0):
        for keys, ports in product(product(range(6), repeat=2), permutations(range(5))):
            t = Term(5, 2-slot, keys, ports)
            a, b = masks[keys[0]]
            c, d = masks[keys[1]]
            table = 0
            for j, row in enumerate(product((0, 1), repeat=5)):
                xs = [row[p] for p in ports]
                u, v, w = xs[slot:slot+3]
                z = (a >> (2*u+v)) & 1
                xs[slot:slot+3] = [(b >> (2*z+w)) & 1]
                z = (c >> (2*xs[0]+xs[1])) & 1
                table |= ((d >> (2*z+xs[2])) & 1) << j
            domain.append((t, table))
    return sorted(domain, key=lambda pair: pair[0].rank(gate_counts))


def refine(domain, target, masks):
    """Counterexample-guided refinement. Probe counts exclude prior scalar census."""
    remaining = [t for t, _ in domain]
    inputs = tuple(product((0, 1), repeat=5))
    steps, checks, probes = [], 0, 0
    while remaining:
        candidate = remaining[0]
        for j, x in enumerate(inputs):
            checks += 1
            desired = (target >> j) & 1
            if candidate.bit(x, masks) != desired:
                probes += len(remaining)
                before = len(remaining)
                remaining = [t for t in remaining if t.bit(x, masks) == desired]
                steps.append([j, desired, before, len(remaining)])
                break
        else:
            return candidate, steps, checks, probes
    return None, steps, checks, probes

"""M70 supplement. Stream a ternary local observation into a recovery decision."""
from collections import Counter
from functools import lru_cache
from itertools import combinations


START = frozenset((0, x, 0, x) for x in range(2))


def transition(state, digit):
    # digit 0: site inaccessible. 1,2: received z=0,1. 3: invalid encoding.
    result = set()
    for last, bit, parity, first in state:
        if digit == 0:
            follow = (0, 1)
        elif not bit and digit in (1, 2):
            follow = (last ^ (digit-1),)
        else:
            continue
        for nxt in follow:
            result.add((bit, nxt, parity ^ bit, first))
    return frozenset(result)


def verdict(state, p):
    return sum(1 << t for t in range(2) if (0, 0, p, t) in state)


def number(keys):
    mapping, ids = {}, []
    for key in keys:
        ids.append(mapping.setdefault(key, len(mapping)))
    return ids


def automaton():
    """Enumerate and merge only states indistinguishable by all future suffixes."""
    states, addresses = [START], {START: 0}
    edges, outputs = [], []
    for state in states:
        row = []
        for a in range(4):
            nxt = transition(state, a)
            if nxt not in addresses:
                addresses[nxt] = len(states)
                states.append(nxt)
            row.append(addresses[nxt])
        edges.append(row)
        outputs.append(tuple(verdict(state, p) for p in range(2)))
    ids = number(outputs)
    while True:
        new = number((ids[i], *(ids[t] for t in row)) for i, row in enumerate(edges))
        if new == ids:
            break
        ids = new
    trans, decision = [], []
    for i, cls in enumerate(ids):
        row = [ids[t] for t in edges[i]]
        if cls == len(trans):
            trans.append(row)
            decision.append(outputs[i])
        if trans[cls] != row or decision[cls] != outputs[i]:
            raise ArithmeticError("invalid quotient")
    return {"states": [sorted(s) for s in states], "partition": ids, "move": trans,
            "read": decision}


def signals(n, mask, e):
    hidden = ((1 << n)-1) ^ mask
    if e & ~hidden:
        raise ValueError("not a hidden word")
    neighbors = e >> 1 ^ e << 1
    return [1+(neighbors >> i & 1) if (mask | 1 << n) >> i & 1 else 0
            for i in range(1, n+1)], e.bit_count() & 1


def scan(table, letters, p):
    if not letters or letters[-1] not in (1, 2):
        raise ValueError("final particle must be received")
    state = 0
    for c in letters:
        state = table["move"][state][c]
    return table["read"][state][p]


def check_all(table, n, mask, exact):
    """Joint propagation. Count true words, not paths through a nondeterministic decoder."""
    def values(i):
        return (0,) if i >= n or mask >> i & 1 else (0, 1)
    pool = Counter((0, b, 0, b, 0) for b in values(1))
    peak = len(pool)
    for i in range(1, n+1):
        available = i == n or mask >> i & 1
        step = Counter()
        for (last, b, parity, first, state), mass in pool.items():
            for nxt in values(i+1):
                code = 1+(last ^ nxt) if available else 0
                new = table["move"][state][code]
                step[b, nxt, parity ^ b, first, new] += mass
        pool = step
        peak = max(peak, len(pool))
    for (_, _, parity, first, state), mass in pool.items():
        output = table["read"][state][parity]
        if output != (1 << first if exact else 3):
            raise ArithmeticError(("invalid verdict", n, mask, first, parity, mass, output))
    count = sum(pool.values())
    if count != 1 << (n-mask.bit_count()):
        raise ArithmeticError("missing input words")
    return count, peak


@lru_cache(maxsize=4096)
def features(n, mask):
    # Direct z_i equals the xor of the hidden positions in this row.
    hidden = (1 << n)-1-mask
    bits = [hidden & (5 << (i-1)) if i == n or mask >> i & 1 else 0
            for i in range(1, n+1)]
    return hidden, (0,)+tuple(bits)+(0,)*max(0, 11-n)


def fixed(n, mask, taps):
    hidden, z = features(n, mask)
    reach = {0, hidden}
    for i in taps:
        reach |= {w ^ z[i] for w in reach}
    return 2 in reach


def learn(training):
    """No unrestricted outcomes or positions beyond the training horizon used."""
    if any(n > 11 for n, _ in training):
        raise ValueError("leaked layout")
    scores = []
    for k in range(4):
        for taps in combinations(range(2, 12), k):
            hits = sum(fixed(n, mask, taps) for n, mask in training)
            scores.append([hits, taps])
    hits, best = min(scores, key=lambda r: (-r[0], len(r[1]), r[1]))
    return best, scores

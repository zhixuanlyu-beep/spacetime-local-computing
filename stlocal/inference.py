"""Infer a binary Moore machine using only a word-to-terminal-answer function.

This module imports no device, table, compiler or verifier. The representative
of a provisional state is the first prefix giving its suffix signature.
"""
from itertools import product


class Limit(Exception):
    pass


def identify(ask, depth, limits):
    if type(depth) is not int or depth < 0 or any(
            type(limits[k]) is not int or limits[k] < 1 for k in ("states", "queries", "length")):
        raise ValueError("non-negative depth and positive finite limits required")
    cache, access, responses = {}, [], []
    requests = 0

    def query(word):
        nonlocal requests
        if len(word) > limits["length"]:
            raise Limit("length")
        requests += 1
        if word not in cache:
            if len(cache) >= limits["queries"]:
                raise Limit("queries")
            cache[word] = tuple(ask(word))
        return cache[word]

    ids = {}

    def state(prefix):
        # Generate lazily so even extreme requested depths respect the caps.
        sig = tuple(query(prefix+"".join(tail)) for h in range(depth+1)
                    for tail in product("01", repeat=h))
        if sig not in ids:
            if len(access) >= limits["states"]:
                raise Limit("states")
            ids[sig] = len(access)
            access.append(prefix)
            responses.append(sig[0])
        return ids[sig]

    table, failure = [], None
    try:
        state("")
        for i, prefix in enumerate(access):
            table.append((responses[i], state(prefix+"0"), state(prefix+"1")))
    except Limit as limit:
        failure = str(limit)
    return {"failure": failure, "representatives": access, "machine": table,
            "requests": requests}, cache


def prediction(table, word):
    i = 0
    for ch in word:
        if ch not in "01":
            raise ValueError("binary alphabet required")
        i = table[i][int(ch)+1]
    return tuple(table[i][0])


def consistent(table, answers):
    """Return all discrepancies in the training transcript, shortest first."""
    misses = [w for w, v in answers.items() if prediction(table, w) != tuple(v)]
    return sorted(misses, key=lambda w: (len(w), w))


def reversible(table):
    expected = list(range(len(table)))
    return all(sorted(row[i] for row in table) == expected for i in (1, 2))


def ambiguous(length):
    """Reversible clocks that no collection of queries up to length L separates."""
    if type(length) is not int or length < 0:
        raise ValueError("a non-negative query horizon is required")
    n = length+2
    zero = [((1, 0), 0, 0)]
    ring = [((int(j < n-1), int(j == n-1)), (j+1) % n, (j+1) % n) for j in range(n)]
    return zero, ring

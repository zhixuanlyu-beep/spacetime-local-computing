"""Terminal-only learning using conflicts in a candidate permutation.

No reference or physics imports. A query returns a tuple of normalized weights.
"""
from hashlib import sha256
from itertools import count, islice, product
import json


class Exhausted(Exception):
    pass


def shortlex(word):
    return len(word), word


def words():
    for length in count():
        for word in product("01", repeat=length):
            yield "".join(word)


def collision(machine):
    for u in (0, 1):
        first = {}
        for i, row in enumerate(machine):
            target = row[1+u]
            if target in first:
                return u, first[target], i
            first[target] = i
    return None


def table_for(ask, suffixes, maximum):
    index = {}
    examples, vectors, entries = [], [], []

    def reach(prefix):
        sig = tuple(ask(prefix+s) for s in suffixes)
        if sig not in index:
            if len(examples) >= maximum:
                raise Exhausted("states")
            index[sig] = len(examples)
            examples.append(prefix)
            vectors.append(sig)
        return index[sig]

    reach("")
    for i, w in enumerate(examples):
        entries.append((vectors[i][0], reach(w+"0"), reach(w+"1")))
    return entries, examples, vectors


def estimate(machine, word):
    state = 0
    for u in word:
        state = machine[state][int(u)+1]
    return tuple(machine[state][0])


def learn(ask, limits, mode, matched=None):
    if mode == "matched":
        if type(matched) is not int or not 1 <= matched <= limits["queries"]:
            raise ValueError("missing matched control size")
        size = matched
    elif mode in ("fixed3", "fixed5", "adaptive0", "adaptive1", "adaptive3"):
        size = (2 << int(mode[-1]))-1
    else:
        raise ValueError("unknown learning strategy")
    contexts = set(islice(words(), size))
    answers = {}
    requests, history, result, suffixes = 0, [], None, []

    def query(word):
        nonlocal requests
        requests += 1
        if len(word) > limits["length"]:
            raise Exhausted("length")
        if word not in answers:
            if len(answers) >= limits["queries"]:
                raise Exhausted("queries")
            answers[word] = tuple(ask(word))
        return answers[word]

    try:
        while True:
            suffixes = sorted(contexts, key=shortlex)
            rows, prefixes, vectors = table_for(query, suffixes, limits["states"])
            obstruction = collision(rows)
            if not mode.startswith("adaptive") or obstruction is None:
                result = {"machine": rows, "access": prefixes, "permutation": obstruction is None}
                break
            if len(history) >= limits["refinements"]:
                raise Exhausted("refinements")
            u, i, j = obstruction
            a, b = prefixes[i], prefixes[j]
            z = next(s for s, x, y in zip(suffixes, vectors[i], vectors[j], strict=True) if x != y)
            # For a finite permutation some positive power brings both states back.
            # Power 1 already agrees for z. Seek a short separating suffix.
            item = {"u": u, "a": a, "b": b, "z": z, "states": len(rows), "power": None}
            history.append(item)
            for length in range(2, limits["repeat"]+1):
                test = str(u)*length+z
                if query(a+test) != query(b+test):
                    item["power"] = length
                    contexts.update(str(u)*k+z for k in range(1, length))
                    if len(contexts) <= len(suffixes):
                        raise ArithmeticError("no new separating observation")
                    break
            else:
                raise Exhausted("repeat")
    except Exhausted as exc:
        result = {"limit": str(exc)}
    if "machine" in result:
        misses = [w for w, value in answers.items() if estimate(result["machine"], w) != value]
        result["training_errors"] = len(misses)
        result["first_training_error"] = min(misses, key=shortlex, default=None)
    raw = json.dumps(list(answers.items()), separators=(",", ":")).encode()
    largest = max(map(len, answers), default=0)
    return {**result, "suffixes": suffixes, "history": history, "requests": requests,
            "queries": len(answers), "symbols": sum(map(len, answers)),
            "longest": min((w for w in answers if len(w) == largest), default=""),
            "transcript": sha256(raw).hexdigest()}

"""M21 training. No evaluation stream or held-out generator is imported."""
from collections import Counter
from dataclasses import asdict
from math import factorial
from random import Random

from .boolean import anf, checked_roles, diagram
from .components import load_library
from .edition import spec
from .evidence import canonical, check
from .logic import bit_rows
from .motifs import function
from .regions import cover, essential, scan
from .templates import normalize


def fresh(n, count, seen, generate):
    accepted = []
    counters = Counter()
    for i in range(10_000):
        truth = generate()
        if not essential(n, truth):
            counters["redundant"] += 1
            continue
        representative, _ = normalize(n, truth)
        counters["permutations"] += factorial(n)
        if representative in seen:
            counters["duplicate"] += 1
            continue
        seen.add(representative)
        accepted.append((n, truth, representative[1]))
        if len(accepted) == count:
            return accepted, dict(counters, draws=i+1)
    raise ValueError("cohort generator exhausted")


def analyze(n, truth, representative, roles):
    graph = diagram(tuple((truth >> i) & 1 for i in range(1 << n)), tuple(range(n)))
    candidates, counts = scan(graph, roles)
    result = {"width": n, "table": format(truth, "x"), "canonical": format(representative, "x"),
              "nodes": len(graph.nodes), "gates": graph.rank()[0],
              "intervals": [asdict(item) for item in candidates], "tally": counts}
    return graph, candidates, result


def fixed_keys():
    result = []
    for pair in spec("M14")["masks"]:
        truth = sum(function(pair, *x) << j for j, x in enumerate(bit_rows(3)))
        result.append(normalize(3, truth)[0][1])
    return tuple(sorted(set(result)))


def learn(samples, capacity, roles):
    keys = sorted({r.key for _, candidates, _ in samples for r in candidates if r.saving > 0})
    sizes = {k: len(anf(3, k, roles).gates) for k in keys}
    chosen, rounds, cost, saved = [], [], Counter(), 0
    for _ in range(min(capacity, len(keys))):
        scores = []
        for k in keys:
            if k in chosen:
                continue
            book = set(chosen + [k])
            total = 0
            for graph, candidates, _ in samples:
                total += cover(len(graph.nodes), candidates, book)[0]
                cost["interval_visits"] += len(candidates)
                cost["node_visits"] += len(graph.nodes)
            scores.append((total-saved, sizes[k], k))
        extra, _, key = min(scores, key=lambda row: (-row[0], row[1], row[2]))
        if extra < 0:
            raise ValueError("additional signatures should never lower achievable savings")
        rounds.append({"chosen": key, "extra": extra, "scores": scores})
        chosen.append(key)
        saved += extra
    if not keys:
        raise ValueError("no useful region was found")
    cost["words"] = len(keys)
    cost["emitted_gates"] = sum(sizes.values())
    return keys, chosen, rounds, saved, dict(cost)


def training():
    cfg = spec("M21")
    settings = cfg["training"]
    roles = checked_roles(load_library())
    rng = Random(settings["seed"])
    samples, sources, seen = [], {}, set()
    for n in settings["widths"]:
        rows, sources[str(n)] = fresh(n, settings["count_each"], seen, lambda: rng.getrandbits(1 << n))
        samples.extend(analyze(*row, roles) for row in rows)
    pool, chosen, rounds, saved, effort = learn(samples, cfg["capacity"], roles)
    books = {"no_book": [], "learned": chosen, "fixed": fixed_keys()}
    for seed in range(21100, 21116):
        books[str(seed)] = sorted(Random(seed).sample(pool, len(chosen)))
    if len(books["fixed"]) != cfg["capacity"]:
        raise ValueError("unexpected fixed-library capacity")
    words = {}
    for k in sorted(set(pool) | set(books["fixed"])):
        p = anf(3, k, roles)
        words[str(k)] = {"scratch": p.scratch, "gates": [g.as_list() for g in p.gates]}
    costs = {}
    for label, keys in books.items():
        improvement = sum(cover(len(g.nodes), cs, keys)[0] for g, cs, _ in samples)
        costs[label] = {"saved": improvement, "entries": len(keys),
                        "gate_sites": sum(len(words[str(k)]["gates"]) for k in keys)}
    check(costs["learned"]["saved"], saved)
    tally = sum((Counter(row["tally"]) for _, _, row in samples), Counter())
    return {"inputs": [row for _, _, row in samples], "draws": sources, "tally": dict(tally),
            "pool": pool, "rounds": rounds, "effort": effort, "books": books, "words": words,
            "training_costs": costs}


if __name__ == "__main__":
    import sys
    sys.stdout.buffer.write(canonical(training())+b"\n")

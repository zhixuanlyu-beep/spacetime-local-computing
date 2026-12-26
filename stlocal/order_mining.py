"""Prospective M21 sensitivity analysis of training-variable order."""
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
from itertools import permutations
from random import Random

from .boolean import anf, checked_roles, diagram
from .components import load_library
from .edition import spec
from .evidence import canonical, check, parse
from .mining import fixed_keys, training
from .protocol import ROOT
from .regions import cover, scan

SUPPLEMENT = "fe7bc9dc9717606354c5805a03bca76e4b7bb89879929863b782764be62aa767"


def original():
    protocol = (ROOT/"experiments/m21_orders.json").read_bytes()
    check(sha256(protocol).hexdigest(), SUPPLEMENT)
    raw = (ROOT/"experiments/m21_library.json").read_bytes()
    check(sha256(raw).hexdigest(), parse(protocol)["prior"])
    check(training(), parse(raw))
    return parse(raw)


def expand(bank, roles):
    effort, tally = Counter(), Counter()
    examples, tasks, index = {}, [], {}
    savings, selected, rounds = [], [], []
    for row in bank["inputs"]:
        n = row["width"]
        truth = int(row["table"], 16)
        values = tuple((truth >> j) & 1 for j in range(1 << n))
        for order in permutations(range(n)):
            graph = diagram(values, order)
            candidates, reasons = scan(graph, roles)
            tally.update(reasons)
            effort["orders"] += 1
            effort["row_reads"] += len(values)
            effort["interval_probes"] += sum(reasons.values())
            effort["original_gates"] += graph.rank()[0]
            useful = {c.key for c in candidates if c.saving > 0}
            if not useful:
                continue
            for k in sorted(useful):
                index.setdefault(k, []).append(len(tasks))
                if str(k) not in examples:
                    item = next(c for c in candidates if c.saving > 0 and c.key == k)
                    examples[str(k)] = {"table": row["table"], "width": n,
                                        "order": order, "region": asdict(item)}
            tasks.append((len(graph.nodes), candidates))
            savings.append(0)
    pool = sorted(index)
    words = {k: anf(3, k, roles) for k in pool}
    effort["emitted_gates"] = sum(len(p.gates) for p in words.values())
    for _ in range(min(len(pool), spec("M21")["capacity"])):
        scores, alternatives = [], {}
        for k in pool:
            if k in selected:
                continue
            keys = set(selected + [k])
            changes = {}
            for ix in index[k]:
                size, candidates = tasks[ix]
                changes[ix] = cover(size, candidates, keys)[0]
                effort["node_visits"] += size
                effort["interval_visits"] += len(candidates)
            marginal = sum(v-savings[i] for i, v in changes.items())
            scores.append((marginal, len(words[k].gates), k))
            alternatives[k] = changes
        gain, _, key = min(scores, key=lambda row: (-row[0], row[1], row[2]))
        selected.append(key)
        for i, v in alternatives[key].items():
            if v < savings[i]:
                raise ValueError("negative subgraph contribution")
            savings[i] = v
        rounds.append({"chosen": key, "extra": gain, "scores": scores})
    books = {"no_book": [], "learned": selected, "fixed": fixed_keys()}
    for seed in range(21100, 21116):
        books[str(seed)] = sorted(Random(seed).sample(pool, len(selected)))
    costs = {}
    for name, keys in books.items():
        improvement = sum(cover(size, cs, keys)[0] for size, cs in tasks)
        costs[name] = {"entries": len(keys), "saved": improvement,
                       "gate_sites": sum(len(anf(3, k, roles).gates) for k in keys)}
    check(sum(savings), costs["learned"]["saved"])
    return {"protocol": SUPPLEMENT, "effort": dict(effort), "tally": dict(tally),
            "training_costs": costs, "rounds": rounds, "books": books,
            "pool": pool, "examples": examples, "graphs_with_savings": len(tasks)}


if __name__ == "__main__":
    import sys
    sys.stdout.buffer.write(canonical(expand(original(), checked_roles(load_library())))+b"\n")

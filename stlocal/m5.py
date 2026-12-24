"""Search a shared nonlinear rule. Training never calls the transfer tasks."""
from hashlib import sha256
from itertools import combinations
from types import MappingProxyType

from .components import Component, assemble, load_library
from .evidence import canonical
from .m2 import certify, selection
from .logic import bits_of, Gate
from .m3 import benchmark, transfer
from .net import Cutoff
from .protocol import protocol
from .search import alphabet, contracts, search, word_at


BINARY = tuple(t for t in contracts() if t.family == "binary")


def score(row):
    return -row["coverage"], row["length_sum"], tuple(row["pair"])


def expand(word):
    """Charge negative controls literally in X, CX, CCX. No gate fusion."""
    out = []
    for gate in word:
        if gate.kind != "T":
            out.append(gate)
            continue
        a, b = (bits_of(v, 3) for v in gate.exchange)
        controls = [k for k in range(3) if a[k] == b[k]]
        if len(controls) != 2:
            raise ValueError("this expansion needs Hamming distance one")
        target = next(i for i in range(3) if i not in controls)
        flip = [Gate("X", (gate.ports[k],)) for k in controls if not a[k]]
        out.extend(flip)
        out.append(Gate("CCX", tuple(gate.ports[k] for k in [*controls, target])))
        out.extend(reversed(flip))
    return tuple(out)


def training():
    rules = protocol()["rules"]
    rows, stream = [], bytearray()
    for pair in combinations(range(rules["states"]), 2):
        ops, columns = search(BINARY, pair)
        offset = len(stream)
        selections, counts = {}, {}
        for t, column in zip(BINARY, columns):
            stream.extend(column)
            counts[t.name] = column.count(0)
            rank = column.find(0)
            if rank != -1:
                word = word_at(ops, rank)
                selections[t.name] = {"rank": rank, "word": [g.as_list() for g in word]}
        rows.append({"pair": pair, "offset": offset, "candidates": len(columns[0]),
                     "coverage": len(selections), "compatible": counts,
                     "length_sum": sum(len(s["word"]) for s in selections.values()),
                     "selected": selections})
    if len(rows) != rules["swaps"]:
        raise ValueError("rule inventory incomplete")
    return rows, bytes(stream)


def choose(rows, probes):
    """No fallback to an M2 nonlinear gate, even when a task is missing."""
    best = min(rows, key=score)
    fixed = load_library()
    lib = {k: fixed[k] for k in ("copy_A", "copy_B", "unary_AB_2", "unary_BA_2")}
    if any(g.kind not in ("X", "CX") for block in lib.values() for g in block.word):
        raise ValueError("unexpected nonlinear adapter")
    ops = alphabet(3, tuple(best["pair"]))
    size = best["candidates"]
    for j, t in enumerate(BINARY):
        offset = best["offset"] + j * size
        result = selection(t, ops, probes[offset:offset + size])
        if result is not None:
            if (result["rank"] != best["selected"][t.name]["rank"]
                    or result["word"] != best["selected"][t.name]["word"]):
                raise ValueError("bad winner")
            lib[t.name] = Component.checked(t.name, result)
    return best, MappingProxyType(lib)


def held_out(lib, task, pair):
    config = protocol()
    try:
        p = assemble(task, lib)
    except KeyError as e:
        return {"status": "missing", "role": str(e)}
    if any(g.kind == "CCX" or (g.kind == "T" and g.exchange != tuple(pair)) for g in p.gates):
        raise ValueError("unregistered nonlinear rule")
    try:
        tests = transfer(task, p, config["schedules"])
        streams = []
        policies = config["schedules"]
        for policy, inverse in zip(policies, policies[1:] + policies[:1]):
            row, _ = benchmark(task, lib, "resident", max(config["repetitions"]), policy, inverse)
            streams.append(row)
    except Cutoff as e:
        return {"status": "incomplete", "reason": str(e)}
    return {"status": "passed", "cases": len(tests), "certificate": sha256(canonical(tests)).hexdigest(),
            "gates": len(p.gates), "depth": p.net().depth, "streams": streams,
            "expanded_no_fusion": len(expand(p.gates))}


def artifacts():
    rows, probes = training()
    best, lib = choose(rows, probes)
    fixed = load_library()
    frozen = {"pair": best["pair"], "library": {name: block.fingerprint for name, block in lib.items()}}
    # Seal the choice before accessing any held-out definition.
    seal = sha256(canonical(frozen)).hexdigest()
    expanded = 0
    for task in BINARY:
        lowered = expand(lib[task.name].word)
        certify(task, lowered)
        expanded += len(lowered)
    holdout = {}
    for task in protocol()["transfer"]:
        test = held_out(lib, task, best["pair"])
        test["fixed_gates"] = len(assemble(task, fixed).gates)
        holdout[task] = test
    return {"training": rows, "assignments": len(probes), "decision": frozen,
            "decision_sha256": seal, "best_length_sum": best["length_sum"],
            "expanded_no_fusion": expanded,
            "ties": [r["pair"] for r in rows if score(r)[:2] == score(best)[:2]],
            "fixed_length_sum": sum(len(fixed[t.name].word) for t in BINARY),
            "holdout": holdout}, {"M5-probes.bin.gz": probes}

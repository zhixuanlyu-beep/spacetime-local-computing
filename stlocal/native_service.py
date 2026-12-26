"""Check context safety of the first native certificate of each function."""
from collections import Counter
from hashlib import sha256

from .evidence import canonical
from .logic import bit_rows
from .native import NativeIC, describe, reversible
from .native_search import ERRORS, POLICIES
from .net import Cutoff
from .paired import decode, expected, load_batch
from .resident import Resident


def digest(rows):
    return sha256(canonical(rows)).hexdigest()


def gates(n, mode, candidate, context, inputs, policy, backward, limits):
    p = reversible(n, candidate, mode, context)
    machine = Resident(p, len(inputs))
    base = load_batch(machine, inputs)
    space = machine.size+sum(k.bit_length() for k in machine.ends)
    if space > limits["service_space"]:
        raise Cutoff("batch storage")
    end, events, audit = machine.run(base, policy, limit=limits["service_work"])
    outputs = decode(machine, end)
    back, undo, _ = machine.run(end, backward, True, limit=limits["service_work"])
    if back != base:
        raise ValueError("native graph did not recover")
    return outputs, {"work": len(events), "inverse_work": len(undo), "space": space,
                     "loads": 1, "gates": machine.ng, "clean_returns": audit["clean_returns"],
                     "readout": audit["readout"]}


def ic(n, mode, engine, candidate, context, inputs, policy, backward, limits):
    forward = NativeIC(n, candidate, engine[-1], mode, context)
    reverse = NativeIC(n, candidate, engine[-1], mode, context, True)
    outputs = []
    total = undo = peak = 0
    for row in inputs:
        f = forward.run(row, policy=policy, live_limit=limits["service_space"],
                        limit=limits["service_work"])
        b = reverse.run(f.outputs, policy=backward, live_limit=limits["service_space"],
                        limit=limits["service_work"])
        if b.outputs != row:
            raise ValueError("IC did not recover")
        outputs.append(f.outputs)
        total += f.interactions
        undo += b.interactions
        peak = max(peak, f.peak)
    return tuple(outputs), {"work": total, "inverse_work": undo, "space": peak,
                            "loads": len(inputs), "cells": len(forward.kinds)-forward.outputs}


def replay(n, mode, engine, candidate, context, truth, limits):
    rows = tuple(bit_rows(n+1+int(bool(context))))
    wanted = tuple(expected(n, truth, r, context) for r in rows)
    orders = {}
    errors = {}
    wrong = None
    for policy, backward in zip(POLICIES, POLICIES[::-1]):
        try:
            if engine == "reversible":
                outputs, evidence = gates(n, mode, candidate, context, rows, policy, backward, limits)
            else:
                outputs, evidence = ic(n, mode, engine, candidate, context, rows, policy, backward, limits)
        except Cutoff as exc:
            errors[policy] = str(exc)
            continue
        except ValueError as exc:
            if str(exc) not in {*ERRORS, "IC did not recover", "native graph did not recover",
                                "dirty work bit at reuse"}:
                raise
            errors[policy] = str(exc)
            continue
        if outputs != wanted:
            errors[policy] = "context"
            continue
        mapping = dict(zip(rows, outputs, strict=True))
        mistakes = sum(mapping[mapping[x]] != x for x in rows)
        if wrong is not None and wrong != mistakes:
            raise ValueError("inconsistent negative control")
        wrong = mistakes
        orders[policy] = {**evidence, "digest": digest(outputs)}
    return {"rows": len(rows), "orders": orders, "errors": errors, "wrong_order": wrong}


def serve(n, mode, engine, witnesses, cfg):
    limits = cfg["limits"]
    served, raw, rejected = [], {}, {}
    totals = Counter()
    for truth, candidate in sorted(witnesses.items()):
        cases = {}
        for label in limits["contexts"]:
            context = None if label == "alone" else label
            entry = replay(n, mode, engine, candidate, context, truth, limits)
            cases[label] = entry
            if entry["errors"]:
                rejected.setdefault(str(truth), {})[label] = entry["errors"]
                continue
            totals["batches"] += 1
            totals["rows"] += entry["rows"]
            totals["wrong_order"] += entry["wrong_order"]
            fifo = entry["orders"]["fifo"]
            totals["peak"] = max(totals["peak"], fifo["space"])
            for key in ("work", "inverse_work", "loads", "clean_returns", "cells", "gates"):
                if key in fifo:
                    totals[key] += fifo[key]
        if str(truth) not in rejected:
            served.append(truth)
        raw[str(truth)] = {"core": describe(candidate, engine), "contexts": cases}
    return {"served": served, "rejected": rejected, "fifo": dict(totals)}, raw

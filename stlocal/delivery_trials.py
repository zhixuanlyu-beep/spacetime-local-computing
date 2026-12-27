"""Drive sealed candidates on the M49 successor. No search or replacement."""
from collections import Counter
from functools import lru_cache
from hashlib import sha256

from .delivery_chain import Accumulator, ChainIC
from .delivery_domain import recover, signature
from .edition import spec
from .evidence import check, parse
from .logic import bit_rows, bits_of
from .native_search import ERRORS, POLICIES
from .net import Cutoff
from .protocol import ROOT


def successor(cfg):
    data = (ROOT/"experiments/m49_successor.json").read_bytes()
    check(sha256(data).hexdigest(), cfg["context_sha256"])
    context = parse(data)
    check(sorted(x for row in context["streams"] for x in row), list(range(16)))
    if any(len(row) != 4 for row in context["streams"]):
        raise ValueError("invalid stream length")
    return context


def inputs(streams):
    for tape in streams:
        prefix = tuple(v for x in tape for v in bits_of(x, 4))
        for seed in bit_rows(3):
            yield prefix+seed


def desired(truth, data, inverse=False):
    """Terminal oracle used by the checker only."""
    y, z, w = data[-3:]
    for j in (reversed(range(0, len(data)-3, 4)) if inverse else range(0, len(data)-3, 4)):
        a, b, c, d = data[j:j+4]
        value = truth >> (8*a+4*b+2*c+d) & 1
        if inverse:
            w ^= y if z else d
            z ^= y & b
            y ^= value
        else:
            y ^= value
            z ^= y & b
            w ^= y if z else d
    return data[:-3]+(y, z, w)


@lru_cache(maxsize=2048)
def vectors(truth, streams):
    rows = tuple(inputs(streams))
    given = tuple(desired(truth, row) for row in rows)
    if any(desired(truth, y, True) != x for x, y in zip(rows, given, strict=True)):
        raise ArithmeticError("invalid control")
    wrong_order = sum(desired(truth, y) != x for x, y in zip(rows, given, strict=True))
    return rows, given, wrong_order


def ic_run(net, row, policy, limits, bill, key):
    trace, audit = [], {}
    try:
        result = net.run(row, policy=policy, limit=limits["service_work"],
                         live_limit=limits["service_space"], trace=trace, meter=audit)
    except Cutoff as exc:
        return str(exc)
    except ValueError as exc:
        if str(exc) not in ERRORS:
            raise
        return str(exc)
    finally:
        bill[key] += len(trace)
        bill[key+"_loads"] += 1
        bill[key+"_initial"] += len(net.kinds)-net.outputs
        bill[key+"_peak"] = max(bill[key+"_peak"], audit["peak"])
    if len(trace) != result.interactions or audit["peak"] != result.peak:
        raise ValueError("incomplete interaction meter")
    return result.outputs


def ic_pair(machines, row, policy, other, limits, bill):
    a, b = machines
    out = ic_run(a, row, policy, limits, bill, "forward")
    back = None if isinstance(out, str) else ic_run(b, out, other, limits, bill, "reverse")
    return out, back


def gate_pair(m, row, policy, other, limits, bill):
    start = m.load(row)
    final, before, forward = m.run(start, policy, limit=limits["service_work"])
    out = m.outputs(final)
    back, undo, _ = m.run(final, other, True, limit=limits["service_work"])
    if back != start:
        raise ValueError("failed to recover actual tape, cursors and workspace")
    bill["forward"] += len(before)
    bill["reverse"] += len(undo)
    bill["forward_loads"] += 1
    bill["reverse_loads"] += 0  # existing final state
    bill["clean"] += forward["clean_returns"]
    bill["gate_firings_each_way"] += m.ng*m.count
    bill["lane_returns_each_way"] += m.program.width*m.count
    return out, back.data[m.program.scratch:]


def connect_pair(group, program, count):
    _, mode, engine = group.split("/")
    if engine != "reversible":
        machines = tuple(ChainIC(4, program, engine[-1], mode, count, inv) for inv in (False, True))
        a, b = machines
        return machines, ic_pair, {"forward_cells": len(a.kinds)-a.outputs,
                                   "reverse_cells": len(b.kinds)-b.outputs, "copies": count}
    m = Accumulator(program, count)
    return m, gate_pair, m.resources()


def evaluate_batch(group, program, truth, streams, limits):
    streams = tuple(map(tuple, streams))
    count = len(streams[0])
    if not count or any(len(row) != count for row in streams):
        raise ValueError("unequal lengths")
    net, run, units = connect_pair(group, program, count)
    size = units.get("data_bits", 0)+units.get("cursor_bits", 0)
    if size > limits["service_space"]:
        raise Cutoff("accumulator budget")
    rows, target, wrong_order = vectors(truth, streams)
    trials = {}
    for policy, other in zip(POLICIES, POLICIES[::-1]):
        bill = Counter()
        if size:
            bill.update(forward_peak=size, reverse_peak=size)
        results, errors, recovery, missing = [], [], [], []
        witness = None
        for j, (row, need) in enumerate(zip(rows, target, strict=True)):
            out, back = run(net, row, policy, other, limits, bill)
            results.append((out, back))
            if out != need:
                errors.append(j)
            if back is None:
                missing.append(j)
            elif back != row:
                recovery.append(j)
            if witness is None and (out != need or back != row):
                witness = {"index": j, "input": row, "expected": need, "output": out, "recovered": back}
        trials[policy] = {"charges": dict(bill), "outputs": signature(results),
                          "wrong": errors, "missing": missing, "bad_return": recovery, "witness": witness}
    passed = (not any(t["witness"] for t in trials.values())
              and len({t["outputs"] for t in trials.values()}) == 1)
    return {"passed": passed, "orders": trials, "wrong_order": wrong_order, "length": count,
            "loads_per_order": len(rows), "installed": units}


def serve(group, program, truth, cfg, context):
    first = evaluate_batch(group, program, truth, [[x] for x in range(16)], cfg["limits"])
    stream = (evaluate_batch(group, program, truth, context["streams"], cfg["limits"])
              if first["passed"] else None)
    return {"truth": truth, "validation": first, "service": stream}


def check_one(group, entry, cfg, context):
    engine = group.split("/")[-1]
    actual = recover(entry, engine, cfg["n"])
    return serve(group, actual, entry["observation"][0], cfg, context)


def audit(group, panel):
    cfg = spec("M49")
    context = successor(cfg)
    chosen = sorted({i for order in panel["orders"].values() for _, i in order["first"].values()})
    return {str(i): check_one(group, panel["rows"][str(i)], cfg, context) for i in chosen}

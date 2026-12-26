"""Run all native candidates, including every failed probe, with two schedulers."""
from collections import Counter
from hashlib import sha256

from .evidence import canonical
from .logic import bit_rows
from .native import NativeIC, describe, population, reversible
from .net import Cutoff


ERRORS = {"residual bare cycle": "B", "garbage or wrong cell accounting": "G",
          "missing or aliased output": "A", "undecodable IC output": "U"}
POLICIES = ("fifo", "lifo")


def classify(n, sequences):
    """Preserve order disagreement even if neither realization passes."""
    if len(sequences) != 2 or not all(len(s) == 2 << n for s in sequences):
        raise ValueError("partial probe set")
    if sequences[0] != sequences[1]:
        return None, "orders"
    code = sequences[0]
    for char in code:
        if char not in "01":
            return None, char
    if any(a == b for a, b in zip(code[::2], code[1::2])):
        return None, "target"
    return sum((b == "1") << i for i, b in enumerate(code[::2])), "ok"


def probe(n, candidate, engine, mode, samples, limits):
    clock = limits["per_probe_work"]
    space = limits["per_probe_space"]
    gates = engine == "reversible"
    if gates:
        p = reversible(n, candidate, mode)
        net = p.net()
        initial = len(p.gates)
        if p.width > space or initial > clock:
            raise Cutoff("gate bound too small to enumerate this domain")
    else:
        ic = NativeIC(n, candidate, engine[-1], mode)
        initial = len(ic.kinds)-ic.outputs
    readings, tariffs = [], []
    for policy in POLICIES:
        symbols = []
        work = max_steps = 0
        peak = p.width if gates else initial
        for row in samples:
            if gates:
                state = net.load(p.frame(row[:n], row[n:]))
                result = net.run(state, policy, limit=clock)
                out = result.final.bits
                steps = len(result.order)
                if any(out[n:-1]):
                    symbols.append("W")
                else:
                    symbols.append(str(out[-1]) if out[:n] == row[:n] else "X")
            else:
                events, meter = [], {}
                try:
                    info = ic.run(row, limit=clock, live_limit=space, trace=events, policy=policy, meter=meter)
                except Cutoff as exc:
                    symbols.append("T" if "interaction" in str(exc) else "S")
                except ValueError as exc:
                    if str(exc) not in ERRORS:
                        raise
                    symbols.append(ERRORS[str(exc)])
                else:
                    if info.peak != meter["peak"]:
                        raise ValueError("inconsistent live-cell peak")
                    if info.interactions != len(events):
                        raise ValueError("incomplete IC audit")
                    symbols.append(str(info.outputs[-1]) if info.outputs[:n] == row[:n] else "X")
                peak = max(peak, meter["peak"])
                steps = len(events)
            work += steps
            max_steps = max(max_steps, steps)
        readings.append("".join(symbols))
        tariffs.append((work, max_steps, peak))
    truth, status = classify(n, readings)
    return [truth, status, initial, *readings, *tariffs]


def discover(n, mode, engine, cfg):
    inputs = tuple(bit_rows(n+1))
    first, witnesses = {}, {}
    rows = []
    syntax = sha256()
    lengths, counts, totals = Counter(), Counter(), Counter()
    symbols = Counter()
    failures = {}
    for size, candidate in population(n, mode, engine, cfg):
        rank = len(rows)+1
        encoding = describe(candidate, engine)
        syntax.update(canonical(encoding)+b"\n")
        row = probe(n, candidate, engine, mode, inputs, cfg["limits"])
        truth, status, initial = row[:3]
        if truth is not None:
            if truth not in first:
                first[truth] = rank
                witnesses[truth] = candidate
                failures.setdefault("first_valid", {"rank": rank, "program": encoding})
            counts[str(truth)] += 1
        elif status not in failures:
            failures[status] = {"rank": rank, "program": encoding, "outcomes": row[3:5]}
        totals[status] += 1
        lengths[str(size)] += 1
        symbols.update(row[3]+row[4])
        rows.append(row)
    actual = len(rows)
    size = 1 << (1 << n)
    if actual < max(cfg["limits"]["budgets"][str(n)]):
        raise ValueError("unpaired primary budget")
    work = {}
    for i, policy in enumerate(POLICIES, 5):
        work[policy] = {"actions": sum(r[i][0] for r in rows), "max_actions": max(r[i][1] for r in rows),
                        "max_space": max(r[i][2] for r in rows)}
    summary = {"candidates": actual, "probes_per_order": actual*len(inputs),
               "lengths": dict(lengths), "verdicts": dict(totals), "symbols": dict(symbols),
               "core_sha256": syntax.hexdigest(), "material": sum(r[2] for r in rows),
               "max_material": max(r[2] for r in rows), "work": work,
               "first": [first.get(i) for i in range(size)], "frequency": dict(counts),
               "covered": sorted(first), "missing": sorted(set(range(size))-first.keys()),
               "examples": failures}
    return summary, rows, witnesses

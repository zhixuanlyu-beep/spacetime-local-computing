"""Bounded common grammar discovery, composition and repeat service on actual nets."""
from collections import Counter
from hashlib import sha256
from math import comb, prod

from .components import load_library
from .edition import spec
from .evidence import canonical, check
from .interaction import LABELS
from .logic import bit_rows
from .net import Cutoff
from .paired import (BooleanIC, MASKS, candidates, decode, expected, load_batch, planes,
                     prepare, reference, reversible)


def bound(size, limit):
    if size > limit:
        raise Cutoff("reversible storage budget")


def discovery_probe(n, word, inputs, expected_rows, engine, library, limits):
    """Compile without access to expected outputs. Keep every probe for valid candidates."""
    trace, measurements, observed = sha256(), [], []
    try:
        if engine == "reversible":
            program = reversible(n, word, library)
            net = program.net()
            bound(program.width, limits["native_space"])
        else:
            circuit = BooleanIC(n, word, engine[-1])
        for x in inputs:
            if engine == "reversible":
                start = net.load(program.frame(x[:n], x[n:]))
                result = net.run(start, "fifo", outputs=program.outputs, limit=limits["native_work"])
                out = result.final.bits
                check(out[n:-1], (0,)*program.scratch)
                observed.append(out[:n]+out[-1:])
                measurements.append((len(result.order), program.width, result.readable, net.depth))
                transcript = result.order
            else:
                transcript = []
                result = circuit.run(x, trace=transcript, policy="fifo", limit=limits["native_work"],
                                     live_limit=limits["native_space"])
                observed.append(result.outputs)
                measurements.append(result.vector())
            trace.update(canonical(transcript)+b"\n")
    except Cutoff as error:
        return {"status": "limit", "reason": str(error), "completed": len(measurements)}
    check(observed, expected_rows)
    return {"status": "complete", "readout": sha256(canonical(observed)).hexdigest(),
            "trace": trace.hexdigest(), "costs": measurements}


def discover(n, cfg, library):
    source, limits = cfg["source"], cfg["limits"]
    check(source["ops"], list(MASKS))
    size = 1 << (1 << n)
    inputs = tuple(bit_rows(n+1))
    engines = limits["engines"]
    first = {e: [None]*size for e in engines}
    unavailable = {e: [] for e in engines}
    population, census, programs = [], {}, {}
    laws = {e: Counter() for e in engines}
    for k in source["lengths"]:
        before = len(population)
        raw = prod(len(MASKS)*comb(i, 2) for i in range(n, n+k))
        for word in candidates(n, k, source["ops"]):
            truth = planes(n, word)
            scalar = sum(reference(word, x) << j for j, x in enumerate(bit_rows(n)))
            check(truth, scalar)
            expected_rows = tuple(expected(n, truth, x) for x in inputs)
            rank = len(population)+1
            programs.setdefault(truth, word)
            probes = {}
            for e in engines:
                evidence = discovery_probe(n, word, inputs, expected_rows, e, library, limits)
                probes[e] = evidence
                if evidence["status"] != "complete":
                    unavailable[e].append(rank)
                    continue
                if first[e][truth] is None:
                    first[e][truth] = rank
                laws[e]["probes"] += len(inputs)
                for values in evidence["costs"]:
                    if e == "reversible":
                        work, space, _, _ = values
                    else:
                        _, work, space, _, *interactions = values
                        check(sum(interactions), work)
                        laws[e]["created_including_load"] += values[3]
                    laws[e]["work"] += work
                    laws[e]["max_space"] = max(laws[e]["max_space"], space)
                    laws[e]["max_work"] = max(laws[e]["max_work"], work)
            population.append({"rank": rank, "program": word, "truth": truth, "engines": probes})
        accepted = len(population)-before
        census[str(k)] = {"generated": raw, "discarded": raw-accepted, "evaluated": accepted}
    curves = []
    for prefix in sorted({*limits["prefix_candidates"], len(population)}):
        take = min(prefix, len(population))
        curves.append({"cap": prefix, "candidates": take, "probe_budget": take*len(inputs),
                       "covered": {e: sum(i is not None and i <= take for i in first[e]) for e in engines}})
    return ({"census": census, "curve": curves, "first": first, "limits_hit": unavailable,
             "work": {e: dict(d) for e, d in laws.items()}, "truth_tables": size,
             "realized": sorted(programs), "uncovered": sorted(set(range(size))-programs.keys()),
             "same_first_rank": all(r == first[engines[0]] for r in first.values())},
            population, programs)


def ic_batch(device, rows, policy, limits, evidence):
    costs, outputs, traces = [], [], []
    for bits in rows:
        path = []
        r = device.run(bits, trace=path, policy=policy, limit=limits["native_work"],
                       live_limit=limits["native_space"])
        outputs.append(r.outputs)
        costs.append(r.vector())
        traces.append(path)
    summary = {"initial_cells": costs[0][0], "loads": len(rows),
               "work": sum(v[1] for v in costs), "peak_cells": max(v[2] for v in costs),
               "created_including_load": sum(v[3] for v in costs), "final_cells_each": device.outputs,
               "rules": [sum(v[i+4] for v in costs) for i in range(len(LABELS))],
               "trace": sha256(canonical(traces)).hexdigest()}
    if evidence:
        summary["first_trace"] = traces[0]
    check(sum(summary["rules"]), summary["work"])
    return tuple(outputs), summary


def service(n, word, truth, context, engine, library, limits, representative):
    rows = tuple(bit_rows(n+1+int(bool(context))))
    want = tuple(expected(n, truth, x, context) for x in rows)
    device = prepare(n, word, rows, engine, library, context)
    if engine != "reversible":
        undo = BooleanIC(n, word, engine[-1], context, inverse=True)
    audits = {}
    for order in limits["orders"]:
        other = "lifo" if order == "fifo" else "fifo"
        if engine == "reversible":
            start = load_batch(device, rows)
            bits = device.size + sum(h.bit_length() for h in device.ends)
            bound(bits, limits["native_space"])
            end, steps, audit = device.run(start, order, limit=limits["native_work"])
            outputs = decode(device, end)
            original, reverse, _ = device.run(end, other, True, limit=limits["native_work"])
            if start != original:
                raise ValueError("native inverse failed")
            stats = {"loads": 1, "installed_gates": device.ng, "data_bits": device.size,
                     "cursor_bits": bits-device.size, "work": len(steps), "inverse_work": len(reverse),
                     "gate_events": device.ng*len(rows), "returns": device.program.width*len(rows),
                     "trace": sha256(canonical(steps)).hexdigest(),
                     "inverse_trace": sha256(canonical(reverse)).hexdigest(), **audit}
            check(stats["gate_events"]+stats["returns"], stats["work"])
            if representative:
                stats["batch_trace"] = steps
                stats["reverse_trace"] = reverse
        else:
            outputs, stats = ic_batch(device, rows, order, limits, representative)
            restored, back = ic_batch(undo, outputs, other, limits, representative)
            check(restored, rows)
            stats["inverse_work"] = back["work"]
            stats["inverse"] = back
        check(outputs, want)
        stats["output_digest"] = sha256(canonical(outputs)).hexdigest()
        # Every possible intermediate state is another member of the same
        # input batch. Compose the observed map with itself as a negative control.
        mapping = dict(zip(rows, outputs, strict=True))
        stats["wrong_order_failures"] = sum(mapping[out] != x for x, out in mapping.items())
        check(len(set(outputs)), len(rows))
        audits[order] = stats
    return {"status": "complete", "rows": len(rows), "orders": audits}


def compare_service(n, programs, library, cfg):
    limits = cfg["limits"]
    counts = {e: Counter() for e in limits["engines"]}
    failures, examples = [], {}
    for truth, word in programs.items():
        for context in (None, "and", "xor"):
            case = f"{truth}/{context or 'alone'}"
            entry = {"program": word, "truth": truth, "context": context, "engines": {}}
            for engine in limits["engines"]:
                try:
                    result = service(n, word, truth, context, engine, library, limits,
                                     truth == next(iter(programs)))
                except Cutoff as err:
                    failures.append([case, engine, str(err)])
                    entry["engines"][engine] = {"status": "limit", "reason": str(err)}
                    continue
                entry["engines"][engine] = result
                tally = counts[engine]
                fifo = result["orders"]["fifo"]
                tally["batches"] += 1
                tally["rows"] += result["rows"]
                tally["forward_work"] += fifo["work"]
                tally["diagnostic_inverse_work"] += fifo["inverse_work"]
                tally["loads"] += fifo["loads"]
                tally["wrong_order_failures"] += fifo["wrong_order_failures"]
                if engine == "reversible":
                    for field in ("gate_events", "returns", "installed_gates", "clean_returns"):
                        tally[field] += fifo[field]
                    for field in ("data_bits", "cursor_bits", "depth"):
                        tally["max_"+field] = max(tally["max_"+field], fifo[field])
                else:
                    tally["peak_cells"] = max(tally["peak_cells"], fifo["peak_cells"])
                    tally["created_including_load"] += fifo["created_including_load"]
                if not context:
                    check(fifo["wrong_order_failures"], 0)
            examples[case] = entry
    return {"engines": {e: dict(v) for e, v in counts.items()}, "failures": failures}, examples


def artifacts():
    cfg = spec("M22")
    library = load_library()
    results, raw = {}, {}
    for n in cfg["source"]["widths"]:
        table, evidence, programs = discover(n, cfg, library)
        batches, runs = compare_service(n, programs, library, cfg)
        results[str(n)] = {"discovery": table, "service": batches}
        raw[str(n)] = {"candidates": evidence, "batches": runs}
    identical = all(b["discovery"]["same_first_rank"] and not b["service"]["failures"]
                    and not any(b["discovery"]["limits_hit"].values()) for b in results.values())
    return ({"widths": results, "same_finite_coverage": identical, "ic_rule_order": LABELS,
             "coverage_advantage": False if identical else None},
            {"M22-paired.json.gz": canonical(raw)})

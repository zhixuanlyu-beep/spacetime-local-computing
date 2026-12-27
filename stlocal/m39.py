"""M39. Compose terminal-only mode guesses and certify mixed readout graphs."""
from collections import Counter
import gzip
from hashlib import sha256
import sys

from .active_grade import grade, identity
from .boolean import checked_roles
from .components import load_library
from .edition import spec
from .evidence import canonical, check, parse
from .m38 import archive as mixed_guesses
from .mode_batch import blind, preparation, targets
from .mode_checks import certify_bundle, orbit
from .mode_circuit import compile_bundle, layout, local_step
from .observer_checks import certify
from .observer_circuit import compile_device
from .protocol import ROOT
from .spectral_observer import reference

FROZEN = "b756cdba39ddce21ae9da0bae90c6bb4ff594d22b135500607bb7d94a4638f0c"
METRICS = ("gates", "depth", "contacts", "cursor_bits", "wires", "temporary", "state", "cache",
           "accumulator", "preparation_x", "rows_per_order", "dirty_round_trips")


def archive():
    raw = gzip.decompress((ROOT / "experiments/m39_guesses.json.gz").read_bytes())
    check(sha256(raw).hexdigest(), FROZEN)
    return parse(raw)


def tables_for(batch, name, view, modes):
    return tuple(batch[name][k][view]["machine"] for k in modes)


def seal(data):
    return sha256(canonical(data)).hexdigest()


def projection(rows, minimal):
    """Show which minimal state every reachable tuple implements."""
    labels = {0: 0}
    for i, row in enumerate(rows):
        entry = minimal[labels[i]]
        if tuple(row[0]) != tuple(entry[0]):
            raise ArithmeticError("readout mismatch")
        for u in (1, 2):
            if labels.setdefault(row[u], entry[u]) != entry[u]:
                raise ArithmeticError("inconsistent mixed arrow")
    if set(labels.values()) != set(range(len(minimal))):
        raise ArithmeticError("projection not onto")
    return [labels[i] for i in range(len(rows))]


def bill(trials):
    return {k: sum(t[k] for t in trials) for k in ("queries", "symbols", "requests")}


def store(programs, program, costs):
    word = [g.as_list() for g in program.gates]
    key = seal([program.width, program.scratch, word])
    if key not in programs:
        programs[key] = {"width": program.width, "scratch": program.scratch, "word": word}
    return {"graph": key, **costs}


def inspect(name, view, batch, reference_by_mode, mixed, cfg, roles, programs, unit):
    limits = cfg["limits"]
    estimates = [batch[name][k][view] for k in cfg["modes"]]
    grades = [grade(batch[name][k][view], ref.get("tables", {}).get(view))
              for k, ref in reference_by_mode.items()]
    baseline = mixed[name][view][cfg["policy"]]
    record = {"acquisition": bill(estimates), "z_acquisition": bill([baseline]),
              "z_limit": baseline.get("limit"), "mode_grades": grades}
    if any(g["result"] != "exact" for g in grades):
        return dict(record, failure="mode")
    tables = tables_for(batch, name, view, cfg["modes"])
    sizes = list(map(len, tables))
    record["sizes"] = sizes
    lanes = layout(tables, "cache")
    record["denominator"] = lanes.den
    if max(sizes) > limits["max_compile_states"] or lanes.den.bit_length() > limits["numerator_bits"]:
        return dict(record, failure="hardware limit")
    # This is the entire input to the compiler. Product traversal comes later.
    devices = {style: compile_bundle(tables, style, roles) for style in cfg["implementations"]}
    units = []
    for t in tables:
        key = seal([lanes.mode_den, t])
        if key not in unit:
            # Also exhaust all padded state numbers of each transition, outside the orbit.
            unit[key] = {style: certify(local_step(t, style == "cache", lanes.mode_den, roles), roles)
                         for style in cfg["implementations"]}
        units.append(key)
    try:
        states, rows, table = orbit(tables, limits["tuples"])
    except OverflowError:
        return dict(record, failure="product limit")
    labels = projection(rows, table)
    record.update(tuples=len(states), minimal=len(table), behavior=identity(view, table),
                  projection=seal([states, labels]), components=units, z_grade=grade(baseline, table))
    if "limit" not in baseline and record["z_grade"]["result"] != "exact":
        raise ArithmeticError("M38 disagreement")
    costs = {}
    for style, device in devices.items():
        cert = certify_bundle(device, roles, states, rows)
        costs[style] = store(programs, device.program, cert)
    if len(table) <= limits["max_compile_states"]:
        whole = compile_device(table, lanes.den, roles)
        costs["direct"] = store(programs, whole.program, {**certify(whole, roles), "cache": 0})
    return dict(record, costs=costs)


def improvement(left, right):
    a, b = [(left[x], right[x]) for x in ("gates", "wires")]
    return a[0] <= a[1] and b[0] <= b[1] and (a[0] < a[1] or b[0] < b[1])


def summarize(cases, cfg):
    panels = {}
    for name, lo, hi in (("small", 1, 256), ("medium", 257, 512), ("large", 513, 65536),
                         ("all", 1, 65536)):
        rows = [row for row in cases.values() if lo <= row.get("minimal", 0) <= hi]
        summary = {"settings": len(rows), "distinct": len({r["behavior"] for r in rows}),
                   "max_part": max((max(r["sizes"]) for r in rows), default=0),
                   "sum_parts": sum(sum(r["sizes"]) for r in rows),
                   "sum_tuples": sum(r["tuples"] for r in rows),
                   "sum_minimal": sum(r["minimal"] for r in rows),
                   "z_limits": sum(r["z_limit"] is not None for r in rows)}
        for method in ("acquisition", "z_acquisition"):
            summary[method] = bill([r[method] for r in rows])
        for style in (*cfg["implementations"], "direct"):
            costs = [r["costs"][style] for r in rows if style in r["costs"]]
            if costs:
                summary[style] = {k: sum(c[k] for c in costs) for k in METRICS}
                summary[style].update(graphs=len({c["graph"] for c in costs}), settings=len(costs))
        if rows:
            summary["cache_less_work"] = sum(r["costs"]["cache"]["gates"] <
                                             r["costs"]["recompute"]["gates"] for r in rows)
            summary["cache_more_wires"] = sum(r["costs"]["cache"]["wires"] >
                                              r["costs"]["recompute"]["wires"] for r in rows)
        if name == "small":
            summary["wins"] = {method: sum(improvement(r["costs"][method], r["costs"]["direct"])
                                           for r in rows) for method in cfg["implementations"]}
        panels[name] = summary
    return panels


def artifacts():
    cfg, batch, mixed = spec("M39"), archive(), mixed_guesses()["held"]
    check(batch, blind())
    roles = checked_roles(load_library())
    cases, programs, units = {}, {}, {}
    for name, pair in targets():
        refs = {k: reference(preparation(pair, k), cfg["limits"]["reference"], cfg["views"])
                for k in cfg["modes"]}
        for view in cfg["views"]:
            key = name+"/"+view
            cases[key] = inspect(name, view, batch, refs, mixed, cfg, roles, programs, units)
        print("M39 verified", name, file=sys.stderr, flush=True)
    panels = summarize(cases, cfg)
    failures = {k: r["failure"] for k, r in cases.items() if "failure" in r}
    report = {"frozen": FROZEN, "groups": panels, "failures": failures,
              "modes": dict(Counter(g["result"] for r in cases.values() for g in r["mode_grades"])),
              "programs": len(programs), "distinct_units": len(units),
              "large_pass": not failures and panels["large"]["settings"] == 20,
              "medium_pass": not failures and panels["medium"]["settings"] == 8,
              "replace_small": {k: v == 8 and not failures for k, v in panels["small"]["wins"].items()}}
    evidence = {"cases": cases, "programs": programs, "mode_certificates": units}
    return report, {"M39-bundles.json.gz": canonical(evidence)}

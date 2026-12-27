"""M42. Compile mixed-only predictors by decomposing signed observation orbits."""
from collections import Counter

from .active_grade import identity
from .boolean import checked_roles
from .components import load_library
from .edition import spec
from .evidence import canonical, check
from .m39 import store
from .m40 import FIELDS, PUBLIC, compare, exported, references
from .m41 import archive
from .mode_batch import targets
from .predictive_checks import certify
from .predictive_proof import certify_model
from .signed_basis import Bound, discover
from .signed_checks import embedding, validate
from .signed_circuit import compile_graph

CALIBRATION = "z/01/keep/none/joint"


def build(model, view, limits, roles):
    """Lower the learned model before any all-state validation or price comparison."""
    try:
        basis = discover(model, limits)
    except Bound as exc:
        return {"status": str(exc)}, None, None
    validate(model, basis)
    if max(x["bits"] for x in basis["blocks"]) > limits["numerator_bits"]:
        return {"status": "precision"}, basis, None
    graph = compile_graph(basis, model["scale"], PUBLIC[view], roles)
    cost = {"wires": graph.program.width, "gates": len(graph.program.gates)}
    if cost["wires"] > limits["wires"] or cost["gates"] > limits["events"]:
        return {"status": "budget", **cost}, basis, None
    return {"status": "compiled"}, basis, graph


def grade(key, view, trial, table, prior, bundle, limits, roles, programs):
    model = trial["model"]
    status, basis, graph = build(model, view, limits, roles)
    behavior = identity(view, table)
    check([behavior, behavior], [prior["behavior"], bundle["behavior"]])
    proof, numeric = certify_model(trial, table)
    check(proof["result"], "exact")
    check(proof["minor"], prior["grades"]["repair128"]["minor"])
    if graph is not None:
        circuits = certify(graph, roles, embedding(model, basis, numeric))
        status.update(store(programs, graph.program, circuits))
    earlier = {k: {field: costs[field] for field in FIELDS} for k, costs in bundle["costs"].items()}
    if prior["hardware"]["status"] == "compiled":
        earlier["linear"] = {k: prior["hardware"][k] for k in FIELDS}
    return {"behavior": behavior, "setting": key, "minimal": len(table), "rank": proof["rank"],
            "output_den": PUBLIC[view], "basis": basis, "hardware": status,
            "previous": {k: prior["hardware"][k] for k in ("status", "wires", "gates")},
            "earlier": earlier}


def summary(rows):
    good = [r for r in rows if r["hardware"]["status"] == "compiled"]
    bases = [r["basis"] for r in rows if r["basis"] is not None]
    work = [r["hardware"] for r in good]
    return {"count": len(rows), "distinct": len({r["behavior"] for r in rows}),
            "deployed": len(good), "distinct_compiled": len({r["behavior"] for r in good}),
            "outcomes": dict(Counter(r["hardware"]["status"] for r in rows)),
            "orders": sorted(Counter(b["order"] for b in bases).items()),
            "conjugates": sorted(Counter(len(b["conjugators"]) for b in bases).items()),
            "rank_tight": sum(len(b["rows"]) == b["rank"] for b in bases),
            "orbit_limit": sum(b["unsplit"] is None for b in bases),
            "smaller": sum(b["unsplit"] is None or len(b["rows"]) < b["unsplit"] for b in bases),
            "total_rows": sum(len(b["rows"]) for b in bases),
            "graphs": len({v["graph"] for v in work}),
            "hardware": {field: sum(v[field] for v in work) for field in FIELDS},
            "worst": {k: max((v[k] for v in work), default=0) for k in ("gates", "wires")},
            "breakdown": {k: sum(v["breakdown"][k] for v in work)
                          for k in ("readout", "unconditional", "controlled")},
            "comparison": {k: compare(good, k) for k in ("linear", "cache", "recompute", "direct")}}


def artifacts():
    cfg, batch = spec("M42"), archive()
    prior = exported("M41", "M41-dependency.json.gz")["cases"]
    bundle = exported("M39", "M39-bundles.json.gz")["cases"]
    roles = checked_roles(load_library())
    cases, programs = {}, {}
    for name, pair in targets():
        for view, table in references(pair, cfg["limits"]["tuples"]):
            key = name+"/"+view
            trial = batch[key]["repair128"]["trial"]
            cases[key] = grade(key, view, trial, table, prior[key], bundle[key],
                               cfg["limits"], roles, programs)
    check(sorted(cases), sorted(batch))
    by_behavior = {}
    for name, case in sorted(cases.items()):
        by_behavior.setdefault(case["behavior"], name)
    base = cases[CALIBRATION]["behavior"]
    panels = {"all": list(cases), "calibration": [CALIBRATION],
              "other_settings": sorted(set(cases)-{CALIBRATION}),
              "other_behaviors": [name for signature, name in by_behavior.items() if signature != base],
              "target": [k for k, v in cases.items() if v["previous"]["status"] == "budget"]}
    groups = {k: summary([cases[n] for n in names]) for k, names in panels.items()}
    report = {"groups": groups, "target_pass": groups["target"]["deployed"] == 4,
              "all_pass": groups["all"]["deployed"] == 36, "calibration": CALIBRATION}
    return report, {"M42-switches.json.gz": canonical({"cases": cases, "programs": programs})}

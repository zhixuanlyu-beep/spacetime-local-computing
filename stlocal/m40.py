"""M40. Mixed-only linear observations, full Hankel rank and arithmetic gates."""
from collections import Counter
import gzip
from hashlib import sha256
import sys

from .active_grade import identity
from .boolean import checked_roles
from .components import load_library
from .edition import spec
from .evidence import canonical, check, parse, path_for
from .m39 import improvement, store
from .mode_batch import preparation, targets
from .mode_checks import orbit
from .predictive_batch import blind
from .predictive_checks import certify
from .predictive_circuit import compile_predictor
from .predictive_proof import certify_model
from .protocol import ROOT
from .spectral_observer import reference

FROZEN = "7ef0d258d8d7c7bdf847bb3fb230c7a08e96642d6aedcf3e7dee571f9d6f57f5"
# Wire formats of the M39 public interface, fixed independently of each graph.
PUBLIC = {"joint": 16, "p": 8, "g": 8}
FIELDS = ("wires", "gates", "depth", "contacts", "cursor_bits", "preparation_x",
          "state", "temporary", "accumulator", "rows_per_order")


def archive():
    raw = gzip.decompress((ROOT/"experiments/m40_guesses.json.gz").read_bytes())
    check(sha256(raw).hexdigest(), FROZEN)
    return parse(raw)


def exported(stage, filename):
    path = path_for(stage)
    raw = gzip.decompress((path.parent/filename).read_bytes())
    check(sha256(raw).hexdigest(), parse(path.read_bytes())["raw_sha256"][filename])
    return parse(raw)


def references(pair, bound):
    parts = [reference(preparation(pair, f"k{k}"), 8192, PUBLIC)["tables"] for k in range(4)]
    for view in PUBLIC:
        tables = [p[view] for p in parts]
        yield view, orbit(tables, bound)[2]


def assess(trial, table):
    certificate, embedding = certify_model(trial, table)
    return {**certificate, **{k: trial[k] for k in ("queries", "symbols", "requests", "longest")}}, embedding


def hardware(trial, embedding, view, limits, roles, programs):
    if embedding is None:
        return {"status": "unverified"}
    model = trial["model"]
    if max(model["scale"], PUBLIC[view]).bit_length() > limits["numerator_bits"]:
        return {"status": "precision"}
    device = compile_predictor(model, PUBLIC[view], roles)
    size = {"gates": len(device.program.gates), "wires": device.program.width}
    if size["gates"] > limits["events"] or size["wires"] > limits["wires"]:
        return {"status": "budget", **size}
    costs = certify(device, roles, embedding)
    return {"status": "compiled", **store(programs, device.program, costs)}


def evaluate(key, table, trials, cfg, roles, programs, baseline):
    view = key.split("/")[-1]
    behavior = identity(view, table)
    check([behavior, len(table), PUBLIC[view]],
          [baseline["behavior"], baseline["minimal"], baseline["denominator"]])
    case = {"minimal": len(table), "behavior": behavior, "output_den": PUBLIC[view],
            "grades": {}, "earlier": {k: baseline[k] for k in ("z_acquisition", "acquisition")}}
    for d in cfg["depths"]:
        trial = trials[str(d)]
        result, data = assess(trial, table)
        case["grades"][str(d)] = result
        if d == cfg["primary_depth"]:
            case["hardware"] = hardware(trial, data, view, cfg["limits"], roles, programs)
    for k, cost in baseline["costs"].items():
        case["earlier"][k] = {m: cost[m] for m in FIELDS}
    return case


def measure(rows, depth):
    grades = [r["grades"][depth] for r in rows]
    counts = Counter(g.get("reason", g["result"]) for g in grades)
    ranks = Counter(g["rank"] for g in grades if g["result"] == "exact")
    return {"outcomes": dict(counts), "rank_histogram": sorted(ranks.items()),
            "exact_distinct": len({r["behavior"] for r in rows if r["grades"][depth]["result"] == "exact"}),
            "equations": sum(g.get("equations", 0) for g in grades),
            "longest": max((g["longest"] for g in grades), default=0),
            **{k: sum(g[k] for g in grades) for k in ("queries", "symbols", "requests")}}


def compare(rows, style):
    pairs = [(r["hardware"], r["earlier"][style]) for r in rows if style in r["earlier"]]
    return {"count": len(pairs), "wins": sum(improvement(*p) for p in pairs),
            "losses": sum(improvement(b, a) for a, b in pairs),
            "fewer_gates": sum(a["gates"] < b["gates"] for a, b in pairs),
            "fewer_wires": sum(a["wires"] < b["wires"] for a, b in pairs),
            "linear": {k: sum(a[k] for a, _ in pairs) for k in FIELDS},
            "earlier": {k: sum(b[k] for _, b in pairs) for k in FIELDS}}


def panel(rows, cfg):
    implemented = [r for r in rows if r["hardware"]["status"] == "compiled"]
    return {"settings": len(rows), "distinct": len({r["behavior"] for r in rows}),
            "methods": {str(k): measure(rows, str(k)) for k in cfg["depths"]},
            "acquisition": {k: {m: sum(r["earlier"][k][m] for r in rows) for m in ("queries", "symbols")}
                            for k in ("acquisition", "z_acquisition")},
            "hardware": dict(Counter(r["hardware"]["status"] for r in rows)),
            "comparison": {style: compare(implemented, style) for style in ("cache", "recompute", "direct")}}


def artifacts():
    cfg, guesses = spec("M40"), archive()
    check(guesses, blind())
    baselines = exported("M39", "M39-bundles.json.gz")["cases"]
    roles = checked_roles(load_library())
    cases, programs = {}, {}
    for name, pair in targets():
        for view, table in references(pair, cfg["limits"]["tuples"]):
            key = name+"/"+view
            cases[key] = evaluate(key, table, guesses[key], cfg, roles, programs, baselines[key])
        print("M40 verified", name, flush=True, file=sys.stderr)
    check(sorted(cases), sorted(guesses))
    groups = {g: panel([r for r in cases.values() if lo <= r["minimal"] <= hi], cfg)
              for g, lo, hi in (("large", 513, 65536), ("other", 1, 512), ("all", 1, 65536))}
    outcomes = groups["large"]["methods"][str(cfg["primary_depth"])]["outcomes"]
    report = {"frozen": FROZEN, "programs": len(programs), "groups": groups,
              "large_pass": outcomes == {"exact": 20}, "primary": cfg["primary_depth"]}
    return report, {"M40-predictors.json.gz": canonical({"cases": cases, "programs": programs})}

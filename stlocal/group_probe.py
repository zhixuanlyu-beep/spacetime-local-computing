"""Replay one real M36 service stream and expose costs and a chosen task's wiring."""
import argparse
import gzip
from hashlib import sha256
import json

from .bundles import Chunk
from .components import Program
from .edition import IDS, spec
from .evidence import check, parse, path_for
from .group_service import Schedule, execute
from .logic import Gate
from .m36 import SEALED, bill
from .protocol import ROOT


def recover(saved, run):
    """Recover the precise prefix and suffix program IDs used by the installer."""
    catalog = []
    for p in saved+run["programs"]:
        word = tuple(map(Gate.parse, p["word"]))
        catalog.append(Program(p["inputs"], p["private"], p["outputs"], word,
                               tuple(tuple(w) for w in p["witnesses"])))
    plans = []
    for row in run["tape"]:
        bindings = []
        for i, sources, targets, role, macro in row["forward"]:
            if type(i) is not int or not 0 <= i < len(catalog):
                raise ValueError("bad catalog key")
            c = Chunk(catalog[i], tuple(sources), tuple(targets), macro)
            check(c.role, role)
            bindings.append((i, c))
        plans.append(Schedule(int(row["truth"], 16), row["parent"], tuple(bindings), row["checked"]))
    return tuple(catalog), plans


def query(cohort, capacity, *, book="learned", policy="adaptive", repeat=False,
          price=1, training=False, task=0):
    cfg = spec("M36")
    limits = cfg["limits"]
    if (cohort not in [p["name"] for p in cfg["cohorts"]] or book not in ("learned", "no_book")
            or type(capacity) is not int or capacity not in limits["capacity"]
            or type(price) is not int or price not in limits["prices"]
            or type(task) is not int or not 0 <= task < limits["functions_per_half"]):
        raise ValueError("unregistered experiment")
    path = path_for("M36")
    doc = parse(path.read_bytes())
    check(doc["protocol"], IDS["M36"])
    prefix = (ROOT/"experiments/m36_prefix.json").read_bytes()
    check(sha256(prefix).hexdigest(), SEALED)
    check(doc["result"]["seal"], SEALED)
    name = "M36-groups.json.gz"
    raw = gzip.decompress((path.parent/name).read_bytes())
    check(sha256(raw).hexdigest(), doc["raw_sha256"][name])
    ref = doc["result"]["cohorts"][cohort]
    data = parse(raw)[cohort]
    method = "groups/"+book
    case = "repeat" if repeat else "unseen"
    pool, key = data["sets"][case], str(capacity)
    candidates = pool[method]["policies"][key]
    if policy not in candidates:
        raise ValueError("unavailable policy for this book")
    choice = candidates[policy]
    entry = pool[method]["runs"][choice["run"]]
    first = data["prefix"][method]
    predictions = parse(prefix)["prefix"][cohort]["decisions"][method]["policies"][key]
    active = () if policy in ("cold", "adaptive_cold") else predictions[
        "history" if policy == "adaptive" else policy]["keep"]
    check(active, entry["service"]["keep"])
    programs, plans = recover(first["programs"], entry)
    ran = execute(method, programs, plans, limits, active, capacity)
    check(ran, entry["service"])
    fee = doc["result"]["training"]+ref[case]["scan"] if training else 0
    scores = bill(data["prefix"], pool, key, price, fee)
    cheapest = min((cost, tag, rule) for (tag, rule), cost in scores.items()
                   if not tag.startswith(("groups/", "parts/")))
    components = {"prefix": first["service"]["base"], "suffix": ran["base"],
                  "planning": price*(first["planner"]+choice["planner"]),
                  "selection": price*choice["selector"], "training": fee if book == "learned" else 0}
    total = scores[method, policy]
    check(sum(components.values()), total)
    job = plans[task]
    return {"cohort": cohort, "case": case, "price": price, "training": training,
            "method": method, "policy": policy, "capacity": capacity, "sites": ran["sites"],
            "bill": components, "total": total, "best_whole_in_hindsight": cheapest,
            "gap_to_whole": total-cheapest[0],
            "relaxed_suffix_only": pool[method]["relaxed"]["suffix"],
            "replayed_jobs": ran["jobs"], "suffix_calls": ran["calls"], "hits": ran["hits"],
            "productive_bundle_hits": ran["roles"].get("bundle_forward_hits", 0),
            "productive_macro_hits": ran["roles"].get("macro_forward_hits", 0),
            "task": task, "table": f"0x{job.truth:016x}", "parent_work_bits": job.work,
            "forward": [{"id": i, "role": c.role, "resident": i in active, "sources": c.sources,
                         "targets": c.targets, "gates": len(c.program.gates)} for i, c in job.forward],
            "inverse_ids": [i for i, c, inverse in job.commands() if inverse]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohort", choices=("formula", "routed", "uniform"))
    parser.add_argument("capacity", type=int, choices=(31, 62, 124))
    parser.add_argument("--book", choices=("learned", "no_book"), default="learned")
    parser.add_argument("--policy", default="adaptive", choices=(
        "adaptive", "adaptive_cold", "cold", "history", "ban_bundle", "ban_macro"))
    parser.add_argument("--task", type=int, choices=range(8), default=0)
    parser.add_argument("--price", type=int, choices=(0, 1, 4), default=1)
    parser.add_argument("--repeat", action="store_true")
    parser.add_argument("--training", action="store_true")
    try:
        print(json.dumps(query(**vars(parser.parse_args(argv))), indent=2))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

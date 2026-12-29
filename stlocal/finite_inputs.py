"""M57. Precommitted seed derivation, fresh held-out samples and immutable call descriptions."""
from hashlib import sha256
from random import Random
import sys

from .boolean import checked_roles
from .bundles import choose, verify_layout
from .components import load_library
from .edition import spec
from .evidence import canonical, check, parse
from .finite_store import label
from .forecast import compile_table, prior
from .group_forecast import exclude_old, sample
from .m36 import program
from .m50 import inputs
from .protocol import ROOT

FILES = ("stlocal/finite_store.py", "stlocal/finite_trial.py",
         "stlocal/finite_inputs.py", "experiments/m57.json")
LOCK = ROOT/"experiments/m57_seal.json"


def seal():
    digests = {name: sha256((ROOT/name).read_bytes()).hexdigest() for name in FILES}
    base = "".join(digests.values())
    return {"files": digests, "root": sha256(base.encode("ascii")).hexdigest()}


def generator(root, key):
    return Random(int(sha256((root+"/"+key).encode("ascii")).hexdigest(), 16))


def order(root, case, kind):
    a, b = list(range(8)), list(range(8, 16))
    rng = generator(root, case+"/prefix")
    jobs = []
    for _ in range(8):
        run = a.copy()
        rng.shuffle(run)
        jobs.extend(run)
    rng = generator(root, case+"/"+kind)
    for _ in range(8 if kind == "runs" else 16):
        run = a+b if kind == "return" else b.copy()
        rng.shuffle(run)
        if kind == "pairs":
            jobs.extend(v for v in run for _ in range(2))
        elif kind == "runs":
            lengths = [1, 1, 2, 2, 4, 4, 8, 10]
            rng.shuffle(lengths)
            jobs.extend(v for v, n in zip(run, lengths, strict=True) for _ in range(n))
        elif kind == "return":
            jobs.extend(run)
        else:
            raise ValueError("unknown request sequence")
    check(len(jobs), 320)
    return jobs


def fixed_material():
    archived, head = inputs(spec("M50")["primary"])
    old = (ROOT/"experiments/m21_library.json").read_bytes()
    check(sha256(old).hexdigest(), spec_previous()["prior"])
    seen = prior(6, parse(old))
    exclude_old(spec("M36"), seen)
    check(len(seen), head["excluded"])
    for family, case in archived.items():
        for item in head["prefix"][family]["rows"]+case["unseen"]:
            seen.add((6, int(item["canonical"], 16)))
    check(len(seen), head["excluded"]+48)
    check(sum(head["training"].values()), 359978)
    return seen, head["books"]


def spec_previous():
    from .order_mining import SUPPLEMENT
    old = (ROOT/"experiments/m21_orders.json").read_bytes()
    check(sha256(old).hexdigest(), SUPPLEMENT)
    return parse(old)


def draw(cfg, root, seen):
    orders = {}
    for fold in cfg["folds"]:
        cases = [fold+"/"+family for family in cfg["families"]]
        sources = {case: generator(root, case+"/tables") for case in cases}
        for case in cases:
            orders[case] = {"tables": [], "draws": [],
                            "orders": {k: order(root, case, k) for k in cfg["orders"]}}
        for _ in range(2):
            for case in cases:
                tables, stats = sample(case.split("/")[1], sources[case], cfg["limits"], seen)
                orders[case]["tables"].extend(tables)
                orders[case]["draws"].append(stats)
    return orders


def recipe(blocks, truth, grouped, whole, limits, register):
    plan = choose(6, blocks, limits, mode="greedy" if grouped else "plain")
    check(verify_layout(6, blocks, plan.chunks, truth), 128)
    if len(blocks) > 63:
        raise ValueError("decision graph exceeds the six-variable bound")
    nodes = []
    for chunk in plan.chunks:
        p = chunk.program
        if not 1 <= len(p.gates) <= limits["temporary"]:
            raise ValueError("outside temporary capacity")
        desc = program(p)
        key = f"{label(canonical(desc)):016x}"
        if register.setdefault(key, desc) != desc:
            raise ValueError("program label ambiguous in this corpus")
        nodes.append([key, list(chunk.sources), list(chunk.targets),
                      "whole" if whole else chunk.role])
    return dict(parent=len(blocks)-1, plan=sum(v for _, v in plan.effort),
                forward=nodes, primitive=sum(len(b.program.gates) for b in blocks))


def compile_one(item, cfg, roles, books, register):
    n, truth, orbit = item
    versions, note = compile_table(n, truth, roles, books)
    row = dict(truth=note["table"], canonical=f"{orbit:016x}", scan=note["scan"],
               order=note["order"], choice=note["whole"]["shortest"]["choice"])
    row["macros"] = [[r["start"], r["end"], r["key"], *r["wires"]]
                     for r in note["covers"]["learned"]["regions"]]
    row["methods"] = {}
    for name in cfg["methods"]:
        seq = versions[name.replace("groups/", "parts/")]
        row["methods"][name] = recipe(seq, truth, name.startswith("groups/"),
                                      name == "shortest", cfg["limits"], register)
    return row


def generate():
    cfg = spec("M57")
    frozen = parse(LOCK.read_bytes())
    check(seal(), frozen)
    seen, books = fixed_material()
    old = sorted(f"{v:016x}" for n, v in seen if n == 6)
    cases = draw(cfg, frozen["root"], seen)
    roles = checked_roles(load_library())
    catalog = {}
    for case, data in cases.items():
        data["tables"] = [compile_one(item, cfg, roles, books, catalog) for item in data["tables"]]
        print("M57 lowered", case, len(catalog), flush=True, file=sys.stderr)
    return {"seed": frozen["root"], "previous": old, "book": books["learned"],
            "cases": cases, "programs": catalog}

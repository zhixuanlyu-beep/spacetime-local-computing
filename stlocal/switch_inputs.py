"""M63. Deterministic exclusions, programs and request draws after policy freeze."""
from hashlib import sha256

from .boolean import checked_roles
from .components import load_library
from .edition import spec
from .evidence import canonical, check, parse
from .finite_inputs import compile_one, generator
from .group_forecast import sample
from .m57 import material
from .protocol import ROOT

FILES = ("stlocal/switch_store.py", "stlocal/switch_oracle.py", "stlocal/switch_inputs.py",
         "stlocal/finite_store.py", "stlocal/finite_trial.py", "stlocal/finite_inputs.py",
         "experiments/m57_programs.json.gz", "experiments/m63.json")
LOCK = ROOT/"experiments/m63_seal.json"


def seal():
    hashes = {name: sha256((ROOT/name).read_bytes()).hexdigest() for name in FILES}
    return {"files": hashes, "root": sha256(canonical(hashes)).hexdigest()}


def segment(rng, kind, n):
    if n <= 0 or kind not in ("pairs", "runs", "return", "rotation"):
        raise ValueError("invalid request block")
    values = []
    if kind == "rotation":
        round_ = list(range(8, 12))
        rng.shuffle(round_)
        return (round_*((n+3)//4))[:n]
    while len(values) < n:
        items = list(range(16)) if kind == "return" else list(range(8, 16))
        rng.shuffle(items)
        if kind == "runs":
            counts = [1, 1, 2, 2, 4, 4, 8, 10]
            rng.shuffle(counts)
        else:
            counts = [2 if kind == "pairs" else 1]*len(items)
        values.extend(x for x, k in zip(items, counts, strict=True) for _ in range(k))
    return values[:n]


def streams(cfg, root, case):
    rng = generator(root, case+"/prefix")
    prefix = []
    for _ in range(8):
        items = list(range(8))
        rng.shuffle(items)
        prefix.extend(items)
    orders = {}
    for name, blocks in cfg["orders"].items():
        rng = generator(root, case+"/"+name)
        orders[name] = prefix+[t for kind, n in blocks for t in segment(rng, kind, n)]
        if len(orders[name]) != 320:
            raise ArithmeticError("incomplete stream")
    return orders


def generate():
    cfg = spec("M63")
    bound = parse(LOCK.read_bytes())
    check(seal(), bound)
    root = bound["root"]
    old = material()
    seen = {(6, int(truth, 16)) for truth in old["previous"]}
    for row in old["cases"].values():
        seen.update((6, int(t["canonical"], 16)) for t in row["tables"])
    check(len(seen), 229)
    excluded = sorted(f"{x:016x}" for n, x in seen)
    roles = checked_roles(load_library())
    books = {"no_book": [], "learned": old["book"]}
    settings = {"methods": ["shortest"], "limits": spec("M57")["limits"]}
    limits = {**cfg["limits"], "functions_per_half": 16}
    cases, programs = {}, {}
    for fold in cfg["folds"]:
        for family in cfg["families"]:
            case = fold+"/"+family
            tables, draws = sample(family, generator(root, case+"/tables"), limits, seen)
            cases[case] = {"tables": [compile_one(t, settings, roles, books, programs) for t in tables],
                           "draws": draws, "orders": streams(cfg, root, case)}
    check(len(seen), 325)
    return {"seed": root, "excluded": excluded, "cases": cases, "programs": programs}

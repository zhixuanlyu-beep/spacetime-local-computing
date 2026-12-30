"""New M63 follow-up draw. No input from the previous selection results."""
from hashlib import sha256

from .boolean import checked_roles
from .components import load_library
from .edition import spec
from .evidence import canonical, check, parse
from .finite_inputs import compile_one, generator
from .group_forecast import sample
from .m57 import material as library
from .m63 import material
from .protocol import ROOT
from .switch_inputs import segment, streams

LOCK = ROOT/"experiments/m63_burst_seal.json"
FILES = ("experiments/m63_burst.json", "stlocal/burst_inputs.py", "stlocal/burst_store.py",
         "stlocal/promise_bound.py", "stlocal/switch_store.py", "stlocal/switch_inputs.py",
         "experiments/m63_seal.json", "experiments/m63_programs.json.gz")


def seal():
    ids = {p: sha256((ROOT/p).read_bytes()).hexdigest() for p in FILES}
    return {"files": ids, "root": sha256(canonical(ids)).hexdigest()}


def draw():
    check(seal(), parse(LOCK.read_bytes()))
    root, cfg = seal()["root"], spec("M63")
    previous = material()
    seen = {(6, int(v, 16)) for v in previous["excluded"]}
    seen.update((6, int(t["canonical"], 16)) for c in previous["cases"].values() for t in c["tables"])
    check(len(seen), 325)
    old = sorted(f"{x:016x}" for n, x in seen)
    roles = checked_roles(load_library())
    books = {"no_book": [], "learned": library()["book"]}
    settings = {"methods": ["shortest"], "limits": spec("M57")["limits"]}
    limits = {**cfg["limits"], "functions_per_half": 16}
    cases, programs = {}, {}
    for fold in cfg["folds"]:
        for family in cfg["families"]:
            case = fold+"/"+family
            tables, draws = sample(family, generator(root, case+"/tables"), limits, seen)
            paths = streams(cfg, root, case)
            rng = generator(root, case+"/jitter")
            schedule = paths["pairs"][:64]
            blocks = []
            while len(schedule) < 320:
                n = min(320-len(schedule), rng.randint(8, 40))
                kind = "return" if len(blocks) % 2 else "pairs"
                schedule.extend(segment(rng, kind, n))
                blocks.append([kind, n])
            paths["jitter"] = schedule
            cases[case] = {"orders": paths, "jitter": blocks, "draws": draws,
                           "tables": [compile_one(t, settings, roles, books, programs) for t in tables]}
    check(len(seen), 421)
    return {"excluded": old, "seed": root, "cases": cases, "programs": programs}

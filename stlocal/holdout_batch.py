"""Acquire and lower M48 model candidates without importing a device grader."""
from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
import gzip
from hashlib import sha256
from multiprocessing import get_context
import sys

from .boolean import checked_roles
from .components import load_library
from .edition import spec
from .evidence import canonical
from .holdout_compile import lower
from .holdout_fit import attempt
from .holdout_sensor import CHALLENGE, apparatus, challenge, configurations
from .protocol import ROOT

FREEZE = ROOT/"experiments/m48_candidates.json.gz"


def acquire(name):
    cfg = spec("M48")
    limits = cfg["limits"]
    roles = checked_roles(load_library())
    if name == CHALLENGE:
        ask, clear = challenge()
        views = {"p": None}
    else:
        ask, clear = apparatus(name, cfg)
        views = cfg["denominators"]
    answers, cases = {}, {}
    for view, grid in views.items():
        runs = {}
        for policy, (budget, active) in cfg["learners"].items():
            result, transcript = attempt(lambda w: ask(w, view), limits, budget, active)
            digest = result["trial"]["transcript"]
            if answers.setdefault(digest, transcript) != transcript:
                raise ArithmeticError("transcript digest mismatch")
            runs[policy] = result
        target = runs[cfg["primary"]]["trial"]
        denominator = grid or target.get("model", {}).get("scale", 1)
        plans, _ = lower(target, denominator, limits, spec("M47")["limits"], roles)
        key = CHALLENGE if name == CHALLENGE else name+"/"+view
        cases[key] = {"learners": runs, "plans": plans, "denominator": denominator}
    clear()
    print("M48 sealed candidates", name, file=sys.stderr, flush=True)
    return cases, answers


def blind(workers=1):
    cfg = spec("M48")
    names = [*configurations(cfg), CHALLENGE]
    if workers > 1:
        with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn")) as pool:
            results = list(pool.map(acquire, names))
    else:
        results = map(acquire, names)
    cases, answers = {}, {}
    for items, cache in results:
        if cases.keys() & items.keys():
            raise ValueError("duplicate observation")
        cases.update(items)
        answers.update(cache)
    return {"cases": cases, "answers": answers}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--freeze", action="store_true")
    args = parser.parse_args()
    raw = canonical(blind(args.workers))
    if args.freeze:
        with FREEZE.open("xb") as out:
            out.write(gzip.compress(raw, mtime=0))
    elif raw != gzip.decompress(FREEZE.read_bytes()):
        raise ArithmeticError("different candidates")
    print("sha256", sha256(raw).hexdigest())


if __name__ == "__main__":
    main()

"""M20 prefix preparation and sealing. This module never constructs a test stream."""
from collections import Counter
from hashlib import sha256
from itertools import chain
from random import Random

from .allocation import Layout, allocate
from .deployment import execute, structural_cost
from .edition import spec
from .evidence import canonical, check
from .m19 import checkpoint
from .selection import selected
from .templates import challenge_bank, compile_bank, stream


def digest(obj):
    return sha256(canonical(obj)).hexdigest()


def setup():
    cfg, baseline = spec("M20"), spec("M17")
    known = checkpoint("M17", spec("M19")["checkpoints"]["M17"])
    _, lib, parts, _, _ = selected()
    bank = challenge_bank()
    aligned, catalogs, record = compile_bank(chain.from_iterable(bank.values()), lib, parts)
    for key, value in record.items():
        check(value, known["compilation"][key])
    limits = cfg["limits"]
    check([limits[k] for k in ("test", "gate_sites", "placements", "temporary", "period", "methods")],
          [max(baseline["jobs"]), baseline["limits"]["gate_budgets"], baseline["limits"]["placements"],
           baseline["limits"]["temporary_gate_sites"], baseline["limits"]["period"], list(catalogs)])
    return cfg, baseline, bank, aligned, catalogs


def seeded(shared, seed, length, hot):
    rng = Random(seed)
    pairs = [(rng.randrange(2), rng.randrange(8)) for _ in range(length)]
    return tuple(shared[hot if force == 0 else index] for force, index in pairs)


def prefixes(bank, size):
    shared = bank["shared"]
    hot = seeded(shared, 20341, size, 0)
    return {"hot": hot, "swap": hot, "cycle": bank["mixed"], "different": bank["mixed"],
            "common_parts": (shared[0], shared[7])}


def demand(tasks):
    return Counter(k for t in tasks for k, _ in t.operations())


def layouts(cfg, base, method, catalog):
    sizes = tuple(len(r.program.gates) for r in catalog)
    prices = tuple(structural_cost(r) for r in catalog)
    span = base["limits"]["cell_span"][method]
    for cap in cfg["limits"]["gate_sites"]:
        for rule in cfg["limits"]["shapes"]:
            for seed in cfg["limits"]["placements"] if rule == "direct" else (None,):
                label = f"{cap}/{rule}"
                if rule == "direct":
                    label += "/"+("id" if seed is None else str(seed))
                yield label, Layout(sizes, prices, cap, span, rule, seed)


def tape(tasks):
    return [[t.plan.index, t.bits, t.target] for t in tasks]


def train(cfg, base, bank, aligned, catalogs):
    length, test = (cfg["limits"][key] for key in ("prefix", "test"))
    if test % length:
        raise ValueError("non-integral forecast multiplier")
    records = {}
    schedules = prefixes(bank, length)
    check(sorted(schedules), sorted(set(cfg["streams"])-{"types"}))
    for name, sample in schedules.items():
        methods = {}
        for method, library in catalogs.items():
            jobs = stream(sample, aligned, method, length)
            prefix, out = execute(jobs, library, base)
            counts = demand(jobs)
            fixed = {label: allocate(model, counts, test//length)
                     for label, model in layouts(cfg, base, method, library)}
            methods[method] = {"counts": sorted(counts.items()), "decisions": fixed,
                               "prefix_cold": prefix, "observations": digest(out)}
        records[name] = {"tape": tape(jobs), "policies": methods}
    check(records["hot"], records["swap"])
    check(records["cycle"], records["different"])
    return {"stage": "M20", "protocol": digest(cfg), "prefixes": records}


if __name__ == "__main__":
    import sys
    sys.stdout.buffer.write(canonical(train(*setup()))+b"\n")

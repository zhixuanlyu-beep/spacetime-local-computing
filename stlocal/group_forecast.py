"""M36 material and decisions available before drawing any new tasks."""
from collections import Counter
from functools import lru_cache
import gzip
from hashlib import sha256
from random import Random

from .boolean import checked_roles
from .bundles import choose, installation
from .components import load_library
from .deployment import structural_cost
from .edition import spec
from .evidence import canonical, check, parse, path_for
from .forecast import compile_table, draw, prior
from .group_service import bind, catalog
from .logic import bit_rows
from .m21 import libraries, training_effort
from .m26 import SEALED
from .mining import fresh
from .protocol import ROOT


def select(programs, counts, capacity, scale, banned=()):
    """M26 packed forecast. Check the optimum again by suffix recursion."""
    if (not programs or set(counts) != set(range(len(programs))) or min(counts.values()) < 1
            or not set(banned) <= set(counts) or capacity <= 0 or scale < 1):
        raise ValueError("invalid prefix")
    calls = sum(counts.values())*scale
    size = [len(p.gates) for p in programs]
    if not all(size):
        raise ValueError("empty program")
    states = {0: (0, ())}
    steps = 0
    for k, p in enumerate(programs):
        if k in banned:
            continue
        price = calls - (counts[k]*scale-1)*installation(p)
        for width, (value, keys) in tuple(states.items()):
            steps += 1
            total = width+size[k]
            if total > capacity:
                continue
            new = value+price, keys+(k,)
            if total not in states or new < states[total]:
                states[total] = new
    actual = min((v+(calls if ks else 0), w, ks) for w, (v, ks) in states.items())
    fees = [structural_cost(r) for r in catalog(programs)]

    @lru_cache(None)
    def alternate(i, free):
        if i == len(programs):
            return 0, 0, ()
        a = alternate(i+1, free)
        if i in banned or size[i] > free:
            return a
        value, used, labels = alternate(i+1, free-size[i])
        saving = (counts[i]*scale-1)*fees[i]-calls
        return min(a, (value-saving, used+size[i], (i,)+labels))

    delta, cost, ids = alternate(0, capacity)
    check(actual, min((0, 0, ()), (delta+calls, cost, ids)))
    fee, weight, keep = actual
    effort = {"initial_counters": len(programs), "reads_and_increments": 2*sum(counts.values()),
              "scores": len(counts), "extensions": steps, "terminal": len(states),
              "copies": len(keep)}
    return {"keep": keep, "sites": weight, "saving": -fee,
            "effort": effort, "selector": sum(effort.values())}


def compile_tasks(items, cfg, roles, books):
    methods = {k: [] for k in cfg["methods"]}
    notes = []
    for n, truth, canonical_id in items:
        variants, row = compile_table(n, truth, roles, books)
        row["canonical"] = f"{canonical_id:016x}"
        notes.append(row)
        for name, seq in methods.items():
            seq.append((truth, variants[name.replace("groups/", "parts/")]))
    return methods, notes


def initial(method, tasks, limits):
    n = limits["width"]
    grouped = method.startswith("groups/")
    mode = "greedy" if grouped else "plain"
    layouts = [choose(n, b, limits, mode=mode) for _, b in tasks]
    programs, plans = bind(n, tasks, layouts)
    counts = Counter(k for p in plans for k, _, _ in p.commands())
    mult, rest = divmod(limits["prefix"], len(plans))
    scale, remainder = divmod(limits["test"], limits["prefix"])
    if rest or remainder:
        raise ValueError("nonintegral workload")
    counts = Counter({k: v*mult for k, v in counts.items()})
    banned = {"history": ()}
    if grouped:
        banned["ban_bundle"] = tuple(k for k, p in enumerate(programs) if p.output_count > 1)
        if method == "groups/learned":
            banned["ban_macro"] = tuple(sorted({k for job in plans for k, c in job.forward
                                                if c.macro is not None}))
    policies = {str(cap): {kind: select(programs, counts, cap, scale, exclude)
                           for kind, exclude in banned.items()} for cap in limits["capacity"]}
    info = {"layouts": [layout.stats() for layout in layouts],
            "catalog": [{**r.record(), "outputs": r.program.output_count} for r in catalog(programs)],
            "tape": [p.record() for p in plans], "counts": [counts[i] for i in range(len(counts))],
            "exclude": banned, "policies": policies}
    return info, (tasks, layouts, programs, plans)


def routed(rng):
    choices = [rng.randrange(6) for _ in range(4)]
    value = 0
    for j, (i, k, a, b, c, d) in enumerate(bit_rows(6)):
        idx = 2*i+k
        x, y = ((a, b), (c, d), (a, c), (b, d))[idx]
        op = choices[idx]
        out = (x & y, x | y, x ^ y)[op % 3] ^ int(op >= 3)
        value |= out << j
    return value


def sample(name, rng, limits, seen):
    if name == "routed":
        return fresh(limits["width"], limits["functions_per_half"], seen, lambda: routed(rng))
    return draw(name, rng, limits, seen)


def exclude_old(cfg, seen):
    earlier = (ROOT / "experiments/m26_prefix.json").read_bytes()
    check(sha256(earlier).hexdigest(), SEALED)
    head = parse(earlier)["prefix"]
    data = gzip.decompress((path_for("M26").parent / "M26-service.json.gz").read_bytes())
    check(sha256(data).hexdigest(), cfg["prior_raw"])
    for name, archive in parse(data).items():
        for item in head[name]["rows"]+archive["unseen"]:
            seen.add((cfg["limits"]["width"], int(item["canonical"], 16)))


def prepare():
    cfg = spec("M36")
    limits = cfg["limits"]
    roles = checked_roles(load_library())
    original, trained = libraries(roles)
    books = {name: trained["books"][name] for name in ("no_book", "learned")}
    seen = prior(limits["width"], original)
    exclude_old(cfg, seen)
    public = {"excluded": len(seen), "books": books, "training": training_effort(trained, original),
              "prefix": {}}
    private = {}
    for case in cfg["cohorts"]:
        name = case["name"]
        rng = Random(case["seed"])
        items, draws = sample(name, rng, limits, seen)
        tasks, notes = compile_tasks(items, cfg, roles, books)
        known, state = {}, {}
        for tag, seq in tasks.items():
            known[tag], state[tag] = initial(tag, seq, limits)
        public["prefix"][name] = {"rows": notes, "draws": draws, "decisions": known}
        private[name] = (rng, state)
    return public, (private, roles, seen)


if __name__ == "__main__":
    import sys
    sys.stdout.buffer.write(canonical(prepare()[0])+b"\n")

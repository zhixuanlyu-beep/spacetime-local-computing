"""Coverage and exact gate costs under three same-alphabet compilers."""
from collections import Counter
from hashlib import sha256
from random import Random

from .boolean import anf, checked_roles, monomials, optimize
from .components import load_library
from .edition import spec
from .evidence import canonical, check, parse, path_for
from .logic import bit_rows
from .m15 import fuse, manifest, term_from
from .motifs import invoke, recipes
from .resident import Resident
from .synthesis import search


def integer(bits):
    return sum(b << j for j, b in enumerate(reversed(bits)))


def fresh(width):
    def comparison(x):
        n = width//2
        left = integer(x[:n])
        right = integer(x[n:n*2])
        return left < right or (width % 2 and x[-1] and left == right)

    def selector(x):
        offset = 2 + integer(x[:2])
        selected = x[offset] if offset < width else 0
        return selected ^ (x[6] if width == 7 else 0)

    tests = {"comparison": comparison, "selector": selector,
             "adjacent": lambda x: any(a & b for a, b in zip(x, x[1:]+x[:1])),
             "mod_three": lambda x: sum(x) % 3 == 0}
    result = {key: sum(int(f(x)) << j for j, x in enumerate(bit_rows(width)))
              for key, f in tests.items()}
    result["dense"] = Random(601600+width).getrandbits(1 << width)
    return result


def observe(truth, program):
    dev = Resident(program, 1)
    if any(g.kind not in ("X", "CX", "CCX") for g in program.gates):
        raise ValueError("changed gate alphabet")
    trials, ones = 0, 0
    baseline = None
    for j, inputs in enumerate(bit_rows(program.inputs)):
        for target in (0, 1):
            bit, audit = invoke(dev, inputs, target)
            check(bit, target ^ ((truth >> j) & 1))
            if baseline is None:
                baseline = audit
            if baseline != audit:
                raise ValueError("input-dependent timing on a static graph")
            trials += 1
            if not target:
                ones |= bit << j
    check(ones, truth)
    return {"trials": trials, "gates": dev.ng, "scratch": program.scratch,
            "depth": baseline["depth"], "first_read": baseline["readout"][0],
            "execution_events": dev.ng + program.width,
            "counts": dict(Counter(g.kind for g in program.gates))}


def verify_sources(n, truth, terms, ds):
    for i, row in enumerate(bit_rows(n)):
        target = (truth >> i) & 1
        polynomial = sum(all(row[k] for k in t) for t in terms) % 2
        check([polynomial] + [d.evaluate(row) for d in ds], [target] * (1+len(ds)))


def programs(n, truth, term, catalog, library, roles):
    first, best, effort = optimize(n, truth)
    terms = monomials(n, truth)
    verify_sources(n, truth, terms, (first, best))
    methods = {"anf": anf(n, truth, roles), "ordered": first.compile(roles),
               "best_order": best.compile(roles)}
    if term is not None:
        methods["dictionary"] = fuse(term, catalog, library)
    return methods, {"anf_coefficient_xors": n*(1 << (n-1)), "anf_terms": len(terms),
                     "best_order": best.order, "best_nodes": len(best.nodes),
                     "first_nodes": len(first.nodes), **effort}


def compare(items):
    out = {}
    for name in ("anf", "ordered", "best_order", "dictionary"):
        rows = [r["methods"][name] for r in items if name in r["methods"]]
        out[name] = {"solved": len(rows), **{
            k: sum(row[k] for row in rows)
            for k in ("gates", "scratch", "depth", "first_read", "trials", "execution_events")}}
    pairs = {}
    for a, b in (("anf", "best_order"), ("best_order", "ordered"),
                 ("dictionary", "best_order"), ("dictionary", "anf")):
        selected = [r["methods"] for r in items if a in r["methods"] and b in r["methods"]]
        pairs[f"{a}_vs_{b}"] = {
            k: {"smaller": sum(m[a][k] < m[b][k] for m in selected),
                "equal": sum(m[a][k] == m[b][k] for m in selected),
                "larger": sum(m[a][k] > m[b][k] for m in selected),
                "totals": [sum(m[p][k] for m in selected) for p in (a, b)]}
            for k in ("gates", "scratch", "depth", "execution_events")}
    return {"tasks": len(items), "methods": out, "paired": pairs}


def artifacts():
    cfg = spec("M16")
    old = parse(path_for("M15").read_bytes())
    check(sha256(canonical(old)).hexdigest(), cfg["m15_sha256"])
    library = load_library()
    roles = checked_roles(library)
    catalog = recipes(spec("M14"), library)
    masks = tuple(r.masks for r in catalog)
    counts = tuple(len(r.program.gates) for r in catalog)
    rows, circuits, new_cost = {}, {}, {}
    tasks = []
    labels = manifest("sources")
    for key, obs in manifest("observations").items():
        prev = old["result"]["items"][key]
        selected = prev["selected"]
        bank = "predicate" if all(s.startswith("predicate/") for s in labels[key]) else "constructed"
        tasks.append((key, obs["width"], int(obs["hex"], 16), bank,
                      term_from(selected) if selected else None))
    for n in cfg["inputs"]["new_widths"]:
        tables = fresh(n)
        info, solutions = search(n, tuple(tables.values()), masks, counts)
        new_cost[str(n)] = info["candidates"]
        for key, truth in tables.items():
            terms = solutions[truth]
            tasks.append((f"{key}_{n}", n, truth, "fresh", terms[0][0] if terms else None))
    if len(set((n, t) for _, n, t, _, _ in tasks)) != len(tasks):
        raise ValueError("unexpected overlap between challenge banks")
    for key, n, truth, bank, term in tasks:
        ps, effort = programs(n, truth, term, catalog, library, roles)
        stats = {name: observe(truth, p) for name, p in ps.items()}
        if bank == "constructed":
            check(stats["dictionary"]["gates"], old["result"]["items"][key]["min_fused"])
        rows[key] = {"width": n, "truth": format(truth, "x"), "bank": bank, "methods": stats,
                     "compile": effort}
        circuits[key] = {name: [gate.as_list() for gate in p.gates] for name, p in ps.items()}
    results = {bank: compare([v for v in rows.values() if v["bank"] == bank])
               for bank in ("constructed", "predicate", "fresh")}
    results["all"] = compare(list(rows.values()))
    return ({"groups": results, "new_dictionary_candidates": new_cost, "items": rows,
             "physical_trials": sum(m["trials"] for r in rows.values() for m in r["methods"].values()),
             "orders": sum(r["compile"]["orders"] for r in rows.values())},
            {"M16-circuits.json.gz": canonical(circuits)})

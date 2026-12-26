"""M26. Seal decisions on training requests without constructing test jobs."""
from collections import Counter
from dataclasses import asdict, dataclass, field
from random import Random

from .boolean import anf, checked_roles, optimize
from .components import load_library
from .edition import spec
from .evidence import canonical, check
from .logic import bits_of
from .m19 import archive, checkpoint
from .m21 import formula, libraries, training_effort
from .mining import fresh
from .packing import forecast
from .regions import compile_cover, cover, scan
from .segmentation import Block, Job, bind, certify, split
from .templates import challenge_bank, normalize


def prior(n, training):
    checkpoint("M21", spec("M25")["checkpoints"]["M21"])
    rows = [*training["inputs"]]
    for group in archive("M21-circuits.json.gz").values():
        rows.extend(group)
    excluded = {(n, int(r["canonical"], 16)) for r in rows if r["width"] == n}
    for tasks in challenge_bank().values():
        excluded.update(normalize(w, t)[0] for w, t in tasks if w == n)
    return excluded


def draw(name, rng, limits, seen):
    n = limits["width"]
    if name == "formula":
        gen = lambda: formula(n, rng)
    elif name == "uniform":
        gen = lambda: rng.getrandbits(1 << n)
    else:
        raise ValueError("unknown family")
    return fresh(n, limits["functions_per_half"], seen, gen)


def compile_table(n, truth, roles, books):
    """Only the truth vector, source width and previously frozen materials."""
    default, graph, effort = optimize(n, truth)
    candidates, tally = scan(graph, roles)
    visits = sum(tally.values()) + 7*len(candidates) + len(graph.nodes)
    base = {"anf": anf(n, truth, roles), "default": default.compile(roles)}
    variants, bindings, summaries = {}, {}, {}
    all_inputs = tuple(range(n))

    def inline(p):
        return (Block(p, all_inputs),)

    for tag, keys in books.items():
        gain, chosen = cover(len(graph.nodes), candidates, set(keys))
        if chosen not in variants:
            p = compile_cover(graph, chosen, roles)
            blocks = split(graph, chosen, roles)
            trials = certify(p, blocks, truth)
            variants[chosen] = p, blocks, trials
        p, blocks, trials = variants[chosen]
        check(len(p.gates)+gain, graph.rank()[0])
        summaries[tag] = {"regions": [asdict(c) for c in chosen], "saved": gain,
                          "gates": len(p.gates), "scratch": p.scratch,
                          "blocks": len(blocks), "paired_rows": trials}
        bindings["whole/"+tag] = inline(p)
        bindings["parts/"+tag] = blocks
        if tag in ("no_book", "learned"):
            base[tag] = p
    selected = {}
    for tag, options in (("shortest", ("anf", "default", "no_book")),
                         ("shortest_plus", ("anf", "default", "no_book", "learned"))):
        winner = min(options, key=lambda k: (len(base[k].gates), base[k].scratch))
        program = base[winner]
        bindings[tag] = inline(program)
        certify(program, bindings[tag], truth)
        selected[tag] = {"choice": winner, "gates": len(program.gates),
                         "scratch": program.scratch}
    return bindings, {"table": format(truth, "016x"), "order": graph.order,
                      "effort": effort, "tally": tally, "scan": visits,
                      "covers": summaries, "whole": selected}


@dataclass
class Catalog:
    name: str
    recipes: list = field(default_factory=list)
    indices: dict = field(default_factory=dict)
    plans: list = field(default_factory=list)

    def add(self, n, truth, blocks):
        self.plans.append(bind(n, truth, blocks, self.recipes, self.indices))

    def stream(self, limits, *, prefix=False, unseen=False):
        if prefix and unseen:
            raise ValueError("future functions unavailable at forecast time")
        n = limits["width"]
        count = limits["functions_per_half"]
        start = count if unseen else 0
        rng = Random(26003 if prefix else 26004)
        jobs = []
        for i in range(limits["prefix" if prefix else "test"]):
            plan = self.plans[start+i % count]
            value = rng.getrandbits(n+1)
            x, y = value >> 1, value & 1
            jobs.append(Job(plan, bits_of(x, n), y, y ^ (plan.truth >> x & 1), self.name))
        return jobs

    def decide(self, limits):
        check(len(self.plans), limits["functions_per_half"])
        jobs = self.stream(limits, prefix=True)
        counts = Counter(k for j in jobs for k, _ in j.operations())
        macro = sorted({k for p in self.plans for k, _, m in p.forward if m is not None})
        scale, rest = divmod(limits["test"], limits["prefix"])
        if rest:
            raise ValueError("nonintegral prediction horizon")
        budgets = {}
        for cap in limits["capacity"]:
            options = {"history": forecast(self.recipes, counts, cap, scale)}
            if self.name == "parts/learned":
                options["ban"] = forecast(self.recipes, counts, cap, scale, macro)
            budgets[str(cap)] = options
        return {"counts": [counts[k] for k in range(len(counts))], "macro_keys": macro,
                "catalog": [r.record() for r in self.recipes],
                "tape": [p.forward for p in self.plans], "policies": budgets}


def extend(vectors, methods, roles, books):
    rows = []
    for n, t, representative in vectors:
        chunks, report = compile_table(n, t, roles, books)
        report["canonical"] = format(representative, "016x")
        rows.append(report)
        for name, blocks in chunks.items():
            if name not in methods:
                methods[name] = Catalog(name)
            methods[name].add(n, t, blocks)
    return rows


def prepare():
    """Return a serializable manifest and private state at the exact split."""
    cfg = spec("M26")
    limits = cfg["limits"]
    roles = checked_roles(load_library())
    bank, trained = libraries(roles)
    books = {k: trained["books"][k] for k in cfg["books"]}
    seen = prior(limits["width"], bank)
    public = {"excluded": len(seen), "books": books, "training": training_effort(trained, bank),
              "prefix": {}}
    contexts = {}
    for group in cfg["cohorts"]:
        name, rng = group["name"], Random(group["seed"])
        vectors, draws = draw(name, rng, limits, seen)
        methods = {}
        rows = extend(vectors, methods, roles, books)
        decisions = {k: cat.decide(limits) for k, cat in methods.items()}
        public["prefix"][name] = {"rows": rows, "draws": draws, "decisions": decisions}
        contexts[name] = rng, methods
    return public, (contexts, roles, seen)


if __name__ == "__main__":
    import sys
    sys.stdout.buffer.write(canonical(prepare()[0])+b"\n")

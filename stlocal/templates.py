"""Group source permutations before comparing whole and segmented deployment."""
from dataclasses import asdict, dataclass
from itertools import permutations, product
from math import factorial

from .boolean import checked_roles, row_order
from .evidence import check
from .logic import bit_rows, bits_of
from .m15 import manifest
from .m16 import observe, programs
from .motifs import Recipe
from .synthesis import Term, search


def permute(truth, order):
    return sum(((truth >> old) & 1) << new for new, old in enumerate(row_order(order)))


def normalize(n, truth):
    """Find a canonical truth vector and the physical binding to its sockets."""
    if type(truth) is not int or not 0 <= truth < 1 << (1 << n):
        raise ValueError("expected complete truth vector")
    canonical, ports = min((permute(truth, p), p) for p in permutations(range(n)))
    for i, x in enumerate(bit_rows(n)):
        repacked = 0
        for wire in ports:
            repacked = (repacked << 1) | x[wire]
        if (canonical >> repacked) & 1 != (truth >> i) & 1:
            raise ValueError("failed role binding")
    return (n, canonical), ports


def challenge_bank():
    """The generator passes anonymous vectors to compile_bank, never motif IDs."""
    obs, names = manifest("observations"), manifest("sources")
    tables = {key: (row["width"], int(row["hex"], 16)) for key, row in obs.items()}
    n, q = tables["q06"]
    distinct = {}
    for p in permutations(range(n)):
        t = permute(q, p)
        distinct.setdefault((n, t), None)
        if len(distinct) == 12:
            break
    check(len(distinct), 12)
    shared = []
    ops = [lambda a, b, c: (a ^ b) & c, lambda a, b, c: (a & b) | c]
    for i, j, k in product((0, 1), repeat=3):
        table = 0
        for index, (a, b, c, d, e, f) in enumerate(bit_rows(6)):
            table |= ops[k](ops[i](a, b, c), ops[j](a, d, e), f) << index
        shared.append((6, table))

    def group(prefix):
        return tuple(tables[key] for key in sorted(names) if any(
            entry.startswith(prefix+"/") for entry in names[key]))

    return {"one": ((n, q),), "renamed": tuple(distinct), "shared": tuple(shared),
            "mixed": group("held"), "new": group("new")}


@dataclass(frozen=True)
class Plan:
    index: int
    term: Term
    truth: int

    def steps(self, method):
        n = self.term.width
        if method != "parts":
            return ((self.index, tuple(range(n+1))),)
        forward = tuple((key, wires + (n+i,)) for i, (key, wires) in
                        enumerate(zip(self.term.keys, self.term.wiring(), strict=True)))
        return forward + forward[-2::-1]


@dataclass(frozen=True)
class Task:
    plan: Plan
    bits: tuple
    target: int
    wanted: int
    method: str

    def operations(self):
        return self.plan.steps(self.method)

    @property
    def scratch(self):
        return len(self.plan.term.keys)-1 if self.method == "parts" else 0

    def frame(self):
        return [*self.bits] + [0]*self.scratch + [self.target]


def compile_bank(vectors, library, parts):
    """Input is a set of width/truth pairs, independent of request frequency."""
    bindings = {v: normalize(*v) for v in sorted(set(vectors))}
    classes = sorted({canonical for canonical, _ in bindings.values()})
    masks = tuple(p.masks for p in parts)
    counts = tuple(len(p.program.gates) for p in parts)
    terms, scans = {}, {}
    for n in sorted({s[0] for s in classes}):
        tables = tuple(t for w, t in classes if w == n)
        census, results = search(n, tables, masks, counts)
        scans[str(n)] = census["candidates"]
        for t, candidates in results.items():
            if not candidates:
                raise ValueError("a canonical workload is outside the dictionary")
            terms[n, t] = candidates[0][0]

    roles = checked_roles(library)
    whole = {"fused": [], "portfolio": []}
    plans, proof = {}, []
    for idx, (n, t) in enumerate(classes):
        term = terms[n, t]
        compiled, effort = programs(n, t, term, parts, library, roles)
        winner = min(("anf", "best_order", "dictionary"),
                     key=lambda s: (len(compiled[s].gates), compiled[s].scratch, s))
        for method, name in (("fused", "dictionary"), ("portfolio", winner)):
            p = compiled[name]
            whole[method].append(Recipe(idx, (), p, p.net().paths))
        plan = Plan(idx, term, t)
        plans[n, t] = plan
        checks = {name: observe(t, p) for name, p in compiled.items() if name != "ordered"}
        proof.append({"class": idx, "width": n, "truth": format(t, "x"), "term": asdict(term),
                      "portfolio": winner, "trial": checks, "orders": effort["orders"]})

    catalogs = {"parts": parts, **{k: tuple(v) for k, v in whole.items()}}
    aligned = {v: (plans[k], p) for v, (k, p) in bindings.items()}
    details = {"tables": len(bindings), "permutations": sum(factorial(n) for n, _ in bindings),
               "dictionary_candidates": scans, "classes": proof,
               "bindings": [[n, format(t, "x"), plan.index, p] for (n, t), (plan, p) in aligned.items()]}
    return aligned, catalogs, details


def stream(vectors, aligned, method, count):
    tasks = []
    for j in range(count):
        vector = vectors[j % len(vectors)]
        n, table = vector
        plan, ports = aligned[vector]
        rank = (37*j+13) % (1 << (n+1))
        data = bits_of(rank, n+1)
        binding = tuple(data[i] for i in ports)
        answer = ((table >> (rank >> 1)) & 1) ^ data[-1]
        tasks.append(Task(plan, binding, data[-1], answer, method))
    return tuple(tasks)

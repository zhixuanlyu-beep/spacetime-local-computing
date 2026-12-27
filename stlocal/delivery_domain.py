"""M49 source grammars and target-blind lowering. No successor or test outputs."""
from hashlib import sha256
from itertools import product

from .components import Program
from .edition import spec
from .evidence import canonical
from .logic import Gate
from .native import describe, population, reversible
from .ranking import digest, ordering
from .selectors import expressions, lower


def groups(cfg):
    return tuple(v+"/"+engine for v in cfg["groups"] for engine in cfg["engines"])


def signature(obj):
    return sha256(canonical(obj)).hexdigest()


def select_rank(item, n):
    def leaves(term):
        if type(term) is int:
            yield term
        else:
            for branch in term:
                yield from leaves(branch)
    symbols = tuple(leaves(item))
    return len(symbols), -len({a for a in symbols if a < n}), -len(set(symbols))


def gate_rank(word, n):
    if any(g.ports[-1] != n for g in word):
        return (1,)
    return 0, len(word), -len({x for g in word for x in g.ports[:-1]})


def generate(n, group):
    family, mode, engine = group.split("/")
    if family == "selectors" and mode == "wrapped":
        items = list(expressions(n+2))
    elif family == "raw":
        raw = spec("M27")
        items = [item for _, item in population(n, mode, engine, dict(raw, widths=[n]))]
    else:
        raise ValueError("unknown candidate family")
    if len(set(items)) != len(items):
        raise ValueError("duplicate source identity")
    return items


def sequence(n, group, items, name):
    family, mode, engine = group.split("/")
    ids = list(range(1, len(items)+1))
    if name == "original":
        return ids
    if name != "ports":
        raise ValueError("unknown order")
    if family == "raw" and engine != "reversible":
        return ordering(items, n, mode, name)
    rank = gate_rank if family == "raw" else select_rank
    return sorted(ids, key=lambda i: rank(items[i-1], n))


def manifest(n, group, items, cfg):
    family, _, engine = group.split("/")
    syntax = digest(items, engine if family == "raw" else "IC-S")
    orders, ids = {}, []
    for method in cfg["orders"]:
        seq = sequence(n, group, items, method)
        if sorted(seq) != list(range(1, len(items)+1)):
            raise ArithmeticError("not a permutation")
        part = seq[:max(cfg["budgets"])]
        ids.extend(part)
        orders[method] = {"permutation": signature(seq), "ids": part}
    return {"size": len(items), "syntax": syntax, "orders": orders}, sorted(set(ids))


def selector_program(n, term):
    """One zero lane per internal selector (one for a leaf), all uncomputed."""
    gates, slots = [], 0

    def add(z, *controls):
        if -2 in controls:  # constant zero
            return
        ports = tuple(sorted(set(controls)-{-1}))  # constant one
        gates.append(Gate(("X", "CX", "CCX")[len(ports)], (*ports, z)))

    def wire(node):
        nonlocal slots
        if type(node) is int:
            if not 0 <= node < n+2:
                raise ValueError("invalid leaf")
            return node if node < n else node-n-2
        if len(node) != 3:
            raise ValueError("expected ternary branch")
        t, a, b = (wire(child) for child in node)
        z = n+slots
        slots += 1
        add(z, b)
        add(z, t, a)
        add(z, t, b)
        return z

    top = wire(term)
    if not slots:
        add(n, top)
        slots, top = 1, n
    forward = tuple(gates)
    return Program(n, slots, 1, (*forward, Gate("CX", (top, n+slots)), *forward[::-1]), ())


def material(n, group, term):
    family, mode, engine = group.split("/")
    if engine != "reversible":
        return term if family == "raw" else lower(term, engine)
    if family == "raw":
        return reversible(n, term, mode)
    return selector_program(n, term)


def placement(materialized, engine):
    if engine == "reversible":
        p = materialized
        return {"zero": p.scratch, "gates": [g.as_list() for g in p.gates]}
    return describe(materialized, engine)


def recover(entry, engine, n):
    """Instantiate the captured program itself, never do another search."""
    source = entry["core"]
    if engine == "reversible":
        return Program(n, source["zero"], 1, tuple(Gate.parse(g) for g in source["gates"]), ())

    def tree(row):
        if row is None or type(row) is int:
            return row
        return row[0], row[1], tree(row[2]), tree(row[3])
    return tree(source)


def essential(truth, n):
    return [j for j in range(n) if any((truth >> a ^ truth >> (a ^ (1 << (n-1-j)))) & 1
                                       for a in range(1 << n))]


def symbols(n, term, address):
    """For after-capture semantic checks only."""
    if type(term) is int:
        return address[term] if term < n else term-n
    return symbols(n, term[1 if symbols(n, term[0], address) else 2], address)


def palette(n):
    addresses = tuple(product(range(2), repeat=n))
    outcomes = {sum(symbols(n, term, row) << i for i, row in enumerate(addresses))
                for term in expressions(n+2)}
    return {"size": len(outcomes), "by_support": [sum(len(essential(t, n)) == k for t in outcomes)
                                                  for k in range(n+1)],
            "truths": sorted(outcomes)}

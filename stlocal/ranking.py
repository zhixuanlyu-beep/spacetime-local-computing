"""Target-blind M35 candidate permutations. IDs are 1-based M27 ranks."""
from hashlib import sha256
from itertools import islice
from random import Random

from .edition import spec
from .evidence import canonical
from .interaction import G
from .native import describe, population


def candidates(n, mode, engine):
    cfg = spec("M27")
    cfg["widths"] = spec("M35")["calibration"] + spec("M35")["holdout"]
    source = population(n, mode, engine, cfg)
    if engine == "reversible":
        source = islice(source, max(spec("M35")["budgets"]))
    items = [tree for _, tree in source]
    if len(set(items)) != len(items):
        raise ArithmeticError("duplicate native identity")
    if engine != "reversible":
        m = n + 2 + int(mode == "direct")
        if len(items) != m + 6*m*m + 72*m**3:
            raise ArithmeticError("unregistered IC domain")
    return items


def digest(items, engine):
    syntax = sha256()
    for item in items:
        syntax.update(canonical(describe(item, engine))+b"\n")
    return syntax.hexdigest()


def score(tree, n, mode, ports):
    """Pure syntax. No calls to evaluation, truth tables or outcomes."""
    if type(tree) is int:
        return (0,)
    kind, top, left, right = tree
    if (kind == G and top == 1 and type(left) is int and type(right) is tuple
            and right[:2] == (G, 0) and all(type(x) is int for x in right[2:])):
        if not ports:
            return (1,)
        leaves = {left, *right[2:]}
        return (1, int(mode == "direct" and left != n), -len(leaves),
                -sum(k < n for k in leaves))
    return (2,)


def ordering(items, n, mode, name):
    seq = list(range(1, len(items)+1))
    if name == "reverse":
        seq.reverse()
    elif name in ("shape", "ports"):
        seq.sort(key=lambda i: score(items[i-1], n, mode, name == "ports"))
    elif name.startswith("random_"):
        Random(int(name[7:])).shuffle(seq)
    elif name != "original":
        raise ValueError("unknown syntax order")
    return seq


def strategies(engine):
    if engine == "reversible":
        return ["original"]
    cfg = spec("M35")
    return cfg["strategies"]+["random_"+str(seed) for seed in cfg["shuffle_seeds"]]


def orders(items, n, mode, engine):
    seqs = {name: ordering(items, n, mode, name) for name in strategies(engine)}
    primary = list(range(1, len(items)+1))
    if any(sorted(seq) != primary for seq in seqs.values()):
        raise ArithmeticError("lost or duplicated program ID")
    return seqs

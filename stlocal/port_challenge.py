"""M62 post hoc algebra. Complete two-mux challenge on physical connected nets."""
from hashlib import sha256
from itertools import product

from .edition import spec
from .evidence import check, parse
from .logic import bits_of
from .port_algebra import GARBAGE, predict, prices, raw
from .protocol import ROOT

PROTOCOL = "be2a9041f3b02ed914a52053fffbc0100e94ae5de29e01e44f241a6513c9ab60"
REG = ROOT/"experiments/m62_frames.json"


def registration():
    data = REG.read_bytes()
    check(sha256(data).hexdigest(), PROTOCOL)
    return parse(data)


def expressions():
    atoms = (4, 5, 6)
    yield from atoms
    yield from product(atoms, repeat=3)
    for branch in range(3):
        for word in product(atoms, repeat=5):
            yield word[:branch]+(word[branch:branch+3],)+word[branch+3:]


def known():
    terms = [4, [0, 5, 4], [0, 4, 5], [4, 1, 3], [4, [0, 5, 6], 5], [4, 0, 5]]
    terms += list(spec("M62")["contexts"].values())

    def substitute(expr, x):
        if type(expr) is int:
            return expr if expr >= 4 else 5+x[expr]
        return tuple(substitute(child, x) for child in expr)
    return {substitute(term, bits_of(x, 4)) for x in range(16) for term in terms}


def prediction():
    old = known()
    trials = []
    for term in expressions():
        record = {"term": term, "held_out": term not in old}
        for rep in ("S", "P"):
            for kind in ("clean", "raw"):
                def opened(_, bit):
                    return ((str(bit), 0) if kind == "clean" else
                            (raw(rep, bit), prices(rep)[f"raw/0/{bit}"]))
                record[rep+"/"+kind] = [predict(rep, term, 0, slot, opened) for slot in range(4)]
        trials.append(record)
    if len(trials) != 759 or len(set(expressions())) != 759:
        raise ArithmeticError("incomplete challenge")
    return trials

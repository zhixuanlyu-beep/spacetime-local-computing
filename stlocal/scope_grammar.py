"""M56. Guarded native candidates. Physical programs are built without a truth-table oracle."""
from dataclasses import dataclass
from hashlib import sha256
from itertools import product

from .components import Program
from .evidence import canonical
from .interaction import G
from .logic import Gate, bits_of
from .selectors import gate


@dataclass(frozen=True)
class Source:
    start: int
    length: int
    assignment: int
    slot: str

    @property
    def key(self):
        return f"M56/1/{self.start}/{self.length}/{self.assignment}/{self.slot}"

    def literals(self):
        return tuple(((self.start+j) % 4, bit)
                     for j, bit in enumerate(bits_of(self.assignment, self.length)))

    def identifier(self):
        return sha256(self.key.encode("ascii")).hexdigest()


def ordered(cfg):
    items = [Source(s, length, assignment, slot) for length in (2, 3, 4)
             for s, assignment, slot in product(range(1 if length == 4 else 4),
                                                range(1 << length), cfg["grammar"]["slots"])]
    return sorted(items, key=lambda z: (z.identifier(), z.key))


def indicator(src):
    """For the independent task manifest and after-the-fact audit only."""
    return sum(1 << i for i in range(16)
               if all(bits_of(i, 4)[j] == bit for j, bit in src.literals()))


def ic_tree(src, engine):
    if engine not in ("IC-S", "IC-P"):
        raise ValueError("unknown IC representation")
    y, zero, one = 4, 5, 6
    match = one
    for pos, bit in reversed(src.literals()):
        yes, no = (match, zero) if bit else (zero, match)
        match = gate(pos, yes, no, engine)
    toggle = gate(y, zero, one, engine)

    def raw(on):
        if engine == "IC-S":
            return G, 1, y, (G, 2, one if on else zero, one)
        return G, 0, (G, 2, toggle if on else y, zero), zero

    high, low = {"front": (raw(True), y), "back": (toggle, raw(False)),
                 "typed": (toggle, y), "negative": (zero, y)}[src.slot]
    return gate(match, high, low, engine)


def core(src):
    """Use temporary conjunctions only on initially blank scratch lines."""
    terms = src.literals()
    if src.slot == "typed":
        terms = terms[::-1]
    elif src.slot not in ("front", "back", "negative"):
        raise ValueError("unknown gate grammar slot")
    stored = int(src.slot in ("back", "negative"))
    scratch = len(terms)-2+stored
    y = 4+scratch
    signs = [Gate("X", (w,)) for w, b in terms if not b]
    compute = []
    acc = terms[0][0]
    for j in range(scratch):
        compute.append(Gate("CCX", (acc, terms[j+1][0], 4+j)))
        acc = 4+j
    update = Gate("CX", (acc, y)) if stored else Gate("CCX", (acc, terms[-1][0], y))
    undo = [] if src.slot == "negative" else compute[::-1]
    return Program(4, scratch, 1, tuple(signs+compute+[update]+undo+signs[::-1]), ())


def lower(src, engine):
    return core(src) if engine == "reversible" else ic_tree(src, engine)


def describe(candidate):
    if isinstance(candidate, Program):
        return {"scratch": candidate.scratch, "gates": [g.as_list() for g in candidate.gates]}
    return candidate


def catalogue(cfg):
    candidates = ordered(cfg)
    goals = sorted({indicator(src) for src in candidates})
    if len(candidates) != 256 or len(goals) != 64 or len({s.key for s in candidates}) != 256:
        raise ArithmeticError("different finite language")
    return {"order": [s.key for s in candidates], "goals": goals,
            "programs": {engine: [describe(lower(s, engine)) for s in candidates]
                         for engine in cfg["engines"]}}


def pack(cfg):
    return canonical(catalogue(cfg))

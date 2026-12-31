"""M70. Three output connectors for the same four-bit parity language."""
from dataclasses import dataclass
import gzip
from hashlib import sha256

from .components import Program
from .evidence import canonical, check
from .interaction import G
from .logic import Gate
from .protocol import ROOT
from .scope_boundary import standalone
from .scope_grammar import describe
from .selectors import gate

PARITIES = tuple(sorted(range(1, 16), key=lambda m: (m.bit_count(), m)))


def value(m, x):
    return (x & m).bit_count() % 2


@dataclass(frozen=True)
class Form:
    m: int
    slot: str

    def terms(self):
        return [i for i in range(4) if self.m & 8 >> i]

    def program(self):
        indices = self.terms()
        if self.slot == "typed":
            indices.reverse()
        word = [Gate("CX", (i, 4)) for i in indices]
        scratch = int(self.slot == "back")
        if scratch:
            word += [Gate("CX", (4, 5))]+word[::-1]
        return Program(4, scratch, 1, tuple(word), ())

    def tree(self, engine):
        y, zero, one = 4, 5, 6

        def mux(c, hi, lo):
            return gate(c, hi, lo, engine)

        x, *rest = self.terms()
        for nxt in rest:
            x = mux(x, mux(nxt, zero, one), nxt)
        toggle = mux(y, zero, one)

        def raw(on):
            if engine == "IC-S":
                return G, 1, y, (G, 2, one if on else zero, one)
            return G, 0, (G, 2, toggle if on else y, zero), zero

        arms = {"front": (raw(True), y), "back": (toggle, raw(False)), "typed": (toggle, y)}
        return mux(x, *arms[self.slot])

    def lower(self, engine):
        return self.program() if engine == "reversible" else self.tree(engine)

    def truth(self):
        return sum(value(self.m, x) << x for x in range(16))


def ordered(cfg):
    return [Form(m, s) for m in PARITIES for s in cfg["grammar"]["slots"]]


def capture(cfg):
    forms = ordered(cfg)
    ports = {}
    for engine in cfg["engines"]:
        nodes = []
        for form in forms:
            core = form.lower(engine)
            test = standalone(engine, core, cfg["limits"])
            nodes.append({"program": describe(core), "solo": test})
        ports[engine] = nodes
    return {"order": [[f.m, f.slot] for f in forms], "engines": ports}


SEAL = "ff1dbaa0299820b0e9cf9c556f4fdaf83cc1948fee30067a4528f4bc7e9e4344"


def sealed(cfg):
    raw = gzip.decompress((ROOT/"experiments/m70_solo.json.gz").read_bytes())
    check(sha256(raw).hexdigest(), SEAL)
    data = capture(cfg)
    if raw != canonical(data):
        raise ArithmeticError("changed physical catalogue")
    return data

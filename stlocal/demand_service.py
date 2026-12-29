"""M62. Compile held-out mux consumers, then verify physical service and return."""
from collections import Counter
import gzip
from hashlib import sha256

from .components import Program
from .demand import capture, catalogue, evaluate, ordered
from .evidence import canonical, check, parse
from .logic import Gate
from .protocol import ROOT
from .resident import Resident
from .scope_service import ServiceIC, exercise

CATALOGUE = "7de55cf3dcbb8c60365946d75e44d92aa4a3dd02427b6f835c52a78d369bbe84"
FORECASTS = "e99c8131ade0edff0726026bc264b40a998f564f14e5892e806f2e8d1b92ce97"


def frozen(cfg, replay=True):
    def load(key, digest):
        data = gzip.decompress((ROOT/"experiments"/f"m62_{key}.json.gz").read_bytes())
        check(sha256(data).hexdigest(), digest)
        return data
    domain = catalogue(cfg)
    if canonical(domain) != load("catalogue", CATALOGUE):
        raise ArithmeticError("program or consumer changed")
    raw = load("forecasts", FORECASTS)
    if replay and raw != canonical(capture(cfg, domain)):
        raise ArithmeticError("changed standalone evidence or forecast")
    return domain, parse(raw)


class Mux:
    def __init__(self, term):
        def leaves(expr):
            if type(expr) is int:
                yield expr
            else:
                for child in expr:
                    yield from leaves(child)

        self.term = term
        self.reads = Counter(leaves(term))

    def emit(self, net, banks, control):
        copies = net.fan(control, self.reads[4])

        def build(node):
            if type(node) is int:
                if node < 4:
                    return banks[node].popleft()
                if node == 4:
                    return copies.popleft()
                return net.literal(node-5)
            return net.mux(*(build(child) for child in node))

        port = build(self.term)
        if copies:
            raise ValueError("unconnected Y")
        return port


def connect(core, name):
    # Scratch bits always live before Y. Inserting a workspace shifts Y.
    extra = int(name in ("both", "nested"))
    old = core.width-1
    y, z = old+extra, old+1+extra
    gates = tuple(Gate(g.kind, tuple(y if p == old else p for p in g.ports)) for g in core.gates)
    if name in ("guard", "early"):
        tail = (Gate("CCX", (1, y, z)), Gate("CCX", (1, 2, z)))
    elif extra:
        tmp = Gate("CCX", (0, 2, old))
        tail = (tmp, Gate("CCX", (old, y, z)), tmp)
    elif name in ("idle", "repeat"):
        tail = (Gate("CX", (3, z)),)
    elif name in ("copy", "self"):
        tail = (Gate("CX", (y, z)),)
    elif name in ("prune", "cancel"):
        tail = ()
    else:
        raise ValueError("unknown continuation")
    return Resident(Program(4, core.scratch+extra, 2, gates+tail, ()), 1)


def service(engine, core, truth, name, cfg):
    term = cfg["contexts"][name]

    def expected(row):
        x = sum(b << (3-j) for j, b in enumerate(row[:4]))
        Y = row[4] ^ ((truth >> x) & 1)
        h = evaluate(term, row[:4]+(Y,))[0]
        return row[:4]+(Y, row[5] ^ h)

    if engine == "reversible":
        machine = connect(core, name)
    else:
        machine = tuple(ServiceIC(core, engine[-1], name, inv, consumer=Mux(term))
                        for inv in (False, True))
    return exercise(machine, expected, cfg["limits"])


def physical(cfg, engine, probes):
    data = {}
    for i, (src, row) in enumerate(zip(ordered(cfg), probes, strict=True), 1):
        if row["truth"] is not None:
            core = src.lower(engine)
            data[str(i)] = {name: service(engine, core, row["truth"], name, cfg)
                            for name in cfg["contexts"]}
    return data

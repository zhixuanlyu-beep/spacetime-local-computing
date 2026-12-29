"""M56. Observe the open value frames before testing any downstream programs."""
from functools import lru_cache
import gzip
from hashlib import sha256
import sys

from .evidence import canonical, check
from .frame_rules import reindex, rooted
from .logic import bit_rows
from .native import NativeIC
from .native_search import ERRORS, POLICIES, classify
from .net import Cutoff
from .protocol import ROOT
from .scope_grammar import lower, ordered, pack

GRAMMAR = "f460375e25572f5bf0aa11ba3cbdf1787eb9ebfe9e7fdaa474434711d933ca1b"
FROZEN = "bb7b219fd2d2e0eef513acb69cd63b1611fb024bf95b31332f3cea28315c7858"
RAW = ROOT/"experiments/m56_standalone.json.gz"


def locked(cfg):
    data = gzip.decompress((ROOT/"experiments/m56_programs.json.gz").read_bytes())
    check(sha256(data).hexdigest(), GRAMMAR)
    if data != pack(cfg):
        raise ArithmeticError("wrong lowering or order")


class OpenIC(NativeIC):
    """Leave each value port attached to its own ordered root instead of a decoder."""

    def decode(self, value, out):
        self.link(out, value)


@lru_cache(None)
def expected(rep, data):
    net = object.__new__(OpenIC)
    net.rep, net.outputs = rep, len(data)
    net.kinds = [-1]*len(data)
    net.wires = [-1]*(3*len(data))
    net.inputs = []
    for i, bit in enumerate(data):
        net.link(3*i+1, net.literal(bit))
    net.validate()
    return rooted((tuple(net.kinds), tuple(net.wires)))


def inspect(kinds, links, outputs, live, peak, work):
    """Walk ordered roots. The reverse traversal must account for every live cell."""
    ids = list(range(outputs))
    found = set(ids)
    for node in ids:
        for end in links[3*node:3*node+3]:
            if end >= 0 and end//3 not in found:
                ids.append(end//3)
                found.add(end//3)
    if len(ids) != live+outputs:
        return None, work, peak
    return reindex(kinds, links, ids), work, peak


def ic_observe(net, row, policy, limits, opened=False):
    trace, meter = [], {}
    try:
        info = net.run(row, policy=policy, limit=limits["per_probe_work"], trace=trace,
                       live_limit=limits["per_probe_space"], meter=meter,
                       boundary=inspect if opened else None)
    except Cutoff:
        return "T", len(trace), meter["peak"]
    except ValueError as exc:
        if str(exc) not in ERRORS:
            raise
        return ERRORS[str(exc)], len(trace), meter["peak"]
    if opened:
        out, work, peak = info
    else:
        out, work, peak = info.outputs, info.interactions, info.peak
    if work != len(trace) or peak != meter["peak"]:
        raise ArithmeticError("bad probe meter")
    return out, work, peak


def gate_observe(program, net, row, policy, limits):
    if program.width > limits["per_probe_space"]:
        raise Cutoff("gate probe space")
    frame = program.frame(row[:4], row[4:])
    data = net.run(net.load(frame), policy, limit=limits["per_probe_work"])
    bits = data.final.bits
    out = "W" if any(bits[4:-1]) else bits[:4]+bits[-1:]
    return out, len(data.order), program.width


def standalone(engine, candidate, limits):
    gates = engine == "reversible"
    net = candidate.net() if gates else NativeIC(4, candidate, engine[-1], "direct")
    initial = len(candidate.gates) if gates else len(net.kinds)-net.outputs
    histories = []
    rates = []
    for policy in POLICIES:
        symbols, charge, peak = [], 0, 0
        for row in bit_rows(5):
            if gates:
                out, work, space = gate_observe(candidate, net, row, policy, limits)
            else:
                out, work, space = ic_observe(net, row, policy, limits)
            symbols.append(out if isinstance(out, str) else str(out[-1]) if out[:4] == row[:4] else "X")
            charge += work
            peak = max(peak, space)
        histories.append("".join(symbols))
        rates.append([charge, peak])
    truth, status = classify(4, histories)
    result = {"truth": truth, "status": status, "initial": initial, "symbols": histories,
              "rates": rates, "work": sum(c for c, _ in rates)}
    if truth is None:
        return result
    if gates:
        # Standalone classification required preserved inputs and zero scratch.
        result["open"] = {"bad": 0, "cost": [0]*32, "peak": candidate.width}
        return result

    circuit = OpenIC(4, candidate, engine[-1], "direct")
    misfits, costs, peak = [], [], 0
    for i, row in enumerate(bit_rows(5)):
        goal = expected(engine[-1], row[:4]+(row[4] ^ ((truth >> (i//2)) & 1),))
        responses = []
        total = 0
        for policy in POLICIES:
            boundary, work, space = ic_observe(circuit, row, policy, limits, True)
            responses.append(boundary)
            peak = max(peak, space)
            total += work
        costs.append(total)
        if responses[0] != responses[1]:
            raise ArithmeticError("open form depends on order")
        if any(x != goal for x in responses):
            misfits.append(i)
    result["open"] = {"bad": sum(1 << r for r in misfits), "cost": costs, "peak": peak}
    return result


def capture(cfg):
    locked(cfg)
    data = {}
    for engine in cfg["engines"]:
        data[engine] = [standalone(engine, lower(s, engine), cfg["limits"]) for s in ordered(cfg)]
        print("M56 standalone", engine, len(data[engine]), file=sys.stderr, flush=True)
    return data


def frozen(cfg):
    data = gzip.decompress(RAW.read_bytes())
    check(sha256(data).hexdigest(), FROZEN)
    observed = capture(cfg)
    if data != canonical(observed):
        raise ArithmeticError("standalone observations changed")
    return observed

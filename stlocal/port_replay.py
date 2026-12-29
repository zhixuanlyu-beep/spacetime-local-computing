"""Replay unoptimized physical M62 connectors, including disconnected residue."""
import gzip
from hashlib import sha256

from .demand_service import Mux
from .evidence import canonical, check
from .interaction import E, G
from .logic import bits_of
from .port_algebra import GARBAGE
from .port_challenge import prediction, registration
from .protocol import ROOT
from .scope_service import ServiceIC

FORECAST = "cff123f5f452fbccf5c0dd6852f60e45f2fd7257f5458ff6da523629c7816aec"
PATH = ROOT/"experiments/m62_tree_forecasts.json.gz"


def locked():
    expected = prediction()
    data = gzip.decompress(PATH.read_bytes())
    check(sha256(data).hexdigest(), FORECAST)
    if canonical(expected) != data:
        raise ArithmeticError("post hoc forecasts changed")
    return expected


def count_residue(kinds, wires, outputs, live, peak, work):
    """Inspect all port roots. Count every remaining cell, including unrooted cells."""
    result, cells = 0, set()
    for i in range(outputs):
        end = 3*i+1
        p = wires[end]
        if p < 3*outputs or p % 3 or p in cells or wires[p] != end:
            raise ValueError("aliased result")
        cells.add(p)
        kind = kinds[p//3]
        bit = int(kind == G)
        if kind not in (E, G) or (bit and wires[p+1:p+3] != [p+2, p+1]):
            raise ValueError("nonliteral terminal")
        result = 2*result+bit
    if live < len(cells) or len(kinds)-outputs != live+2*work:
        raise ArithmeticError("inconsistent live cells")
    return result, live-len(cells), work


def machines(rep, kind, term):
    raw = (G, 1, 4, (G, 2, 5, 6)) if rep == "S" else (G, 0, (G, 2, 4, 5), 5)
    core = 4 if kind == "clean" else raw
    return tuple(ServiceIC(core, rep, None, inv, consumer=Mux(term)) for inv in (False, True))


def trial(pair, slot, policy, limits):
    def run(machine, value, schedule):
        return machine.run(bits_of(value, 6), policy=schedule, limit=limits["service_work"],
                           live_limit=limits["service_space"], boundary=count_residue)
    out, waste, fw = run(pair[0], slot, policy)
    if waste:
        return [GARBAGE, None, fw, 0, waste]
    back, cells, rev = run(pair[1], out, "lifo" if policy == "fifo" else "fifo")
    if cells:
        raise ArithmeticError("unregistered reverse residue")
    return [out, back, fw, rev, 0]


def challenge():
    limits = registration()["limits"]
    data, errors = [], []
    independent = calls = residue = events = 0
    for i, item in enumerate(locked()):
        row = {}
        for label in ("S/clean", "S/raw", "P/clean", "P/raw"):
            pair = machines(*label.split("/"), item["term"])
            records = []
            for slot, forecast in enumerate(item[label]):
                for policy in ("fifo", "lifo"):
                    found = trial(pair, slot, policy, limits)
                    if forecast != found:
                        errors.append([i, label, slot, policy, forecast, found])
                    events += found[2]+found[3]
                    calls += 1
                    independent += int(item["held_out"])
                    residue += found[4]
                    records.append(found)
            row[label] = records
        data.append(row)
    return ({"trees": len(data), "calls": calls, "held_out_calls": independent,
             "errors": len(errors), "first": errors[:1], "events": events, "residue": residue},
            {"calls": data, "mismatches": errors})

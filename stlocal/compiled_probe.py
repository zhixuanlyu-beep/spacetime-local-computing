"""Inspect an M34 terminal readout implemented by an actual local gate graph."""
import argparse
from fractions import Fraction
import json

from .boolean import checked_roles
from .components import load_library
from .edition import spec
from .mirror_grid import Grid
from .observer_checks import Machine, apply, certify
from .observer_circuit import compile_device
from .observer_probe import tables
from .pulse import payload, trace


def probe(word=None, *, setting="k1/0/off/none", view="joint", method="shared", order="bfs",
          ring=None, exterior=0, high=False, load="low", count=4):
    if (word is None) == (ring is None):
        raise ValueError("supply either binary drives or a mirror ring")
    if (word is not None and set(word)-set("01")) or count < 1:
        raise ValueError("invalid drive or local stopping limit")
    source = tables()
    if view not in spec("M37")["views"] or setting not in source:
        raise ValueError("bad observation or device")
    stats = {}
    if ring is not None:
        grid = Grid(*ring, 2)
        data = payload(grid, exterior, load)
        run = trace(grid, exterior, data, high, count, 4)
        if run["status"] != "ok":
            raise ValueError("ring did not reach the requested observation")
        word = "".join(str(u) for label, u in run["local"] if label == 0)
        inverse = [u for label, u in run["back"] if label == 0]
        stats = {"graph_events": len(run["order"]), "graph_restored": run["restored"],
                 "graph_counter_bits": run["counter_bits"], "at": run["returns"]}
    else:
        inverse = list(map(int, reversed(word)))
    bins, den = spec("M37")["views"][view]
    table = source[setting][view]
    roles = checked_roles(load_library())
    device = compile_device(table, den, roles, order=order, method=method)
    check = certify(device, roles)
    hardware = Machine(device)
    state = ref = events = 0
    r = hardware.prepared
    readings = []
    for symbol in word:
        u = int(symbol)
        state, r, n = apply(hardware, state, r, u, False)
        events += n
        ref = table[ref][1+u]
        values = [(r >> (j*den.bit_length())) & ((1 << den.bit_length())-1) for j in range(bins)]
        probs = [Fraction(a, den) for a in values]
        expected = [Fraction(w, sum(table[ref][0])) for w in table[ref][0]]
        if device.numbering[state] != ref or probs != expected:
            raise ArithmeticError("gate output mismatch")
        readings.append({"state": state, "probabilities": list(map(str, probs))})
    for u in inverse:
        state, r, _ = apply(hardware, state, r, u, True)
    if state or r != hardware.prepared:
        raise ArithmeticError("incomplete restoration")
    return {"setting": setting, "view": view, "drive": word, **stats,
            "states": len(table), "gates_per_visit": check["gates"],
            "depth": check["depth"], "state_bits": check["state"], "wires": check["wires"],
            "work_bits": check["temporary"], "accumulator": check["accumulator"],
            "cursor_bits": check["cursor_bits"], "preparation_x": check["preparation_x"],
            "forward_events_including_returns": events, "readings": readings, "restored": True}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    origin = ap.add_mutually_exclusive_group(required=True)
    origin.add_argument("--word", help="binary drive, chronological order")
    origin.add_argument("--ring", nargs=2, type=int, metavar=("S", "T"))
    ap.add_argument("--count", type=int, default=4)
    ap.add_argument("--high", action="store_true")
    ap.add_argument("--exterior", type=lambda x: int(x, 0), default=0)
    ap.add_argument("--load", choices=("low", "high", "mixed", "fast", "empty", "full"), default="low")
    ap.add_argument("--setting", default="k1/0/off/none")
    ap.add_argument("--view", choices=("joint", "p", "g"), default="joint")
    ap.add_argument("--method", choices=("plain", "shared", "separate"), default="shared")
    ap.add_argument("--order", choices=("bfs", "cycle"), default="bfs")
    try:
        output = probe(**vars(ap.parse_args(argv)))
    except ValueError as error:
        ap.error(str(error))
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()

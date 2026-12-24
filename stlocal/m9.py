"""M9. Search, transfer, and a reversible, occupancy-controlled port matching."""
from dataclasses import asdict
from math import comb
import numpy as np

from . import budget, transfer
from .edition import spec
from .evidence import canonical, check
from .geometry import SPLIT
from .interference import SHAPE, close, evolve, observe, prepare, split
from .junction import Junction, initial_cases, match


def port_case(machine, renamed, initial, cfg):
    b, particle, bits = initial
    start = machine.start(*initial)
    walks = machine.walks(start, limits=cfg["limits"])
    end = walks[0].end
    left, right = machine.lengths
    check(len(walks), comb(left + right, left))
    # The following predictions are applied only after traversing the net.
    orientation = b ^ (particle if machine.coupled else 0)
    check(end.edges, match(("A", "B"), orientation))
    check(end.outgoing, particle)
    ticks = (right, left) if orientation else (left, right)
    if any(tuple(w.ticks.count(x) for x in "AB") != ticks for w in walks):
        raise ValueError("matching or visit count wrong")
    refused = (not machine.router.capacity and bits[1] == 1)
    check(walks[0].blocked, bool(refused))
    back = machine.walks(end, back=True, limits=cfg["limits"])
    if len(back) != len(walks) or any(w.end != start for w in back):
        raise ValueError("entrance or site data not restored")
    rename_start = renamed.start(*initial)
    renamed_walks = renamed.walks(rename_start)
    translate = str.maketrans("AB", "BA")
    renormalized = [(w.events, w.ticks.translate(translate)) for w in renamed_walks]
    check(renormalized, [(w.events, w.ticks) for w in walks])
    base = {"initial": initial, "edges_in": start.edges, "edges_out": end.edges,
            "ticks": ticks, "blocked": refused,
            "forward": [[w.events, w.ticks] for w in walks],
            "inverse": [[w.events, w.ticks] for w in back], "terminal": asdict(end)}
    if refused:
        return {**base, "first_refusal": [*walks[0].events, "pack"]}
    delivered = tuple(lane.delivered[0] for lane in end.routes.lanes)
    check(delivered, (bits[:left], bits[left:]))
    current = start
    peak = 0
    for step in walks[0].events:
        current, _ = machine.step(current, step)
        peak = max(peak, sum(packet.edges == SPLIT for packet in current.routes.buffers))
    identity = np.eye(cfg["basis"], dtype=complex).reshape(*SHAPE, -1)
    worst = 0.
    measurements = {}
    representative = None
    for w in walks:
        matrix = split(evolve(split(identity), w.ticks))
        if representative is None:
            representative = matrix
        close(matrix, representative, "permutation of independent sites")
        for undo in back:
            recovered = split(evolve(split(matrix), undo.ticks, inverse=True))
            worst = max(worst, float(np.max(abs(recovered - identity))))
        for clock in cfg["clock"]:
            result = observe(evolve(prepare(clock), w.ticks))
            check(result, measurements.setdefault(clock, result))
    if worst > cfg["tolerance"]:
        raise ValueError("matrix round trip")
    eig = measurements["eigen"]
    signal = eig["probabilities"][1] - eig["probabilities"][3]
    close(signal, ticks[0] - ticks[1], "signed phase")
    close(eig["visibility"], 1, "eigenstate visibility")
    return {**base, "readout_after_switch_and_sites": 1 + sum(ticks),
            "switch_replacements": int(start.edges != end.edges) * 2,
            "logical_clock_operations": sum(ticks), "peak_aux": peak,
            "measurements": measurements, "signal": signal,
            "round_trips": len(walks) * len(back) * cfg["basis"], "max_error": worst}


def junctions():
    cfg = spec("M9")["junction"]
    total, raw = {}, {}
    for key, lengths in cfg["matrix"].items():
        settings = dict(coupled=key != "disconnected", capacity=int(key != "no_buffer"))
        machine = Junction(tuple(lengths), **settings)
        rename = Junction(tuple(lengths), labels=("B", "A"), **settings)
        cases = [port_case(machine, rename, x, cfg) for x in initial_cases(machine)]
        raw[key] = cases
        valid = [r for r in cases if not r["blocked"]]
        signs = {}
        for r in valid:
            name = "".join(map(str, r["initial"][:2]))
            check(signs.setdefault(name, r["signal"]), r["signal"])
        total[key] = {"cases": len(cases), "refused": len(cases) - len(valid), "signals": signs,
                      "orders_per_case": len(cases[0]["forward"]),
                      "max_error": max(r["max_error"] for r in valid),
                      "peak_aux": max(r["peak_aux"] for r in valid),
                      "basis_round_trips": sum(r["round_trips"] for r in valid)}
    for pair, sign in total["coupled"]["signals"].items():
        if (total["reflected"]["signals"][pair] != -sign or total["equal"]["signals"][pair]
                or total["disconnected"]["signals"][pair] != total["coupled"]["signals"][pair[0]+"0"]):
            raise ValueError("invalid switch control")
    return total, canonical(raw)


def artifacts():
    orders, stream, details = budget.experiment()
    controls, physical = junctions()
    comparison, observations = transfer.experiment()
    return ({"search": orders, "junctions": controls, "transfer": comparison},
            {"M9-prefix.bin.gz": stream, "M9-budgets.json.gz": details,
             "M9-junctions.json.gz": physical, "M9-ic.json.gz": observations})

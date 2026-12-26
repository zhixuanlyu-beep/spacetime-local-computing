"""Run the M34 device under free local scheduling and inspect exact readouts."""
import argparse
from fractions import Fraction
import json

from .mirror_grid import Grid
from .packet import Device, OPEN
from .pulse import forecast, payload, replay, trace
from .spectral import permanent, prediction


def bins(weights, n):
    den = 4**(n+1)
    return {"joint": [str(Fraction(v, den)) for v in weights],
            "P1": str(Fraction(weights[1]+weights[3], den)),
            "G1": str(Fraction(weights[2]+weights[3], den))}


def probe(s, t, *, d=2, word=0, load="low", data=None, high=False, count=3,
          limit=None, budget=4096, clock="k1", q=0, marker="off", cut="none"):
    grid = Grid(s, t, d)
    dev = Device(clock, q, marker, cut)
    if data is None:
        data = payload(grid, word, load)
    if limit is None:
        limit = 2*d
    sources, drives = forecast(grid, word, data, count)
    expected, expected_state = prediction(drives, clock, q, marker, cut)
    run = trace(grid, word, data, high, count, limit, budget)
    actual = replay(run["local"], run["back"], dev)
    pulses = tuple(u for tag, u in run["local"] if tag == OPEN)
    visits = []
    record = permanent(drives, q) if clock == "k1" and marker == "off" and cut == "none" else None
    for i, weights in enumerate(actual["weights"]):
        entry = {"return": i+1, "at_graph_event": run["returns"][i], "source": sources[i],
                 "pulse": pulses[i], **bins(weights, i+1)}
        if record is not None:
            entry["permanent"] = bins(record[i], i+1)
        visits.append(entry)
    completed = run["status"] == "ok"
    return {"device": dev.key, "input": hex(data), "status": run["status"],
            "refused_site": run["rejected"], "events": len(run["order"]),
            "visits": visits, "predicted_pulses": drives, "received_pulses": pulses,
            "checked_prefix": (drives[:len(pulses)] == pulses and
                               actual["weights"] == expected[:len(visits)]),
            "terminal_match": (expected_state == actual["terminal"]) if completed else None,
            "completed_mass": int(completed), "unfinished_mass": int(not completed),
            "packet": {key: actual[key] for key in ("gates", "readout_cnot", "link_controls",
                                                   "packet_wire_hops", "peak_support")},
            "material_peak": run["peak"], "counter_bits": run["counter_bits"],
            "other_inverse": run["other_order"], "restored": run["restored"] and actual["restored"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("s", type=int)
    parser.add_argument("t", type=int)
    parser.add_argument("--word", type=lambda n: int(n, 0), default=0)
    parser.add_argument("--d", type=int, default=2)
    inp = parser.add_mutually_exclusive_group()
    inp.add_argument("--load", choices=("low", "high", "mixed", "fast", "empty", "full"), default="low")
    inp.add_argument("--data", type=lambda n: int(n, 0), help="M33 payload, including any gray lanes")
    parser.add_argument("--count", type=int, default=3, help="stop at this many A returns")
    parser.add_argument("--limit", type=int, help="per-edge capacity, defaults to 2D")
    parser.add_argument("--budget", type=int, default=4096)
    parser.add_argument("--high", action="store_true", help="prefer larger enabled site indices")
    parser.add_argument("--clock", choices=("z", "k0", "k1", "k2", "k3"), default="k1")
    parser.add_argument("--q", type=int, choices=range(4), default=0)
    parser.add_argument("--marker", choices=("off", "keep", "erase"), default="off")
    parser.add_argument("--cut", choices=("none", "matter", "clock", "feedback"), default="none")
    try:
        row = probe(**vars(parser.parse_args(argv)))
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(row, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

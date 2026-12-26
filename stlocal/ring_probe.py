"""Display actual graph returns alongside the exterior-edge forecast."""
import argparse
from collections import Counter
import json

from .ring_counts import bits, envelope
from .ring_engine import execute, prepare, pulses


def query(radius, word, *, levels=None, center=None, gray=False, limit=16,
          returns=12, detail=False):
    if type(radius) is not int or not 3 <= radius <= 32:
        raise ValueError("choose a radius from 3 to 32")
    if type(returns) is not int or not 1 <= returns <= 128 or limit not in (16, 32, 64):
        raise ValueError("bad horizon or gray capacity")
    if center is None:
        if gray or not levels or len(levels) > 128 or set(levels)-{"0", "1"}:
            raise ValueError("use one to 128 activity bits for the vacuum experiment")
        program = pulses(tuple(map(int, levels)))
    else:
        if levels is not None:
            raise ValueError("choose external activity or the moving carrier")
        program = (None,)*returns
    source = prepare(radius, word, center, (0, 2, 2) if gray else ())
    outcome = execute(source, program, limit)
    response = {"radius": radius, "word": word, "negative": word.bit_count(),
                "directions_from_1": "".join("-" if n else "+" for n in bits(radius, word)),
                "mode": "prescribed" if center is None else "carrier",
                "status": outcome["status"], "both_restored": all(outcome["restored"]),
                "counter_bits": outcome["counter_bits"], "cuts": []}
    a, last = 0, Counter()
    for j, turn in enumerate(outcome["returns"], 1):
        a += turn["on"]
        expected = envelope(radius, word, j, a)
        row = {"return": j, "signal": turn["signal"], "active": turn["on"],
               "directionally_possible": expected is not None, "status": turn["status"],
               "predicted_events": None if expected is None else expected.total()-last.total(),
               "executed": len(turn["order"])}
        if detail:
            row["order"] = turn["order"]
            row["predicted_visits"] = None if expected is None else sorted((expected-last).items())
        if turn["status"] == "ok":
            last.update(turn["order"])
            row["exact_sites"] = last == expected
            row["remaining"] = turn["word"].bit_count()
        else:
            row["rejected_positions"] = turn["rejected"]
        response["cuts"].append(row)
    return response


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("radius", type=int)
    parser.add_argument("word", type=lambda s: int(s, 0), help="negative edges, bit 0 starts at site 1")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--levels", help="desired bar activity per return, e.g. 101")
    source.add_argument("--center", type=int, choices=range(4), help="drive all switches by the moving carrier")
    parser.add_argument("--gray", action="store_true")
    parser.add_argument("--limit", type=int, choices=(16, 32, 64), default=16)
    parser.add_argument("--returns", type=int, default=12, help="horizon for the carrier")
    parser.add_argument("--detail", action="store_true")
    try:
        print(json.dumps(query(**vars(parser.parse_args())), indent=2))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

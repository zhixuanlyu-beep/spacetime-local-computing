"""Replay a free-running stream ring up to a local closure, then reverse it."""
import argparse
from fractions import Fraction

from .stream_law import material_turn, predict
from .stream_ring import StreamRing, unpacked
from .stream_runs import free


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("s", type=int, nargs="?", default=2, help="slow path length")
    parser.add_argument("t", type=int, nargs="?", default=4, help="fast path length")
    parser.add_argument("--word", type=int, default=0, help="external orientation word")
    parser.add_argument("--bits", default="110", help="t-1 occupations, B to A")
    parser.add_argument("--delays", nargs=2, default=("000", "000"), metavar=("A", "B"))
    parser.add_argument("--visits", type=int, default=56, help="A center count to stop at")
    parser.add_argument("--order", choices=("low", "high"), default="low")
    parser.add_argument("--off", action="store_true", help="same transport with no attachment")
    parser.add_argument("--trace", action="store_true", help="print local reads and both orders")
    args = parser.parse_args()
    try:
        ring = StreamRing(args.s, args.t, enabled=not args.off)
        if any(len(q) != 3 or set(q)-{"0", "1"} for q in args.delays):
            raise ValueError("supply two three-bit strings, oldest sample first")
        start = ring.entrance(args.word, args.bits, tuple(int(q, 2) for q in args.delays))
        cycle = predict(ring, start)
        run = free(ring, start, args.visits, args.order == "high", args.trace)
    except ValueError as exc:
        parser.error(str(exc))
    width = material_turn(ring, start, cycle)
    print(f"Incoming A={cycle.inputs[0]}, B={cycle.inputs[1]}")
    print(f"Material return F={cycle.length}, C={cycle.visits}, F/C={Fraction(cycle.length, cycle.visits)}, "
          f"events={sum(cycle.quotas)}, peak legal choices in one extension={width}")
    if args.trace:
        print("visit  events  fast  F%4  C%4  chord  delay")
        for visit, (work, k, f, c, long, q) in enumerate(run["read"], 1):
            print(f"{visit:5} {work:7} {k:5} {f:4} {c:4} {long:6}    {q:03b}")
        print("forward", *run["path"])
        print("inverse", *run["undo"])
    stop = run["stop"]
    print(f'A stopped at C={args.visits}, F={run["read"][-1][1]}, hands={stop.read(0)}, '
          f'path={unpacked(stop.cells, ring.t-1)}, events={run["events"]}')
    print(f'Restored every physical bit. Inverse departs from literal reversal={run["inverse_reorders"]}')


if __name__ == "__main__":
    main()

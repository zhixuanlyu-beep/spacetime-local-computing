"""M61. Read a local observer at its own activation, without projecting a state."""
import argparse
from fractions import Fraction

from .observer_orbit import predicted
from .observer_permits import Permits
from .observer_trial import pair, probability
from .observer_wave import Apparatus
from .stream_law import predict


def show(value):
    if value is None:
        return "-"
    a, b, n = value
    return str(Fraction(a, n)) if b == 0 else f"({a}{b:+}sqrt(2))/{n}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slow", type=int, default=3)
    parser.add_argument("--word", type=int, default=0)
    parser.add_argument("--prefix", default="1", help="common left bits preceding 10 and 01")
    parser.add_argument("--hand", choices=["z", "k0", "k1", "k2", "k3"], default="k1")
    parser.add_argument("--phase", type=int, choices=range(4), default=1)
    parser.add_argument("--capacity", type=int, choices=range(4), default=3)
    parser.add_argument("--marker", default="last", help="last, absent, dense or B-word slot")
    parser.add_argument("--reads", type=int, default=6, help="O permits if absent, activations otherwise")
    parser.add_argument("--trace", action="store_true", help="include register weights and address lists")
    opts = parser.parse_args()
    try:
        ctrl = Permits(opts.slow, len(opts.prefix)+3, opts.word)
        t = ctrl.ring.t
        pos = (t-2 if opts.marker == "last" else opts.marker if opts.marker in ("dense", "absent")
               else int(opts.marker))
        info = pair(Apparatus(ctrl), opts.prefix, opts.hand, opts.phase, opts.capacity, pos,
                    opts.reads, detail=opts.trace)
    except ValueError as e:
        parser.error(str(e))
    runs = info["runs"]
    print(f"{len(ctrl.pairs)} permissions, {t+5} marker slots, 1 latch, {opts.capacity} observer bits")
    print(" O #   min..max    low   high   P(latch)   P(newest)")
    for i, j in enumerate(info["fires"]):
        latch, slot = probability(info["joint"][i], opts.capacity)
        x, y = ctrl.interval(j)
        print(f"{j:4}  {x:4}..{y:<4} {runs[0]['work'][i]:5} {runs[1]['work'][i]:6} "
              f"{show(latch):>10} {show(slot):>11}")
        if opts.trace:
            print("    [scale, [joint label, integer weight, sqrt(2) weight]]", info["joint"][i])
    if not info["fires"]:
        print(f"No local reads during {opts.reads} O permissions.")
    print(f"Observer CNOTs and adjacent swaps per run: {info['cost']}. Both inverse runs restored.")
    if pos == t-2:
        p = predict(ctrl.ring, ctrl.ring.entrance(opts.word, opts.prefix+"10"))
        order = predicted(opts.capacity, int(opts.prefix[-1]), p.length, p.visits)
        print(f"Exact operator period at full returns: {order} turns.")
    if opts.trace:
        for i, r in enumerate(runs):
            print(i, "forward", *r["path"])
            print(i, "reverse", *r["undo"])


if __name__ == "__main__":
    main()

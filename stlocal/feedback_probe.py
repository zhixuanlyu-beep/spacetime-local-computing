"""Recompute one M54 feedback experiment. Fractions include branch-weighted F counts."""
from argparse import ArgumentParser
from fractions import Fraction
import json

from .chamber import Ring
from .edition import spec
from .feedback_run import plans, trial
from .pulse_order import SHARED


def value(effect, source):
    u, v, x, y, d = effect
    if source in ("left", "right"):
        return str(Fraction(u if source == "left" else v, d))
    delta = 0 if source == "mixed" else (x, -y, -x, y)[int(source)]
    return str(Fraction(u+v+2*delta, 2*d))


def probe(s=2, t=4, word=0, site=7, clock="k1", q=1, source="1", pairs=5,
          control="base", splice=False, trace=False):
    ring = Ring(s, t)
    if site not in ring.swaps or t < 4:
        raise ValueError("need two nonadjacent ends and an interior site")
    if splice and control == "shape":
        raise ValueError("the shape cut already fixes the branch")
    board, paths = plans(ring, word, pairs)
    results = {}
    choices = (None, 0, 1) if splice else (None,)
    for pin in choices:
        data = trial(board, paths, word, site, clock, q, control, pin)
        key = "unforced" if pin is None else f"first_{pin}"
        values = {k: [{name: value(row, source) for name, row in r.items()} for r in rows]
                  for k, rows in data.items()}
        results[key] = values
    if trace:
        results["timeline"] = [[j, x, k, sel] for j, (x, k, sel) in enumerate(paths[0].events, 1)
                               if x == site or (sel == SHARED and x in (ring.a.fast, ring.a.center))]
    results["columns_restored"] = len(choices)*4
    return results


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("s", type=int, nargs="?", default=2)
    parser.add_argument("t", type=int, nargs="?", default=4)
    parser.add_argument("--word", type=int, default=0)
    parser.add_argument("--site", type=int)
    parser.add_argument("--clock", choices=("z", "k1"), default="k1")
    parser.add_argument("--q", type=int, choices=range(4), default=1)
    parser.add_argument("--source", choices=("0", "1", "2", "3", "mixed", "left", "right"), default="1",
                        help="relative quarter-turn, incoherent mixture, or an individual input")
    parser.add_argument("--pairs", type=int, default=5)
    parser.add_argument("--control", choices=spec("M54")["controls"], default="base")
    parser.add_argument("--splice", action="store_true", help="also force each first-pair branch")
    parser.add_argument("--trace", action="store_true")
    a = parser.parse_args()
    try:
        result = probe(a.s, a.t, a.word, a.s+a.t+1 if a.site is None else a.site, a.clock,
                       a.q, a.source, a.pairs, a.control, a.splice, a.trace)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

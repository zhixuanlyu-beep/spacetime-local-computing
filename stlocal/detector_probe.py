"""Run a local M52 detector and undo it. No archive or precedence table needed."""
from argparse import ArgumentParser
from fractions import Fraction
import json

from .chamber import Ring
from .first_record import SWITCH, law, online
from .issuer_checks import POLICIES
from .local_issuer import Issuer
from .record_station import readings


def describe(row):
    data = readings(row)
    return {"effect": row, "quarter_turns": [str(Fraction(*p)) for p in data["pure"]],
            "mixture": str(Fraction(*data["mixed"]))}


def probe(s, t, word, site, visit, switch="zero", clock="z", q=0,
          policy="low", tag=False, swap=False, trace=False):
    ring = Ring(s, t)
    board = Issuer(ring, 0)
    hits, forward, reverse = online(board, word, site, clock, q, switch, policy,
                                    visit, tag=tag, mix=not swap)
    result = {"memory": "D = parity of all outgoing left occupations",
              "inputs": {"s": s, "t": t, "word": word, "site": site, "switch": switch,
                         "clock": clock, "q": q, "tag": tag, "swap": swap, "policy": policy},
              "readings": [{"visit": i, "work": k, **describe(row)}
                           for i, (k, row) in enumerate(hits, 1)],
              "different_inverse": reverse != forward[::-1], "restored": True}
    if not tag and not swap:
        want = law(t, word >> (s-1), ring.fast.index(site), switch)
        if hits[0][1] != want:
            raise ArithmeticError(("first-visit prediction failed", hits[0][1], want))
        result["first_prediction"] = want
    if trace:
        result.update(forward=forward, reverse=reverse)
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("s", type=int, nargs="?", default=2)
    parser.add_argument("t", type=int, nargs="?", default=4)
    parser.add_argument("--word", type=int, default=0)
    parser.add_argument("--site", type=int, help="physical site, default last interior station")
    parser.add_argument("--visit", type=int, default=1, help="show this many successive visits")
    parser.add_argument("--switch", choices=SWITCH, default="zero")
    parser.add_argument("--clock", choices=("z", "k1"), default="z")
    parser.add_argument("--q", type=int, choices=range(4), default=0)
    parser.add_argument("--order", choices=POLICIES, default="low")
    parser.add_argument("--tag", action="store_true", help="keep an orthogonal which-input record")
    parser.add_argument("--swap", action="store_true", help="no mixing, still write parity")
    parser.add_argument("--trace", action="store_true", help="show all (site, selector) pulses")
    args = parser.parse_args()
    x = args.s+args.t+1 if args.site is None else args.site
    try:
        data = probe(args.s, args.t, args.word, x, args.visit, args.switch, args.clock,
                     args.q, args.order, args.tag, args.swap, args.trace)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()

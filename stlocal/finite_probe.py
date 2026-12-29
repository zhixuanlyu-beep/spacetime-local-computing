"""Replay a bounded M57 controller, compare exact prices, and expose the common-prefix game."""
from argparse import ArgumentParser
from fractions import Fraction
import json

from .edition import spec
from .evidence import check
from .finite_price import archive, game, interval, lines
from .finite_trial import policies, price, request, service
from .m57 import material


def inspect(case, cap, bank, order, key, rate, paid, start, length):
    cfg = spec("M57")
    if (case not in {f+"/"+k for f in cfg["folds"] for k in cfg["families"]}
            or cap not in cfg["gates"] or bank not in cfg["banks"] or order not in cfg["orders"]):
        raise ValueError("unknown M57 condition")
    if start not in range(320) or length < 0 or start+length > 320 or rate < 0:
        raise ValueError("require 0 <= start < 320, 0 <= length <= 320-start and rate >= 0")
    choices = {":".join(filter(None, p)): p for p in policies(cfg)}
    if key not in choices:
        raise ValueError("unregistered method or admission rule")
    data = material()
    block = f"{case}/{cap}/{bank}"
    fixed = archive()[block]
    row = fixed["orders"][order]
    policy = choices[key]
    corpus = data["cases"][case]
    requests = [request(t, policy[0], data["programs"]) for t in corpus["tables"]]
    stream = (requests[i] for i in corpus["orders"][order])
    trace = []
    front, bill = service(stream, policy, cap, cfg["banks"][bank], trace=trace)
    check(fixed["front"][key], front)
    check(row[key], bill)
    costs = {k: price(v, rate, paid) for k, v in row.items()}
    best = min(costs.values())
    offers = lines(row, paid)
    results = {"block": block, "order": order, "method": key, "word_price": str(rate),
               "includes_training": paid, "fixed": offers[key][0], "accesses": offers[key][1],
               "price": str(costs[key]), "lowest": str(best), "excess": str(costs[key]-best),
               "winners": sorted(k for k, v in costs.items() if v == best),
               "support": interval(key, offers),
               "commitment_at_unit_price_with_training": game(fixed["orders"], cfg["orders"]),
               "bill_at_unit_price_with_training": bill}
    visits = []
    for item in trace:
        if start <= item["job"] < start+length:
            view = dict(item)
            for name in ("expired", "victims"):
                if name in view:
                    view[name] = [f"{v:016x}" for v in view[name]]
            view["tag"] = f"{view['tag']:016x}"
            view["accrued_unit_price"] = view.pop("invoice")
            visits.append(view)
    results["visits"] = visits
    return results


def main():
    cfg = spec("M57")
    p = ArgumentParser(description=__doc__)
    p.add_argument("fold", choices=cfg["folds"])
    p.add_argument("family", choices=cfg["families"])
    p.add_argument("order", choices=cfg["orders"])
    p.add_argument("gates", type=int, choices=cfg["gates"])
    p.add_argument("bank", choices=cfg["banks"])
    p.add_argument("--method", default="shortest:gap",
                   choices=[":".join(filter(None, row)) for row in policies(cfg)])
    p.add_argument("--rate", default="1", help="nonnegative integer, decimal or fraction")
    p.add_argument("--ready", action="store_true", help="waive initial training only")
    p.add_argument("--start", type=int, default=64, help="first job, zero based")
    p.add_argument("--length", type=int, default=2)
    args = p.parse_args()
    try:
        measured = inspect(args.fold+"/"+args.family, args.gates, args.bank, args.order,
                           args.method, Fraction(args.rate), not args.ready, args.start, args.length)
    except (ValueError, ZeroDivisionError) as exc:
        p.error(str(exc))
    print(json.dumps(measured, indent=2))


if __name__ == "__main__":
    main()

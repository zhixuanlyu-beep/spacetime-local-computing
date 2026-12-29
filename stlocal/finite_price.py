"""M57 retrospective tariff intervals and lower bounds for a fixed policy commitment."""
from argparse import ArgumentParser
from fractions import Fraction as Q
import gzip
from hashlib import sha256
from itertools import combinations
import json

from .edition import spec
from .evidence import canonical, check, parse
from .finite_trial import price, request, service
from .m57 import material
from .protocol import ROOT

DESIGN = "6a67ed52e4933b54b71af1c24755b63f755d17bbc15f74bf9a8495640fdba884"
REPORT = ROOT/"benchmarks/M57-price.json"
WITNESSES = ROOT/"benchmarks/M57-price.json.gz"
ACTIONS = ("cold", "gap", "lru", "one")


def archive():
    protocol = (ROOT/"experiments/m57_price.json").read_bytes()
    check(sha256(protocol).hexdigest(), DESIGN)
    primary = (ROOT/"results/M57.json").read_bytes()
    check(sha256(primary).hexdigest(), parse(protocol)["prior"])
    name = "M57-invoices.json.gz"
    buf = gzip.decompress((ROOT/"results"/name).read_bytes())
    check(sha256(buf).hexdigest(), parse(primary)["raw_sha256"][name])
    return parse(buf)


def lines(invoices, trained=True):
    return {k: (price(v, 0, trained), sum(v["traffic"].values())) for k, v in invoices.items()}


def interval(k, offers):
    """q >= 0 and a + b q <= c + d q for every other offer."""
    a, b = offers[k]
    lower = {Q(0): ["domain"]}
    upper, equal, beats = {}, [], []
    for other, (c, d) in offers.items():
        if k == other:
            continue
        if b == d:
            if c == a:
                equal.append(other)
            elif c < a:
                beats.append(other)
        else:
            side = lower if b < d else upper
            side.setdefault(Q(c-a, b-d), []).append(other)
    lo = max(lower)
    hi = min(upper) if upper else None
    return {"possible": not beats and (hi is None or hi >= lo),
            "lower": str(lo), "upper": str(hi) if hi is not None else None,
            "lower_by": sorted(lower[lo]), "upper_by": sorted(upper[hi]) if upper else [],
            "same": sorted(equal), "dominated_parallel": sorted(beats)}


def linear(rows, rhs):
    """Small exact system. A singular candidate supplies no vertex."""
    matrix = [list(map(Q, [*coeffs, result])) for coeffs, result in zip(rows, rhs, strict=True)]
    for j in range(len(matrix)):
        pivot = next((i for i in range(j, len(matrix)) if matrix[i][j]), None)
        if pivot is None:
            return
        matrix[j], matrix[pivot] = matrix[pivot], matrix[j]
        divisor = matrix[j][j]
        matrix[j] = [v/divisor for v in matrix[j]]
        for i, row in enumerate(matrix):
            if i != j and row[j]:
                matrix[i] = [x-row[j]*y for x, y in zip(row, matrix[j], strict=True)]
    return tuple(row[-1] for row in matrix)


def lottery(payoff, minimize=True):
    """Mix rows. At a vertex with k positive masses there are k tight alternatives."""
    n, m = len(payoff), len(payoff[0])
    candidates = []
    for count in range(1, min(n, m)+1):
        for support in combinations(range(n), count):
            for tight in combinations(range(m), count):
                system = [[payoff[i][j] for i in support]+[-1] for j in tight]
                result = linear(system+[[1]*count+[0]], [0]*count+[1])
                if result is None or min(result[:-1]) < 0:
                    continue
                mix = [Q(0)]*n
                for i, p in zip(support, result[:-1], strict=True):
                    mix[i] = p
                cost = [sum(p*x for p, x in zip(mix, column, strict=True)) for column in zip(*payoff)]
                v = result[-1]
                if (max(cost) if minimize else min(cost)) == v:
                    candidates.append((v if minimize else -v, mix, cost))
    score, mass, costs = min(candidates)
    return {"value": str(score if minimize else -score),
            "mass": list(map(str, mass)), "against": list(map(str, costs))}


def game(batch, orders):
    winning = [min(price(r) for r in batch[o].values()) for o in orders]
    losses = [[price(batch[o]["shortest:"+r])-u for o, u in zip(orders, winning, strict=True)]
              for r in ACTIONS]
    worst = [max(row) for row in losses]
    policy = lottery(losses)
    nature = lottery(list(zip(*losses)), False)
    check(policy["value"], nature["value"])
    if not 0 <= Q(policy["value"]) <= min(worst):
        raise ArithmeticError("invalid game bounds")
    return dict(actions=ACTIONS, futures=orders, optimum=winning, regret=losses,
                worst=worst, deterministic=min(worst), policy=policy, nature=nature)


def common(cfg, corpus, fees, cap, banks, jobs):
    """Repeat the prefix with no suffix present. No policy sees continuation data."""
    seq = corpus["orders"][cfg["orders"][0]][:64]
    for key in cfg["orders"]:
        check(corpus["orders"][key][:64], seq)
    for rule in ACTIONS:
        recorded = fees["front"]["shortest:"+rule]
        prefix, _ = service((jobs[i] for i in seq), ("shortest", rule, ""), cap, banks)
        check(recorded, prefix)
    return sha256(canonical([corpus["tables"][i]["truth"] for i in seq])).hexdigest()


def support(cases, select):
    rows = [(name, k, row["upper"]) for name, entries in cases.items()
            for k, row in entries.items() if select(k) and row["possible"]]
    if not rows:
        return {"count": 0, "last": None, "witnesses": []}
    top = None if any(x is None for _, _, x in rows) else str(max(Q(x) for _, _, x in rows))
    return {"count": len(rows), "last": top,
            "witnesses": [[c, k] for c, k, stop in rows if stop == top]}


def compute():
    data = archive()
    source, cfg = material(), spec("M57")
    history = {case: [request(t, "shortest", source["programs"]) for t in c["tables"]]
               for case, c in source["cases"].items()}
    ranges, games = {"trained": {}, "ready": {}}, {}
    for key, batch in data.items():
        case, cap, bank = key.rsplit("/", 2)
        corpus = source["cases"][case]
        proof = common(cfg, corpus, batch, int(cap), cfg["banks"][bank], history[case])
        games[key] = dict(prefix=proof, **game(batch["orders"], cfg["orders"]))
        for order, candidates in batch["orders"].items():
            for phase in ranges:
                offers = lines(candidates, phase == "trained")
                ranges[phase][key+"/"+order] = {k: interval(k, offers) for k in offers}
    maximum = {}
    for stage, block in ranges.items():
        maximum[stage] = {
            "grouped": support(block, lambda k: k.startswith("groups/")),
            "learned": support(block, lambda k: "/learned:" in k),
            "all_retention": support(block, lambda k: not k.endswith(":cold"))}
    deterministic = {k: r["deterministic"] for k, r in games.items()}
    mixed = {k: Q(r["policy"]["value"]) for k, r in games.items()}
    main = {"design": DESIGN, "last": maximum,
            "blocks": len(games), "zero": sorted(k for k, x in mixed.items() if x == 0),
            "lottery_improves": sum(v < deterministic[k] for k, v in mixed.items()),
            "worst_pure": max((v, k) for k, v in deterministic.items()),
            "worst_mixed": [str(max(mixed.values())), max(mixed, key=mixed.get)]}
    evidence = canonical(dict(ranges=ranges, games=games))
    main["sha256"] = sha256(evidence).hexdigest()
    return main, evidence


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    summary, records = compute()
    if args.write:
        WITNESSES.write_bytes(gzip.compress(records, mtime=0))
        REPORT.write_text(json.dumps(summary, indent=2, sort_keys=True)+"\n")
    else:
        check(parse(REPORT.read_bytes()), summary)
        if gzip.decompress(WITNESSES.read_bytes()) != records:
            raise ValueError("incorrect price or lottery claim")
    print("M57 critical prices and commitment", summary["blocks"], "blocks,",
          len(summary["zero"]), "with zero regret")


if __name__ == "__main__":
    main()

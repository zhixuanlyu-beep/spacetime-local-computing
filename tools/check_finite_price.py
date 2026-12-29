"""Verify M57 lower-envelope cells and exact game certificates without importing stlocal."""
from fractions import Fraction as F
import gzip
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def require(condition, note):
    if not condition:
        raise ValueError(f"M57 price check failed: {note}")


def load(file, expected=None):
    buf = (ROOT/file).read_bytes()
    if file.endswith(".gz"):
        buf = gzip.decompress(buf)
    if expected:
        require(sha256(buf).hexdigest() == expected, file)
    return json.loads(buf)


def tariff(row, trained):
    fixed = sum(row["cost"].values())+sum(row["fees"].values())
    if not trained:
        fixed -= row["cost"]["training"]
    return fixed, sum(row["traffic"].values())


def cells(rows, paid, proof):
    """Any boundary of the true envelope is an intersection of two affine costs."""
    curves = {k: tariff(r, paid) for k, r in rows.items()}
    points = {F(0)}
    require(proof.keys() == curves.keys() and len(curves) == 29, "options")
    for name, (a, b) in curves.items():
        claim = proof[name]
        lo = F(claim["lower"])
        hi = None if claim["upper"] is None else F(claim["upper"])
        require(lo >= 0, "negative price")
        points.add(lo)
        if hi is not None and hi >= 0:
            points.add(hi)
        ties, strict, floor, ceiling = set(), set(), set(), set()
        if lo == 0:
            floor.add("domain")
        for k, (c, d) in curves.items():
            if name == k:
                continue
            if b == d:
                if a == c:
                    ties.add(k)
                elif a > c:
                    strict.add(k)
                continue
            cross = F(a-c, d-b)
            if cross >= 0:
                points.add(cross)
            if b < d:
                require(cross <= lo, "incorrect lower bound")
                if cross == lo:
                    floor.add(k)
            else:
                require(hi is not None and cross >= hi, "incorrect upper bound")
                if cross == hi:
                    ceiling.add(k)
        require(floor and sorted(floor) == claim["lower_by"], "lower witnesses")
        require((hi is None or ceiling) and sorted(ceiling) == claim["upper_by"], "upper witnesses")
        require(sorted(ties) == claim["same"] and sorted(strict) == claim["dominated_parallel"],
                "equal slopes")
        require(claim["possible"] == (not strict and (hi is None or lo <= hi)), "empty set")
    points = sorted(points)
    samples = points + [(x+y)/2 for x, y in zip(points, points[1:])] + [points[-1]+1]
    allowed = {k: (F(v["lower"]), None if v["upper"] is None else F(v["upper"]))
               for k, v in proof.items() if v["possible"]}
    for q in samples:
        fees = {k: a*q.denominator+b*q.numerator for k, (a, b) in curves.items()}
        floor = min(fees.values())
        true = {k for k, v in fees.items() if v == floor}
        predicted = {k for k, (lo, hi) in allowed.items() if lo <= q and (hi is None or hi >= q)}
        require(true == predicted, (q, true, predicted))
    return len(samples)


def expectation(proof, rows):
    weights = list(map(F, proof["mass"]))
    require(min(weights) >= 0 and sum(weights) == 1, "lottery mass")
    realized = [sum(p*r for p, r in zip(weights, col, strict=True))
                for col in zip(*rows, strict=True)]
    require(list(map(F, proof["against"])) == realized, "cost against pure response")
    return realized


def commitment(block, claim, tasks):
    actions = ["cold", "gap", "lru", "one"]
    orders = ["pairs", "runs", "return"]
    require(claim["actions"] == actions and claim["futures"] == orders, "game labels")
    fee = []
    for order in orders:
        ids = tasks["orders"][order][:64]
        data = [tasks["tables"][t]["truth"] for t in ids]
        require(sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest() ==
                claim["prefix"], "different prefix")
        fee.append({k: sum(tariff(r, True)) for k, r in block["orders"][order].items()})
    best = [min(prices.values()) for prices in fee]
    regret = [[prices["shortest:"+k]-lowest for prices, lowest in zip(fee, best, strict=True)]
              for k in actions]
    worst = list(map(max, regret))
    require(best == claim["optimum"] and regret == claim["regret"] and worst == claim["worst"]
            and min(worst) == claim["deterministic"], "pure cost")
    upper = max(expectation(claim["policy"], regret))
    lower = min(expectation(claim["nature"], list(zip(*regret))))
    require(lower == F(claim["nature"]["value"]) == F(claim["policy"]["value"]) == upper,
            "minimax gap")
    return min(worst), upper


def main():
    summary = load("benchmarks/M57-price.json")
    evidence = load("benchmarks/M57-price.json.gz", summary["sha256"])
    primary = load("results/M57.json", load("experiments/m57_price.json", summary["design"])["prior"])
    tasks = load("experiments/m57_programs.json.gz", primary["result"]["programs"])
    bills = load("results/M57-invoices.json.gz", primary["raw_sha256"]["M57-invoices.json.gz"])
    checks = 0
    pure, mixed = {}, {}
    for k, block in bills.items():
        pure[k], mixed[k] = commitment(block, evidence["games"][k], tasks["cases"][k.rsplit("/", 2)[0]])
        for order, rows in block["orders"].items():
            for phase in ("trained", "ready"):
                checks += cells(rows, phase == "trained", evidence["ranges"][phase][k+"/"+order])
    require(summary["blocks"] == len(pure) == 54, "missing history")
    require(summary["zero"] == sorted(k for k, v in mixed.items() if v == 0), "zero regret")
    require(summary["lottery_improves"] == sum(pure[k] > v for k, v in mixed.items()), "strict gains")
    for label, values in (("pure", pure), ("mixed", mixed)):
        v, key = summary["worst_"+label]
        require(F(v) == values[key] == max(values.values()), "worst block")
    for phase, table in evidence["ranges"].items():
        for group, choose in (("grouped", lambda k: k.startswith("groups/")),
                              ("learned", lambda k: "/learned:" in k),
                              ("all_retention", lambda k: not k.endswith(":cold"))):
            rows = [(c, k, v["upper"]) for c, region in table.items() for k, v in region.items()
                    if choose(k) and v["possible"]]
            claim = summary["last"][phase][group]
            highest = max((F(v) for _, _, v in rows if v is not None), default=None)
            if any(v is None for _, _, v in rows):
                highest = None
            last = str(highest) if highest is not None else None
            require(claim["count"] == len(rows) and claim["last"] == last and
                    sorted(claim["witnesses"]) == sorted([c, k] for c, k, v in rows if v == last),
                    "price endpoints")
    print("M57 price samples", checks, "exact paired game bounds", len(pure))


if __name__ == "__main__":
    main()

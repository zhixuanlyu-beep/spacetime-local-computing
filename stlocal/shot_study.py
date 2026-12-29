"""Check every smaller integer shot count without a monotonicity assumption."""
from argparse import ArgumentParser
from fractions import Fraction
import gzip
from hashlib import sha256
import json
import sys

from .adaptive_study import Observer, allocation, certificate
from .edition import spec
from .evidence import canonical, check, parse
from .protocol import ROOT
from .question_study import frozen
from .shot_game import Sampler, UNIT

PROTOCOL = "dbdb8e4d1a2d1b6e19e6105dcabaf255b7e71a5f438dfc4079997aedc9539fae"
REPORT = ROOT/"benchmarks/M55-shots.json"
ARCHIVE = ROOT/"benchmarks/M55-shots.json.gz"


def load():
    data = (ROOT/"experiments/m55_shots.json").read_bytes()
    check(sha256(data).hexdigest(), PROTOCOL)
    cfg = parse(data)
    doc = certificate()
    check(sha256(canonical(doc["policies"])).hexdigest(), cfg["policies_sha256"])
    return cfg, Observer(frozen(spec("M55")), doc)


def survey(game, n):
    rows = [game.bounds(i, n) for i in range(len(game.observer.ids))]
    if not all(0 <= low <= high <= UNIT and high-low <= game.budget for low, high in rows):
        raise ArithmeticError("unexpected probability interval")
    worst = min(range(len(rows)), key=rows.__getitem__)
    return rows, {"worst": game.observer.ids[worst], "lower": min(x for x, _ in rows),
                  "upper": min(y for _, y in rows)}


def diagnose(game, n, index):
    lo, hi = game.bounds(index, n, early=True)
    if 100*lo < 99*UNIT <= 100*hi:
        lo, hi = game.bounds(index, n)
        if 100*lo < 99*UNIT <= 100*hi:
            raise ArithmeticError("increase precision")
    return hi if 100*hi < 99*UNIT else None


def calibrate(game, grid):
    o, count = game.observer, game.budget
    known = allocation(o.choices[count], o.gap)
    samples, rows = {}, {}
    for n in grid:
        rows[str(n)], samples[str(n)] = survey(game, n)
    # Try a hard label first to accelerate rejection. Every negative result
    # still has a certified witness. A positive result always covers all labels.
    order = list(range(len(o.ids)))
    first = o.ids.index(samples[str(grid[-1])]["worst"])
    order.remove(first)
    order.insert(0, first)
    failed = []
    for n in range(1, known["shots_each"]+1):
        reject = None
        for i in order:
            upper = diagnose(game, n, i)
            if upper is not None:
                failed.append([o.ids[i], upper])
                reject = i
                break
        if reject is None:
            break
        order.remove(reject)
        order.insert(0, reject)
    else:
        raise ArithmeticError("Hoeffding allocation failed")
    table, minimum = survey(game, n)
    if minimum["lower"]*100 < 99*UNIT or len(failed)+1 != n:
        raise ArithmeticError("incomplete minimum")
    next_table, after = survey(game, n+1)
    stats = {"grid": samples, "minimum": {**minimum, "n": n, "shots": n*count,
                                          "visits": n*known["visits"]},
             "next": after, "hoeffding": known, "excluded": len(failed)}
    detail = {"minimum": table, "next": next_table, "grid": rows, "failed": failed}
    return stats, detail


def build(cfg, observer):
    record, ledger = {}, {}
    for budget in sorted(observer.choices):
        key = str(budget)
        result, detail = calibrate(Sampler(observer, budget), cfg["grid"])
        record[key], ledger[key] = result, detail
        print("M55 shots", budget, result["minimum"], result["next"], file=sys.stderr, flush=True)
    raw = canonical(ledger)
    return {"protocol": PROTOCOL, "unit": UNIT, "policies": record,
            "raw_sha256": sha256(raw).hexdigest()}, raw


def verify_minima(observer, report, doc):
    """Reconfirm all lower and upper bounds without trusting the search order."""
    check(report["unit"], UNIT)
    check(report["protocol"], PROTOCOL)
    check(sha256(canonical(doc)).hexdigest(), report["raw_sha256"])
    check(sorted(report["policies"]), sorted(map(str, observer.choices)))
    for key, stats in report["policies"].items():
        game, proofs = Sampler(observer, int(key)), doc[key]
        meta = stats["minimum"]
        n = meta["n"]
        if n != len(proofs["failed"])+1 or n != stats["excluded"]+1:
            raise ValueError("missing smaller N")
        for j, (ident, hi) in enumerate(proofs["failed"], 1):
            if 100*hi >= 99*UNIT or diagnose(game, j, observer.ids.index(ident)) != hi:
                raise ValueError("invalid rejecting class")
        data, info = survey(game, n)
        check(data, proofs["minimum"])
        if info["lower"]*100 < 99*UNIT:
            raise ValueError("inadequate uniform allocation")
        costs = allocation(observer.choices[int(key)], observer.gap)
        check(stats["hoeffding"], costs)
        check(meta, {**info, "n": n, "shots": n*int(key), "visits": n*costs["visits"]})
        data, info = survey(game, n+1)
        check(data, proofs["next"])
        check(info, stats["next"])


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--policy", type=int, choices=(9, 10, 11))
    parser.add_argument("--shots", type=int, help="copies per question for a single policy")
    args = parser.parse_args()
    cfg, observer = load()
    if args.policy is not None or args.shots is not None:
        if args.write or args.policy is None or args.shots is None or not 1 <= args.shots <= 4096:
            parser.error("supply --policy and --shots in 1..4096 without --write")
        _, info = survey(Sampler(observer, args.policy), args.shots)
        bounds = [str(Fraction(info[k], UNIT)) for k in ("lower", "upper")]
        print(json.dumps({"worst_label_by_lower_bound": info["worst"], "success_bounds": bounds,
                          "success_approx": info["lower"]/UNIT}, indent=2))
        return
    report, raw = build(cfg, observer)
    if args.write:
        REPORT.write_text(json.dumps(report, sort_keys=True, indent=2)+"\n")
        ARCHIVE.write_bytes(gzip.compress(raw, mtime=0))
    else:
        check(report, parse(REPORT.read_bytes()))
        if gzip.decompress(ARCHIVE.read_bytes()) != raw:
            raise ValueError("incorrect shot archive")
    print("M55 finite-shot probabilities OK", len(report["policies"]))


if __name__ == "__main__":
    main()

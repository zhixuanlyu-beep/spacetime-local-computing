"""Post-primary M36 rent sensitivity with integer certificates for exact thresholds."""
from argparse import ArgumentParser
from fractions import Fraction
import gzip
from hashlib import sha256
import json

from .bundles import Choice, installation, intervals, per_call
from .edition import spec
from .evidence import canonical, check, parse, path_for
from .group_service import bind, execute
from .hindsight import PATH, describe, situation
from .m36 import SEALED
from .protocol import ROOT
from .store_search import compute, optimum, priced

PROTOCOL = "2f27d8f00faa3a080d647f4fe9bc4f294aa0a51f69b7506461b7560ec041f12b"
REPORT = ROOT/"benchmarks/M36-rent.json"
BOUNDS = ROOT/"benchmarks/M36-rent-bounds.json.gz"


def ratio(goal, base, exposure):
    if exposure <= 0:
        raise ValueError("threshold witness needs positive rent exposure")
    answer = Fraction(goal-base+exposure, exposure)
    if answer <= 0:
        raise ValueError("need a strictly winning free-rent seed")
    return answer


def design(blocks, active, limits, rate):
    d = rate.denominator
    offset = (rate.numerator-d)*len(active)
    best = {0: ((0, 0, ()), ())}
    for i, chip in intervals(limits["width"], blocks, limits):
        j = i+chip.size
        count = 1 if j == len(blocks) else 2
        price = d*per_call(chip.program, active)+offset
        (cost, calls, sizes), trace = best[i]
        score = cost+price*count, calls+count, sizes+(-chip.size,)
        if j not in best or score < best[j][0]:
            best[j] = score, trace+(chip,)
    key, chunks = best[len(blocks)]
    return Choice(chunks, key[0], ())


def realize(tasks, keys, keep, cap, method, limits, rate, value):
    active = frozenset(keys[i] for i in keep)
    layouts = [design(blocks, active, limits, rate) for _, blocks in tasks]
    catalog, tape = bind(limits["width"], tasks, layouts, keys)
    service = execute(method, catalog, tape, limits, keep, cap)
    rent = service["events"].get("retain", 0)
    check(rent, len(keep)*service["calls"])
    d = rate.denominator
    check(value, d*(service["base"]-rent)+rate.numerator*rent)
    check(value, sum(a.work for a in layouts)*(limits["test"]//len(layouts))+
          d*(service["parent"]+sum(installation(p) for p in active)))
    return {"rate": [rate.numerator, d], "scaled_suffix": value, "keep": keep,
            "lengths": [a.stats()["lengths"] for a in layouts], "physical": service}


def analyze(data, label, head, panel, limits, memo, stem, proofs):
    tasks, pool = situation(head, data, label, limits)
    keys, p = describe(tasks, pool["all"], limits)
    method = "groups/"+label
    target = panel["whole"][0]-panel["prefix"]
    cold = compute(p, frozenset())
    if cold <= target:
        raise ArithmeticError("zero-store layout has no finite threshold")
    rows = {}
    for name in list(map(str, limits["capacity"]))+["unlimited"]:
        uncapped = name == "unlimited"
        budget = sum(p.sizes) if uncapped else int(name)
        anchor = panel["scenarios"]["all"]["124" if uncapped else name]
        seed = tuple(anchor["keep"])
        case = {"capacity": budget, "cold_gap": cold-target}
        if not uncapped:
            history = data["sets"]["unseen"][method]
            chosen = history["policies"][name]["adaptive"]
            measured = history["runs"][chosen["run"]]["service"]
            case["frozen_zero_gap"] = measured["base"]-measured["events"].get("retain", 0)-target
        else:
            if (p, budget, 1) not in memo:
                memo[p, budget, 1] = optimum(p, budget, seed=seed)
            value, keep, tree = memo[p, budget, 1]
            full = realize(tasks, keys, keep, budget, method, limits, Fraction(1), value)
            case.update(unit=full, unit_gap=value-target)
            proofs[stem+"/unit"] = tree
        trial = anchor["physical"]
        rate = ratio(target, trial["base"], trial["events"]["retain"])
        trail = []
        while True:
            if (p, budget, rate) not in memo:
                memo[p, budget, rate] = optimum(priced(p, rate), budget, seed=seed)
            value, keep, tree = memo[p, budget, rate]
            result = realize(tasks, keys, keep, budget, method, limits, rate, value)
            gap = value-target*rate.denominator
            print(stem, name, str(rate), gap, len(tree), flush=True)
            if gap > 0:
                raise ArithmeticError("lost feasible threshold witness")
            if not gap:
                case.update(threshold=result, earlier_rates=trail)
                proofs[stem+"/"+name] = tree
                break
            trial = result["physical"]
            new_rate = ratio(target, trial["base"], trial["events"]["retain"])
            if new_rate <= rate:
                raise ArithmeticError("non-increasing threshold")
            trail.append(result["rate"])
            seed, rate = keep, new_rate
        rows[name] = case
    return rows


def run():
    check(sha256((ROOT/"experiments/m36_rent.json").read_bytes()).hexdigest(), PROTOCOL)
    data = gzip.decompress((path_for("M36").parent/"M36-groups.json.gz").read_bytes())
    prior = parse(PATH.read_bytes())
    check(sha256(data).hexdigest(), prior["main_raw"])
    source = (ROOT/"experiments/m36_prefix.json").read_bytes()
    check(sha256(source).hexdigest(), SEALED)
    heads = parse(source)["prefix"]
    limits = spec("M36")["limits"]
    panels, proofs, memo = {}, {}, {}
    for family, group in parse(data).items():
        for name in ("learned", "no_book"):
            stem = family+"/"+name
            panels[stem] = analyze(group, name, heads[family]["decisions"],
                                   prior["panels"][stem], limits, memo, stem, proofs)
    evidence = canonical(proofs)
    return {"panels": panels, "protocol": PROTOCOL, "proofs": sha256(evidence).hexdigest(),
            "prior": sha256(canonical(prior)).hexdigest()}, evidence


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    data, raw = run()
    if args.write:
        REPORT.write_text(json.dumps(data, indent=2, sort_keys=True)+"\n", encoding="utf-8")
        BOUNDS.write_bytes(gzip.compress(raw, mtime=0))
    check(parse(REPORT.read_bytes()), data)
    check(sha256(gzip.decompress(BOUNDS.read_bytes())).hexdigest(), data["proofs"])
    print("M36 rent thresholds and uncapped deployments match")


if __name__ == "__main__":
    main()

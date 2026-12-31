"""M70 supplement. Learn taps, verify an exact local protocol and price its state."""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from random import Random

from .evidence import canonical, check, parse
from .mask_criterion import obstruction
from .protocol import ROOT
from .sign_ports import support
from .sign_reader import hardware, route
from .sign_scan import automaton, check_all, fixed, learn, scan, signals

REGISTRATION = "9632debe4a7449dbb2e4eca27b8b9b40d656722552f61de06ecc661855466cc4"
TAPS = "c1656f841c08f1e9bf56fc2b8501788389fd70d27db4c3b7eebd049c87fdda2f"


def holdout(cfg):
    tests = []
    for n in cfg["holdout"]["lengths"]:
        rng = Random(704000+n)
        seen = set()
        while len(seen) < cfg["holdout"]["count"]:
            v = rng.getrandbits(n-2)
            if v not in seen:
                tests.append((n, 1 | v << 2))
                seen.add(v)
    return tests


def data(cfg):
    raw = gzip.decompress((ROOT/"results/M70-signs.json.gz").read_bytes())
    check(sha256(raw).hexdigest(), cfg["primary"])
    devices = parse(raw)["instruments"]
    sets = {"prior": [], "new": []}
    for key, item in devices.items():
        n, mask = map(int, key.split("/"))
        check(support(n, mask), item["device"])
        sets[item["stage"]].append((n, mask))
    best, tested = learn(sets["prior"])
    prepared = (ROOT/"experiments/m70_taps.json").read_bytes()
    check(sha256(prepared).hexdigest(), TAPS)
    check({"samples": len(sets["prior"]), "scored": tested, "selected": best}, parse(prepared))
    sets["holdout"] = holdout(cfg)
    return best, sets


def evaluate(table, sets, best):
    results, groups, tests = {}, {}, Counter()
    trials = defaultdict(list)
    for group, tasks in sets.items():
        stats = Counter()
        cases = {}
        for n, m in tasks:
            indicator = support(n, m)
            eligible = obstruction(n, m)[0] is None
            bank = indicator["first_conflict"] is None
            trained = fixed(n, m, best)
            early = fixed(n, m, (2, 4, 6))
            if any((bank, trained, early)) and not eligible:
                raise ArithmeticError("an adapter revealed more than its complete input")
            total, peak = check_all(table, n, m, eligible)
            if group == "prior":
                e = ((1 << n)-1) ^ m
                word = e
                while True:
                    answer = scan(table, *signals(n, m, word))
                    check(answer, 1 << (word >> 1 & 1) if eligible else 3)
                    tests["enumerated"] += 1
                    if not word:
                        break
                    word = (word-1) & e
            else:
                e = Random(710000+n*10000000+m).getrandbits(n) & ~m
                trials[n].append((m, e, 1 << (e >> 1 & 1) if eligible else 3))
            tests["words"] += total
            tests["layouts"] += 1
            stats.update(total=1, bank=bank, learned=trained, evens=early, full=eligible,
                         keep=bank and trained, gain=trained and not bank, lost=bank and not trained,
                         gained_even=early and not bank, lost_even=bank and not early,
                         saved_by_scan=eligible and not bank)
            cases[f"{n}/{m}"] = {"ok": [bank, trained, early, eligible], "words": total,
                                 "peak": peak, "first_conflict": indicator["first_conflict"]}
        groups[group], results[group] = dict(stats), cases
    return results, groups, tests, trials


def run_gates(hw, trials, tests):
    audit = {}
    for n, cases in trials.items():
        inputs = [signals(n, m, e) for m, e, _ in cases]
        output, ledger = route(hw, inputs)
        check(output, [target for _, _, target in cases])
        blocked, price = route(hw, inputs, n//2)
        check(blocked, [0]*len(cases))
        tests["success_or_refusal"] += len(cases)
        tests["blocked"] += len(cases)
        audit[str(n)] = {"samples": cases, "ready": ledger, "paused": price}
    return audit


def build():
    source = (ROOT/"experiments/m70_scan.json").read_bytes()
    check(sha256(source).hexdigest(), REGISTRATION)
    cfg = parse(source)
    best, sets = data(cfg)
    table = automaton()
    cases, groups, tests, inputs = evaluate(table, sets, best)
    circuits = hardware(table)
    prices, programs = {}, {}
    for name, rom in zip(("transition", "read"), circuits, strict=True):
        tests["local_rows"] += rom.exhaustive()
        prices[name] = {"controls": rom.inputs, "outputs": rom.outputs,
                        "scratch": rom.inputs-1, "gates": rom.price()}
        programs[name] = rom.gates
    audit = run_gates(circuits, inputs, tests)
    return ({"registration": REGISTRATION, "training": TAPS, "primary": cfg["primary"],
             "selected": best, "states": len(table["move"]), "cohorts": groups,
             "checks": dict(tests), "circuit": prices},
            {"cases": cases, "table": table, "programs": programs, "wires": audit})


SUMMARY = ROOT/"benchmarks/M70-scan.json"
RAW = ROOT/"benchmarks/M70-scan.json.gz"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    summary, data = build()
    content = canonical(data)
    summary["sha256"] = sha256(content).hexdigest()
    if args.write:
        SUMMARY.write_text(json.dumps(summary, indent=2, sort_keys=True)+"\n", encoding="utf-8")
        RAW.write_bytes(gzip.compress(content, mtime=0))
    else:
        check(parse(SUMMARY.read_bytes()), summary)
        if content != gzip.decompress(RAW.read_bytes()):
            raise ValueError("M70-scan records changed")
    print("M70-scan verified", summary["checks"])


if __name__ == "__main__":
    main()

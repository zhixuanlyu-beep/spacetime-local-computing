"""M71. Reconstruct a particular calibration and residency bill at a chosen price."""
import argparse
from fractions import Fraction
import gzip
import json

from .anytime_trial import RAW
from .binding_cache import ONLINE, bill, requests
from .edition import spec
from .evidence import check, parse
from .m19 import archive
from .m71 import ARCHIVE, grade
from .protocol import ROOT


def load(rank):
    if rank:
        data = parse(gzip.decompress(RAW.read_bytes()))
        return data["tapes"], data["replay"]
    tapes = parse(gzip.decompress((ROOT/"experiments/m71_tapes.json.gz").read_bytes()))
    return tapes, archive(ARCHIVE)["scenarios"]


def inspect(data, cohort, pattern, count, budget, rent, fee, mode, start=0, length=0):
    tapes, records = data
    key = f"{cohort}/{pattern}/{count}/{budget}/{rent}"
    case = records[key]
    runs = case["runs"]
    report = grade(runs, count, fee)
    pack = tapes[cohort]
    jobs = requests(pack, pattern, count)
    policy = runs[mode]
    amounts = bill(pack["tasks"], jobs, policy["path"], budget, rent)
    check(amounts, policy["bill"])
    totals = {p: row["bill"]["total"]+(0 if p == "cold" else count*fee)
              for p, row in runs.items()}
    result = {"scenario": key, "fee": fee, "policy": mode, "tariff_totals": totals,
              "tagged_oracle_break_even": str(Fraction(*case["break_even"])),
              "cheapest_policies": report["fixed"], "with_bypass_lower_bound": report["bound"],
              "prices_before_hint": amounts, "chosen_hint_charge": 0 if mode == "cold" else count*fee}
    if length:
        trace = bill(pack["tasks"], jobs, policy["path"], budget, rent, trace=True)
        rows = trace[start:start+length]
        for row in rows:
            item = pack["tasks"][row["key"]]
            row.update(instrument=item["instrument"], parity=item["parity"],
                       fee=0 if mode == "cold" else fee)
        result["visits"] = rows
    return result


def main():
    cfg = spec("M71")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohort", choices=("prior", "new"))
    parser.add_argument("pattern", choices=cfg["streams"])
    parser.add_argument("--steps", type=int, choices=cfg["lengths"], default=100)
    parser.add_argument("--capacity", type=int, choices=cfg["capacities"], default=5)
    parser.add_argument("--rent", type=int, choices=cfg["rent"], default=2)
    parser.add_argument("--fee", type=int, default=1)
    parser.add_argument("--policy", choices=(*ONLINE, "oracle"), default="proof")
    parser.add_argument("--rank", action="store_true", help="stop at a full-rank calibration")
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--length", type=int, default=0)
    args = parser.parse_args()
    if not (args.fee >= 0 and 0 <= args.start < args.steps and 0 <= args.length <= args.steps-args.start):
        parser.error("check the hint price and trace range")
    result = inspect(load(args.rank), args.cohort, args.pattern, args.steps, args.capacity, args.rent,
                     args.fee, args.policy, args.start, args.length)
    result["calibration"] = "rank" if args.rank else "coupon"
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

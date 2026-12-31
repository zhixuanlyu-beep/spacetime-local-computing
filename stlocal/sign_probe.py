"""M70. Inspect a sign request, a failed handoff or a fully local parity scan."""
import argparse
import json

from .edition import spec
from .m19 import archive
from .m70 import ARCHIVE
from .sign_material import ordered
from .sign_reader import hardware, route
from .sign_scan import automaton


def inspect(data, n, mask, engine="IC-S", policy="fit"):
    instrument = data["instruments"][f"{n}/{mask}"]
    calibration = instrument["calibration"]
    profile = data["groups"][instrument["group"]]
    log = profile["controllers"][engine]
    purchase = log["primary"][policy]
    forms = ordered(spec("M70"))

    def describe(i):
        if i is None:
            return None
        return {"index_from_zero": i, "parity": forms[i].m, "slot": forms[i].slot,
                "bad_on_support": log["trials"][i]["bad"]}

    report = {"n": n, "mask": mask, "origin": instrument["stage"],
              "measured_pairs": [list(divmod(k, 2)) for k in profile["pairs"]],
              "expected_shots": calibration["expected"], "observed_shots": len(calibration["shots"]),
              "fits": profile["fits"], "engine": engine, "search": policy,
              "first": describe(purchase["first"]), "accepted": describe(purchase["accepted"]),
              "cost": purchase["bill"], "adapter": instrument["price"]}
    info = instrument["device"]
    if info["first_conflict"] is not None:
        report["reason"] = ("insufficient access" if info["unrestricted_conflict"] is not None
                            else "loss at the four-bit interface")
        report["opposite_signs_same_four_bits"] = info["first_conflict"]
    i = purchase["first"]
    if i is not None and i != purchase["accepted"]:
        for name, bad in log["trials"][i]["bad"].items():
            if not bad:
                continue
            first = (bad & -bad).bit_length()-1
            report["witness"] = {"service": name, "x": first//2, "y": first % 2,
                                 "rows": data["service"][engine][i][name]["trials"][first]}
            break
    return report


def read_local(word, parity):
    if not word or any(d not in "01?" for d in word) or word[-1] == "?":
        raise ValueError("provide received z encoded by 0/1, ? for missing, last one received")
    letters = ["?01".index(d) for d in word]
    table = automaton()
    code, price = route(hardware(table), [(letters, parity)])
    return {"letters": word, "residual_parity": parity,
            "decision": ["inconsistent", "no phase flip", "phase flip", "ambiguous"][code[0]],
            "price": price}


def main():
    cfg = spec("M70")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steps", type=int)
    parser.add_argument("--mask", type=lambda t: int(t, 0))
    parser.add_argument("--engine", choices=cfg["engines"], default="IC-S")
    parser.add_argument("--policy", choices=cfg["search"]["policies"], default="fit")
    parser.add_argument("--letters", help="availability and neighbor observations from 1 to n")
    parser.add_argument("--parity", type=int, choices=(0, 1), help="residual count low bit")
    args = parser.parse_args()
    if args.letters is not None:
        if args.steps is not None or args.mask is not None or args.parity is None:
            parser.error("use --letters with --parity, without --steps or --mask")
        try:
            result = read_local(args.letters, args.parity)
        except ValueError as e:
            parser.error(str(e))
    else:
        if args.steps is None or args.mask is None or args.parity is not None:
            parser.error("use --steps and --mask for a measured instrument")
        try:
            result = inspect(archive(ARCHIVE), args.steps, args.mask, args.engine, args.policy)
        except KeyError:
            parser.error("outside the registered cohorts")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

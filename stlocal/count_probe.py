"""M68. Inspect a physical count distribution, a phase difference or a cyclic alias."""
import argparse
from fractions import Fraction
import json
from math import sqrt

from .current_formulas import REAL, averages
from .edition import spec
from .m19 import archive
from .m68 import ARCHIVE, endpoint


def inspect(data, n, j, k=0, size=None, distribution=False):
    mass = 2 << n
    base = data["line"][str(j)]
    count = endpoint(data, j, n, 8)
    average = count["mean_center"]/(mass*n)
    width = sqrt(count["variance_center"]/(mass*n)**2)
    out = {"n": n, "j": j, "k": k, "unwrapped_mean_per_return": average,
           "unwrapped_sd_per_return": width, "every_visit_tag_sd": 0.5/sqrt(n),
           "asymptotic_mean": 7.5+0.5*(1-1/sqrt(2))*REAL[j]}
    if size is not None:
        timeline = data["cyclic"][str(size)][f"{j}/{k}"]
        item = timeline[n-1]
        position = item["y"]
        out["pointer_states"] = size
        out["incorrect_to_fold_probabilities_here"] = item["wrap"]
        out["first_distribution_error_through_64"] = next(
            (m for m, v in enumerate(timeline, 1) if v["wrap"]), None)
        out["first_B_error_through_64"] = next(
            (m for m, v in enumerate(timeline, 1) if v["B"] != base["B"][m-1]), None)
        x, y = averages(size)[k]
        out["limit_from_separate_marginals"] = str((15+x*REAL[j]+y*REAL[j-1])/2)
        out["next_expected_C"] = str(Fraction(item["next_center"], mass))
        out["Pr_B1"] = str(Fraction(item["B"][0], mass))
        if distribution:
            out["cyclic_position"] = {i: str(Fraction(v, mass)) for i, v in enumerate(position) if v}
    elif distribution:
        weights = base["weights"][str(n)]
        out["absolute_center_actions"] = {8*n-x: str(Fraction(w, mass))
                                           for x, w in enumerate(weights) if w}
    return out


def main():
    cfg = spec("M68")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steps", type=int, default=16)
    parser.add_argument("--phase", type=int, choices=range(4), default=0,
                        help="initial relative phase in quarter turns")
    parser.add_argument("--sector", type=int, choices=range(4), default=0)
    parser.add_argument("--size", type=int, choices=cfg["finite"]["sizes"],
                        help="cyclic hand, default is the unwrapped line")
    parser.add_argument("--distribution", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.steps <= (64 if args.size else 1024):
        parser.error("1..64 cyclic or 1..1024 unwrapped returns")
    if not args.size and args.distribution and args.steps not in cfg["line"]["records"]:
        parser.error("full line distributions at "+str(cfg["line"]["records"]))
    print(json.dumps(inspect(archive(ARCHIVE), args.steps, args.phase, args.sector,
                             args.size, args.distribution), indent=2))


if __name__ == "__main__":
    main()

"""M60. Inspect the two coherent occupations, then the hand of their next turn."""
import argparse
from fractions import Fraction

from .align import joint_experiment
from .edition import spec
from .m60 import apparatus, conditions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--word", type=int, choices=range(16), default=0)
    parser.add_argument("--phase", type=int, choices=range(4), default=1,
                        help="multiply the 101 amplitude by i^phase")
    parser.add_argument("--hand", choices=spec("M60")["hands"], default="k1")
    parser.add_argument("--matched", action="store_true",
                        help="three slow sites and one fixed address per site per pass")
    parser.add_argument("--trace", action="store_true", help="show both active/idle traces")
    args = parser.parse_args()
    if args.matched and args.word:
        parser.error("--matched uses the three-site slow path with word zero")
    if args.matched:
        device = joint_experiment()["devices"]
    else:
        device = apparatus(spec("M60"), args.word)["devices"]
    for name in ("normal", "blind"):
        data = device[name]
        program = data["program"]
        print(name, program["kind"], program["costs"], "rail", program["rail_cells"])
        for arm in data["arms"]:
            print(f'  {arm["original"]}  active={sum(arm["signs"])}  '
                  f'center={arm["counts"][0]}  openings A,B={arm["openings"]}')
        if args.trace:
            print("  addresses", *[v[1] for v in program["actions"] if v[0] == "act"])
            for arm in data["arms"]:
                print(" ", arm["original"], "".join("+" if x else "." for x in arm["signs"]))
    print("case           P(110)  hand[0..3]       P(A6)  P(B3)")
    for name, row in conditions(device, args.phase, args.hand).items():
        a, b = row["openings"]
        histogram = " ".join(str(Fraction(v, 2)) for v in row["read"])
        print(f"{name:14} {str(Fraction(row['left'], 2)):7} {histogram:16} "
              f"{str(Fraction(a[5], 2)):6} {Fraction(b[2], 2)}")
    print("A6 and B3 are second-turn opening probabilities at the indicated local visits.")


if __name__ == "__main__":
    main()

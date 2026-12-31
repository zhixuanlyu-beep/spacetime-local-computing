"""M69. Read a fresh moment, test a complete-record mask, or price transport."""
import argparse
from fractions import Fraction
import json

from .edition import spec
from .m19 import archive
from .m69 import ARCHIVE
from .mask_criterion import no_hand, rows, witness
from .record_access import optimal


def inspect_mask(n, mask):
    value, _ = optimal(n, mask)
    lo, hi, den = no_hand(n)
    result = {"n": n, "mask": mask, "perfect_records": True, "with_clock": str(value),
              "all_records_but_no_clock": [lo/den, hi/den],
              "recover_unknown_qubit": value == 1}
    if not mask & 1:
        result["failure"] = "source tag out of reach"
        return result
    opt, lite, pair = witness(n, mask)
    basis = rows(n, mask)
    result["syndrome_bits"] = {i: b for i, b in basis.items() if b}
    if pair is not None:
        result["same_syndrome_opposite_sign"] = list(pair)
    else:
        result["xor_indices"] = [i for i in basis if opt >> i & 1]
        result["clock_parity_required"] = lite is None
    return result


def inspect_moments(data, n, overlap):
    row = data["fresh"][overlap]["series"][str(n)]
    d, _, y, y2 = [int(k, 16) for k in row]
    phase_gap = y/(n*d)
    return {"n": n, "fresh_slots_used": n, "overlap": overlap,
            "center_per_return_at_zero_and_pi": [7.5+0.5*phase_gap, 7.5-0.5*phase_gap],
            "gap": phase_gap, "Y2_over_n": y2/(n*d),
            "mean_gap_limit": 1-2**-0.5 if Fraction(overlap) == 1 else 0}


def main():
    cfg = spec("M69")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steps", type=int, required=True)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--overlap", choices=[f"{a}/{d}" for a, _, d in cfg["overlaps"]])
    modes.add_argument("--mask", type=lambda s: int(s, 0),
                       help="accessible perfect records, bit 0 oldest, plus y and final matter")
    modes.add_argument("--courier", action="store_true")
    args = parser.parse_args()
    n = args.steps
    if args.mask is not None:
        if not (1 <= n <= 13 and 0 <= args.mask < 1 << n):
            parser.error("need n=1..13 and an n-bit subset")
        result = inspect_mask(n, args.mask)
    elif args.courier:
        if not 2 <= n <= 7:
            parser.error("courier tested for n=2..7")
        data = archive(ARCHIVE)["delivery"]
        result = {k: data[f"{n}/{i}"]["price"] for i, k in
                  enumerate(("hold_neighbor", "replace_neighbor"))}
    else:
        if not 1 <= n <= 2048 or n > 32 and n & (n-1):
            parser.error("choose n=1..32 or powers of two through 2048")
        result = inspect_moments(archive(ARCHIVE), n, args.overlap)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

"""Generate or verify finite experiments. Verification never rewrites the report."""
import argparse
from time import monotonic

from .evidence import STAGES, verify, write


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["run", "verify"])
    parser.add_argument("stages", nargs="*", help="e.g. M1 M2 (default: all)")
    args = parser.parse_args()
    for stage in args.stages or STAGES:
        if stage not in STAGES:
            parser.error(f"expected one of {STAGES}")
    for stage in args.stages or STAGES:
        start = monotonic()
        if args.mode == "run":
            write(stage)
        else:
            verify(stage)
        print(f"{args.mode} {stage} OK ({monotonic() - start:.2f}s)", flush=True)


if __name__ == "__main__":
    main()

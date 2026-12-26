"""Generate or verify finite experiments. Verification never rewrites the report."""
import argparse
from .batch import batch
from .evidence import STAGES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["run", "verify"])
    parser.add_argument("stages", nargs="*", help="e.g. M1 M2 (default: all)")
    parser.add_argument("--workers", type=int, default=1, help="parallel host processes (default: one)")
    args = parser.parse_intermixed_args()
    if args.workers < 1:
        parser.error("workers must be positive")
    for stage in args.stages or STAGES:
        if stage not in STAGES:
            parser.error(f"expected one of {STAGES}")
    batch(args.mode, args.stages or STAGES, args.workers)


if __name__ == "__main__":
    main()

"""M67. Inspect a running reader, a failed alignment or compact timer costs."""
import argparse
import gzip
import json

from .evidence import parse
from .m67 import ARCHIVE
from .protocol import ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("blank", "single", "shared", "known", "early", "wrong"),
                        default="shared")
    parser.add_argument("--sector", type=int, choices=range(4), default=1)
    parser.add_argument("--label", type=int, choices=(0, 1), default=0)
    parser.add_argument("--offset", type=int, choices=(0, 1), default=1, help="quarter-turn phase displacement")
    parser.add_argument("--visits", type=int, nargs=2, default=(9, 15), metavar=("START", "END"))
    parser.add_argument("--clocks", action="store_true", help="resource comparison for the shared reader")
    parser.add_argument("--misalign", type=int, choices=range(24), help="cyclic shift of the shared tape")
    args = parser.parse_args()
    first, last = args.visits
    if not 1 <= first <= last <= 48:
        parser.error("use an inclusive interval in 1..48")
    if args.clocks:
        print(json.dumps(parse((ROOT/"benchmarks/M67-timing.json").read_bytes())["implementations"],
                         indent=2))
    elif args.misalign is not None:
        if args.offset:
            parser.error("alignment sweep is on ordinary inputs, use --offset 0")
        k = f"{args.misalign}/{args.sector}/{args.label}"
        data = parse(gzip.decompress((ROOT/"benchmarks/M67-timing.json.gz").read_bytes()))
        print(json.dumps(data["shifts"][k], indent=2))
    else:
        records = parse(gzip.decompress((ROOT/"results"/ARCHIVE).read_bytes()))
        trial = records["logical"][f"{args.mode}/{args.sector}/{args.label}/{args.offset}"]
        print(json.dumps([{k: v[k] for k in ("m", "calls", "d", "z", "dirty", "fidelity", "distance",
                                              "exact", "action", "fee") if k in v}
                          for v in trial[first-1:last]], indent=2))


if __name__ == "__main__":
    main()

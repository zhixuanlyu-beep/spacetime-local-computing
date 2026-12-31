"""M66. Query a promised set of possible (sector, cut) pairs or inspect tag costs."""
import argparse
from fractions import Fraction
import gzip
import json

from .evidence import parse
from .hint_certificates import router
from .m66 import ARCHIVE
from .protocol import ROOT

CAPACITIES = (1, 2, 3, 4, 5, 6, 9)


def query(data, ids):
    rows = data["contexts"]
    scope = tuple(sorted(set(ids)))
    if not scope or any(i not in range(len(rows)) for i in scope):
        raise ValueError("a nonempty set of valid contexts is required")

    def key(i):
        return [rows[i]["u"], rows[i]["m"]]

    def example(mode):
        for i in scope:
            for j in scope:
                value = data["opposite"][i][j][mode]
                if value:
                    prob = Fraction(value, 1 << (rows[i]["m"]+rows[j]["m"]+2))
                    return {"label_one_at": key(i), "label_zero_at": key(j), "trace_product": str(prob)}
        return None

    local = example(0)
    possible = [key(i) for i in scope if not rows[i]["words"]]
    tree = None if local else router(rows)(scope)
    return {"contexts": [key(i) for i in scope], "individually_hidden": possible,
            "local_conflict": local, "privileged_conflict": example(1), "decision": tree,
            "meaning": "flag 0 follows the first child. The second field of a word or flag inverts its parity."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capacity", type=int, choices=CAPACITIES, default=3)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--cut", type=int, choices=range(1, 25), help="read number, all four u")
    group.add_argument("--sector", type=int, choices=range(4), help="fixed u, all 24 cuts")
    group.add_argument("--context", type=int, nargs=2, action="append", metavar=("U", "M"),
                       help="repeat to define the possible contexts")
    group.add_argument("--tags", action="store_true", help="price tags on individually readable inputs")
    parser.add_argument("--ready", action="store_true", help="promise individual readability")
    args = parser.parse_args()
    r = str(args.capacity)
    data = parse(gzip.decompress((ROOT/"results"/ARCHIVE).read_bytes()))[r]
    if args.tags:
        ref = parse((ROOT/"benchmarks/M66-hints.json").read_bytes())["capacities"][r]
        info = {"readable_only": sum(bool(x["words"]) for x in data["contexts"]),
                "primary": {k: v["bounds"] for k, v in data["groups"]["all"][0]["advice"].items()},
                "certified_local": ref["bounds"], "trees": ref["trees"]["certified"]}
    else:
        if args.context:
            if any(u not in range(4) or not 1 <= m <= 24 for u, m in args.context):
                parser.error("require 0 <= U <= 3 and 1 <= M <= 24")
            ids = [24*u+m-1 for u, m in args.context]
        elif args.sector is not None:
            ids = list(range(args.sector*24, args.sector*24+24))
        else:
            ids = [24*u+(args.cut or 10)-1 for u in range(4)]
        if args.ready:
            ids = [i for i in ids if data["contexts"][i]["words"]]
            if not ids:
                parser.error("no individually readable contexts in this group")
        info = query(data, ids)
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()

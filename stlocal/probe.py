"""Look up and rerun a single archived M2 assignment."""
import argparse
import gzip
import json
from hashlib import sha256

from .evidence import parse, path_for
from .m2 import certify
from .search import alphabet, contracts, counterexample, word_at


def inspect(name, rank):
    path = path_for("M2")
    doc = parse(path.read_bytes())
    key = "M2-probes.bin.gz"
    raw = gzip.decompress((path.parent / key).read_bytes())
    if sha256(raw).hexdigest() != doc["raw_sha256"][key]:
        raise ValueError("corrupted probe stream")
    task = {t.name: t for t in contracts()}[name]
    row = doc["result"]["catalog"][name]
    if type(rank) is not int or not 0 <= rank < row["count"]:
        raise ValueError("rank out of bounds")
    code = raw[row["offset"] + rank]
    ops = alphabet(task.width)
    if code:
        return {"outcome": "rejected", **counterexample(task, ops, rank, code)}
    word = word_at(ops, rank)
    return {"outcome": "verified", "word": [g.as_list() for g in word],
            "cases": certify(task, word)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=[t.name for t in contracts()])
    parser.add_argument("rank", type=int)
    args = parser.parse_args()
    print(json.dumps(inspect(args.name, args.rank), indent=2))

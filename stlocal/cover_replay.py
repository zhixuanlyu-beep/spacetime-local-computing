"""Replay the exact-cover panel, reusing already restored physical queries."""
from argparse import ArgumentParser
import gzip
from hashlib import sha256

from .evidence import canonical, check, parse
from .margin_study import RAW, load, required
from .protocol import ROOT
from .question_oracle import oracle

COVER = ROOT/"benchmarks/M55-cover.json.gz"
EXTRA = ROOT/"benchmarks/M55-panel-extra.json.gz"
COVER_ID = "3dd1194c3725e41ab369d138d682528fa8ae987a68a3573d249b14e5619bda19"


def certificate():
    raw = gzip.decompress(COVER.read_bytes())
    check(sha256(raw).hexdigest(), COVER_ID)
    return parse(raw)


def replay(book, result, live=True):
    table = parse(gzip.decompress(RAW.read_bytes()))
    saved = None if live else parse(gzip.decompress(EXTRA.read_bytes()))
    chosen = certificate()["panel"]
    before = set(required(result))
    supplement = []
    for i, target in enumerate(book["targets"]):
        row = {}
        for q in chosen:
            if q in before:
                got = table[i][q]
            else:
                got = oracle(target, q) if live else saved[i][q]
                row[q] = got
            check(got, book["predictions"][q][i])
        supplement.append(row)
    return canonical(supplement)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    data = replay(*load())
    if args.write:
        EXTRA.write_bytes(gzip.compress(data, mtime=0))
    elif gzip.decompress(EXTRA.read_bytes()) != data:
        raise ValueError("saved panel replies differ")
    print("M55 extra panel OK", sum(map(len, parse(data))))


if __name__ == "__main__":
    main()

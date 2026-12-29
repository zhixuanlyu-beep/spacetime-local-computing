"""M55 post-study. Validate both panels at their centers and on actual graph inputs."""
from argparse import ArgumentParser
from fractions import Fraction
import gzip
from hashlib import sha256
import json
import sys

from .edition import spec
from .evidence import canonical, check, parse
from .protocol import ROOT
from .question_margin import decode, panels
from .question_oracle import oracle, plan
from .question_study import frozen

PROTOCOL = "b96f1e00ddd4c0737045e24abcead805036cf078cc3831cc33b9cc0a83999a80"
RAW = ROOT/"benchmarks/M55-margin.json.gz"
REPORT = ROOT/"benchmarks/M55-margin.json"


def load():
    src = (ROOT/"experiments/m55_margin.json").read_bytes()
    check(sha256(src).hexdigest(), PROTOCOL)
    check(sha256((ROOT/"results/M55.json").read_bytes()).hexdigest(), parse(src)["primary_sha256"])
    cfg = spec("M55")
    book = frozen(cfg)
    return book, panels(book, cfg["queries"]["initial"])


def physical(book, result):
    needed = required(result)
    data = []
    for j, label in enumerate(book["targets"]):
        row = {}
        for query in needed:
            value = oracle(label, query)
            check(value, book["predictions"][query][j])
            row[query] = value
        data.append(row)
        if not (j+1) % 12:
            print("M55 panel check", j+1, file=sys.stderr, flush=True)
    return data


def required(result):
    return sorted({q for p in result["panels"].values() for q in p["queries"]})


def check_panels(book, result, data):
    questions = required(result)
    if len(data) != len(book["targets"]):
        raise ValueError("missing label")
    for j, row in enumerate(data):
        check(row, {q: book["predictions"][q][j] for q in questions})
    tests = 0
    for policy, cfg in result["panels"].items():
        for ident in result["representatives"]:
            for factor in (Fraction(), Fraction(999, 2000), Fraction(-999, 2000)):
                values = {}
                for q, entry in cfg["queries"].items():
                    v = Fraction(data[ident][q])+factor*Fraction(entry["gap"])
                    values[q] = min(1, max(0, v))
                if decode(book, result, policy, values) != ident:
                    raise ArithmeticError("wrong unique behavior")
                tests += 1
    a, b = result["hardest"]
    middle = {}
    for q, answers in book["predictions"].items():
        x, y = Fraction(answers[a]), Fraction(answers[b])
        v = (x+y)/2
        if max(abs(x-v), abs(y-v)) > Fraction(result["critical"]):
            raise ArithmeticError("invalid ambiguity")
        middle[q] = str(v)
    steps = sum(len(plan(len(q.split(":")[1]))[1].events) for q in questions)
    return {**result, "protocol": PROTOCOL, "centers_and_offsets": tests,
            "raw_sha256": sha256(canonical(data)).hexdigest(),
            "physical_replays": len(questions)*len(data), "pulses_each_way": steps*len(data),
            "midpoints": middle}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    book, result = load()
    data = physical(book, result) if args.replay else parse(gzip.decompress(RAW.read_bytes()))
    doc = check_panels(book, result, data)
    if args.write:
        RAW.write_bytes(gzip.compress(canonical(data), mtime=0))
        REPORT.write_text(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True)+"\n")
    else:
        check(parse(REPORT.read_bytes()), doc)
        if gzip.decompress(RAW.read_bytes()) != canonical(data):
            raise ValueError("changed panel records")
    print("M55 panels OK", doc["physical_replays"], doc["critical"])


if __name__ == "__main__":
    main()

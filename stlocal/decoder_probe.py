"""M64. Inspect an observed pair, its learned program, and limits on local access."""
import argparse
from fractions import Fraction
import gzip
from hashlib import sha256

from .access_law import decoder, interval
from .access_trial import PRIMARY, RAW, SUMMARY
from .edition import spec
from .evidence import check, parse
from .m64 import lessons
from .protocol import ROOT
from .readout_gates import execute, plan
from .readout_search import correct, parity


def load(file, digest):
    raw = gzip.decompress(file.read_bytes())
    check(sha256(raw).hexdigest(), digest)
    return parse(raw)


def value(word):
    return "abstain" if word is None else ("NOT " if word[1] else "")+word[0]


def probability(p2):
    return "  ".join(str(Fraction(p, 2)) for p in p2)


def probe(cfg, args):
    k, r, m = args.sector, args.capacity, args.cut
    u = k*int(cfg["layouts"][args.layout][-1][-1])
    t = interval(r, u)
    print(f"{args.layout}  k={k}  u={u}  r={r}  O={m}  zero memory at input")
    print(f"Local D,R access to a disappears every {t} activations.")
    if args.law:
        print("Constructive D,R decoder for a (no search):", value(decoder(r, u, m)))
        print("Next D:", "a" if m % t == 0 else "unbiased")
        return
    key = f"{r}/{u}/{m}"
    lesson = lessons(cfg, None)["tasks"][key]["lessons"][args.scope]
    choice = lesson["runs"][args.shots]
    raw = load(ROOT/"results/M64-readout.json.gz", PRIMARY)
    pair = raw["source"][args.layout][f"{r}/{k}"]
    frames = [row["reads"][m-1]["vector"] for row in pair]
    cert = lesson["certificate"]
    print("Both preparations ordered by a = 0,1. Pr(D=1)")
    for i in dict.fromkeys((m, m+1, 25)):
        print(f"  O={i:<2}  "+probability(row["reads"][i-1]["p2"] for row in pair))
    print(args.scope, cert["access"], "| learned:", value(choice["answer"]))
    unit = "exact queries" if args.shots == "exact" else "shots"
    print(f"Training: {choice['preparations']} {unit}, {choice['permits']} permits, "
          f"{choice['probe_gates']} gates, {choice['reads']} reads. Labels billed separately.")
    if args.matrix:
        for a, matrix in enumerate(cert["matrix"]):
            print(f"a={a}, denominator {cert['den']}, entries [i,j,re,im]", matrix)
    answer = choice["answer"]
    if answer is None:
        print("No word selected. Identical matrices independently rule out any local test."
              if cert["access"] == "identical" else "No word selected.")
        return
    output = [parity(v, answer[0]) for v in frames]
    print("Pr(predicted bit=1) with clean target:", probability(2-p if answer[1] else p for p in output))
    if not correct(frames, answer):
        print("False positive from finite shots. No certified deployment.")
        return
    circuit = plan(*answer)
    calls = sum(execute(v, answer, a) for a, v in enumerate(frames))
    print(f"Verified {calls} dirty-target and priority trials including CCX and inverse. "
          f"{len(circuit['gates'])} gates each way. Depth {circuit['depth']}.")
    if args.trace:
        print("Wire 0 is newest. B,D,R use high to low wire order. Next are y,c,z.")
        for i, gate in enumerate(circuit["gates"]):
            print(f"{i:2}.", *gate)
        print("Forward and reverse orders:", circuit["orders"])
    if args.layout == "longer" and args.shots == "exact":
        recorded = load(RAW, parse(SUMMARY.read_bytes())["sha256"])["fringe"][key]
        print("Displaced input. Pr(D25=1) at phase 0, pi/2, pi, 3pi/2")
        for trial in recorded["trials"]:
            if trial["offset"]:
                for method in ("none", "retained", "erased"):
                    print(f"  a={trial['a']}  {method:<8}", probability(trial[method]))


def main():
    cfg = spec("M64")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--layout", choices=cfg["layouts"], default="longer")
    parser.add_argument("--sector", type=int, choices=range(4), default=1)
    parser.add_argument("--capacity", type=int, default=2)
    parser.add_argument("--cut", type=int, default=4)
    parser.add_argument("--scope", choices=cfg["access"], default="local")
    parser.add_argument("--shots", choices=("exact", "4", "8", "16"), default="exact")
    parser.add_argument("--matrix", action="store_true", help="show exact certificate on training pair")
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--law", action="store_true", help="only evaluate the analytic D,R test for a")
    args = parser.parse_args()
    if not 1 <= args.capacity <= 4096 or args.cut < 1:
        parser.error("use 1 to 4096 memory bits and a positive cut")
    if not args.law and (args.capacity > 3 or args.cut > 24):
        parser.error("the training study uses r=1..3 and m=1..24, use --law to go beyond it")
    if args.law and (args.scope != "local" or args.shots != "exact" or args.matrix or args.trace):
        parser.error("--law only supports exact D,R access without a matrix or trace")
    probe(cfg, args)


if __name__ == "__main__":
    main()

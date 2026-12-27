"""Collect and freeze M37 observation-only guesses before all-word checks."""
from argparse import ArgumentParser
from collections import Counter
from functools import lru_cache
import gzip
from hashlib import sha256
from math import gcd

from .edition import spec
from .evidence import canonical, check, parse
from .inference import consistent, identify, reversible
from .m34 import settings
from .packet import prepare, step
from .protocol import ROOT

REGISTRATION = "eb9af9edc6a635d854506fb09b70dc17abee93065dc91769a8b2cfd0c72a4d5a"
OUT = ROOT/"benchmarks/M37-guesses.json.gz"


def config():
    data = (ROOT/"experiments/m37_discovery.json").read_bytes()
    check(sha256(data).hexdigest(), REGISTRATION)
    return parse(data)


def normalized(counts, view):
    if view == "p":
        counts = [counts[0]+counts[2], counts[1]+counts[3]]
    elif view == "g":
        counts = [sum(counts[:2]), sum(counts[2:])]
    elif view != "joint":
        raise ValueError("unknown view")
    d = gcd(*counts)
    return tuple(x//d for x in counts)


def instrument(device):
    # Memoization changes simulator time only. The learner receives terminal
    # distributions. Charge each distinct requested word as a fresh experiment.
    @lru_cache(maxsize=65536)
    def physical(prefix):
        if not prefix:
            return prepare(device.clock)
        state = physical(prefix[:-1])
        for label in range(4):
            state, _ = step(state, device, (label, int(prefix[-1]) if label == 0 else 0))
        return state

    @lru_cache(maxsize=65536)
    def measure(word):
        return physical(word).read(len(word))

    def clear():
        physical.cache_clear()
        measure.cache_clear()
    return measure, clear


def report(ask, depth, limits):
    record, transcript = identify(ask, depth, limits)
    lengths = Counter(map(len, transcript))
    width = max(lengths)
    longest = min(w for w in transcript if len(w) == width)
    info = {**record, "queries": len(transcript), "symbols": sum(map(len, transcript)),
            "lengths": {str(n): v for n, v in lengths.items()}, "longest": longest,
            "transcript": sha256(canonical(list(transcript.items()))).hexdigest()}
    if not record["failure"]:
        table = record["machine"]
        wrong = consistent(table, transcript)
        info.update(permutation=reversible(table), wrong_queries=len(wrong),
                    first_wrong=wrong[0] if wrong else None)
    return info


def collect():
    cfg = config()
    cases = {}
    for dev in settings(spec("M34")["device"]):
        meter, clear = instrument(dev)
        panels = {}
        for view in spec("M37")["views"]:
            def ask(word):
                return normalized(meter(word), view)

            panels[view] = {str(h): report(ask, h, cfg["limits"]) for h in cfg["depths"]}
        clear()
        cases[dev.key] = panels
    return {"registration": REGISTRATION, "cases": cases}


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    raw = canonical(collect())
    if args.write:
        OUT.write_bytes(gzip.compress(raw, mtime=0))
    check(sha256(gzip.decompress(OUT.read_bytes())).hexdigest(), sha256(raw).hexdigest())
    print("M37 frozen learner", len(raw), "bytes", sha256(raw).hexdigest())


if __name__ == "__main__":
    main()

"""M54 single-pair supplement. Physically propagate both pinned choices."""
from hashlib import sha256
from itertools import product
import sys

from .edition import spec
from .evidence import check, parse
from .feedback_run import plans, trial
from .m53 import configurations
from .protocol import ROOT

PROTOCOL = "962055a1efd1da97e7afb85117a02b04a2b574d1fe5517653f5537ede12d474f"
RAW = ROOT/"benchmarks/M54-splice.json.gz"
REPORT = ROOT/"benchmarks/M54-splice.json"


def protocol():
    data = (ROOT/"experiments/m54_splice.json").read_bytes()
    check(sha256(data).hexdigest(), PROTOCOL)
    cfg = parse(data)
    check(sha256((ROOT/"results/M54.json").read_bytes()).hexdigest(), cfg["primary_sha256"])
    return cfg


def propagate():
    cfg = protocol()
    g = spec("M54")["geometry"]
    cases = {}
    for key, ring, seed, site in configurations(g):
        board, schedules = plans(ring, seed, g["pairs"])
        cases[key] = {}
        for clock, q in product(g["clocks"], g["q"]):
            table = {}
            for control in cfg["controls"]:
                table[control] = [trial(board, schedules, seed, site, clock, q, control, pin)
                                  for pin in cfg["pins"]]
            cases[key][f"{clock}/{q}"] = table
        print("Splice verified", key, file=sys.stderr, flush=True)
    return cases

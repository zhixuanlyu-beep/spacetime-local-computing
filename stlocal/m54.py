"""M54. Phase-sensitive topology, compensation and interventions."""
from itertools import product
import sys

from .chamber import Ring
from .edition import spec
from .evidence import canonical
from .feedback_run import plans, trial
from .feedback_stats import summary
from .feedback_witness import replay
from .m53 import configurations


def artifacts():
    cfg = spec("M54")
    geometry = cfg["geometry"]
    cases = {}
    for key, ring, seed, site in configurations(geometry):
        board, paths = plans(ring, seed, geometry["pairs"])
        results = {}
        for clock, q in product(geometry["clocks"], geometry["q"]):
            results[f"{clock}/{q}"] = {c: trial(board, paths, seed, site, clock, q, c)
                                        for c in cfg["controls"]}
        cases[key] = {"schedules": [p.summary() for p in paths], "effects": results}
        print("M54 verified", key, file=sys.stderr, flush=True)
    report = summary(cases, cfg)
    first = report["observations"]["chord"]["base"]["first_contrast"]
    direct = {}
    if first:
        key, prep, _ = first
        s, t, seed, site = map(int, key.split("/"))
        direct = replay(Ring(s, t), seed, site, geometry["pairs"], prep,
                        cases[key]["effects"][prep])
    report["direct_preparations"] = len(direct)
    return report, {"M54-feedback.json.gz": canonical({"cases": cases, "direct": direct})}

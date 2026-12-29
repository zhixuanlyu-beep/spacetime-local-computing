"""M62. Test locked demand predictions on held-out connected programs."""
from collections import Counter
import sys

from .demand_policy import search
from .demand_service import CATALOGUE, FORECASTS, frozen, physical
from .edition import spec
from .evidence import canonical
from .m56 import measurement


def size(case):
    space = case["space"]
    return sum(space["initial"]) if "initial" in space else space["gate_events"]


def least(examples, key, value):
    if key not in examples or examples[key][0] > value[0]:
        examples[key] = value


def diagnose(cfg, probes, services):
    totals = {p: Counter() for p in cfg["predictors"]}
    mismatches, pairs, changed = {}, {}, {}
    columns = {}
    for j, name in enumerate(cfg["contexts"]):
        cases = {p: Counter() for p in totals}
        for k, row in services.items():
            actual = row[name]["bad"]
            pos = int(k)
            predicted = probes[pos-1]["forecast"][name]
            for p, details in cases.items():
                guess = predicted[p]
                details.update(services=1, eligible=int(not actual), wrong_masks=int(guess != actual),
                               false_permits=int(not guess and actual != 0),
                               false_refusals=int(bool(guess) and not actual),
                               missed_rows=(actual & ~guess).bit_count(),
                               extra_rows=(guess & ~actual).bit_count())
                if guess != actual:
                    mask = guess ^ actual
                    first = (mask & -mask).bit_length()-1
                    item = [size(row[name]), pos, j, first]
                    least(mismatches, p, [item, {"name": name, "predicted": guess, "actual": actual}])
        columns[name] = {p: dict(c) for p, c in cases.items()}
        for p, c in cases.items():
            totals[p].update(c)
    for left, right in cfg["pairs"]:
        key = left+"/"+right
        counts = Counter()
        for k, row in services.items():
            a, b = row[left]["bad"], row[right]["bad"]
            counts.update(lost=int(not a and b != 0), gained=int(not b and a != 0),
                          changed=int(a != b), changed_rows=(a ^ b).bit_count())
            if a != b:
                i = ((a ^ b) & -(a ^ b)).bit_length()-1
                least(changed, key, [[size(row[left])+size(row[right]), int(k), i], [a, b]])
        pairs[key] = dict(counts)
    return {"totals": {p: dict(c) for p, c in totals.items()}, "by_context": columns,
            "smallest_mismatches": mismatches, "pairs": pairs, "smallest_changes": changed}


def analyze(cfg, domain, engine, probes, services):
    summary = {"audit": measurement(cfg, probes, services),
               "diagnosis": diagnose(cfg, probes, services), "search": {}}
    logs = {}
    for name in cfg["contexts"]:
        stats, log = search(cfg, engine, domain, probes, services, name)
        summary["search"][name], logs[name] = stats, log
    return summary, {"services": services, "runs": logs}


def artifacts():
    cfg = spec("M62")
    domain, rows = frozen(cfg)
    summary, records = {}, {}
    for engine in cfg["engines"]:
        probes = rows[engine]
        services = physical(cfg, engine, probes)
        summary[engine], records[engine] = analyze(cfg, domain, engine, probes, services)
        print("M62", engine, len(services), file=sys.stderr, flush=True)
    result = {"catalogue": CATALOGUE, "forecasts": FORECASTS, "tables": domain["tables"],
              "engines": summary, "orders": 128}
    return result, {"M62-demand.json.gz": canonical(records)}

"""M31 retrospective diagnostic. No imports from stlocal or the M30 checker."""
from collections import Counter
from functools import lru_cache
from graphlib import CycleError, TopologicalSorter
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def acyclic(arrows, chord):
    """The short dilation edge is parallel to edge 0. Gray paths are subdivisions."""
    graph = TopologicalSorter()
    n = len(arrows)

    def edge(a, b, sign):
        if sign == 1:
            graph.add(b, a)
        else:
            graph.add(a, b)

    for j, sign in enumerate(arrows):
        edge(j, (j+1) % n, sign)
    edge(n-2, 0, chord)
    edge(0, 1, arrows[0])
    try:
        graph.prepare()
    except CycleError:
        return False
    return True


def ready(arrows, chord, site):
    if (arrows[site-1], arrows[site]) != (-1, 1):
        return False
    if site == -2:
        return chord == 1
    if site == -1:
        return chord == -1
    if site == 0:
        return arrows[-2] == chord == -1
    return True


@lru_cache(maxsize=64)
def forced(radius):
    if type(radius) is not int or radius < 3:
        raise ValueError("expected radius of at least three")
    arrows = [-1] + [1]*(2*radius)
    chord = 1
    prefix = []
    for _ in range(len(arrows)):
        if not acyclic(arrows, chord):
            raise ValueError("invalid source cut")
        options = [x for x in range(-radius, radius+1) if ready(arrows, chord, x)]
        if len(options) != 1:
            raise ValueError(f"source count is {len(options)}")
        x, = options
        arrows[x-1], arrows[x] = 1, -1
        if x == 0:
            arrows[-2] = 1
        if x in (-2, -1, 0):
            chord = -chord
        if not acyclic(arrows, chord):
            return tuple(prefix), x
        prefix.append(x)
    raise ValueError("spent ring unexpectedly continued")


def inspect(data):
    summary = {}
    for panel in ("exhaustive", "horizon", "matter"):
        for variant in ("measured", "expanded"):
            tally = Counter()
            for row in data[panel]:
                case = row.get(variant)
                if not case or case["status"] != "cycle":
                    continue
                r = row["r"]
                *prior, final = case["returns"]
                before = prior[-1]["word"] if prior else row["word"]
                if before != 0 or not final["on"] or final["status"] != "cycle":
                    raise ValueError("refusal is not a spent active cut")
                order, failed = forced(r)
                if order != (*range(1, r+1), *range(-r, -1)) or failed != -1:
                    raise ValueError("unexpected failure site")
                if (final["order"] != list(order) or final["alternate"] != list(order)
                        or final["rejected"] != [failed, failed]):
                    raise ValueError("recorded refusal differs from forced path")
                tally["attempts"] += 1
                tally["different_earlier"] += any(s["order"] != s["alternate"] for s in prior)
                tally["forced_events"] += len(order)
            if tally:
                summary[f"{panel}/{variant}"] = dict(tally)
    return summary


def main():
    evidence = gzip.decompress((ROOT/"results/M30-rings.json.gz").read_bytes())
    print(json.dumps(inspect(json.loads(evidence)), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()

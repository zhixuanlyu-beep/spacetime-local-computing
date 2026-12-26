"""Reconcile periodic labels and find earlier failure witnesses in M29."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from stlocal.dyadic import Capacity
from stlocal.evidence import check, parse
from stlocal.scale import prepare
from tools.check_scales import cut, find_cycle, graph_replay, inputs, layers

ID = "8ff3928507580e73d6f5faf67a71b18b6a20c14eeb3b152abf390414fe3fe900"
OUTPUT = ROOT/"benchmarks/M29-boundary.json"


def fold(counts, r):
    aligned = Counter()
    for site, amount in counts.items():
        aligned[(site+r) % (2*r+1)-r] += amount
    return aligned


def compare(row, histogram):
    k, r, u = row["k"], row["radius"], row["m"]
    v = u ^ row["signal"]
    early, late = histogram[row["first"]], histogram[row["second"]]
    one, total = layers(k*(1+u), k), layers(k*(2+u+v), 2*k)
    projected = fold(one, r), fold(total-one, r)
    same = (early, late) == projected
    if row["match"]["sites"]:
        check(same, True)
        return "same"
    return "address" if same else "physical"


def trial(row, capacity):
    """Two demand priorities. For the diagnostic reverse, use the other trace as a tape."""
    k = row["k"]
    origin = prepare(k, row["radius"], row["m"], tuple(row["gray"]), row["seam"])
    histories, terminals = [], []
    maximum = 1
    for right in (False, True):
        world = origin.particle()
        traces = []
        for segment in range(2):
            trace = []
            count = 0
            try:
                while count < k:
                    if len(trace) >= 8192:
                        raise ValueError("budget exceeded")
                    x = world.prerequisite(right)
                    world = world.fire(x, limit=capacity)
                    maximum = max(maximum, 1+max(map(len, world.ring.lines)))
                    if x == 0:
                        world.validate()
                        count += 1
                    trace.append(x)
            except Capacity as exc:
                return {"capacity": capacity, "reason": str(exc), "packet": segment+1,
                        "completed": len(trace), "center_returns": count, "prior_peak": maximum}
            traces.append(trace)
            if not segment:
                world = world.toggle(row["signal"])
        histories.append(traces)
        terminals.append(world)
    if terminals[0] != terminals[1] or histories[0] == histories[1]:
        raise ValueError("two-priority control failed")
    for world, alternate in zip(terminals, histories[::-1], strict=True):
        for j in (1, 0):
            for site in reversed(alternate[j]):
                world = world.fire(site, back=True, limit=capacity)
            if j:
                world = world.toggle(row["signal"])
        if world.particle() != origin:
            raise ValueError("counterfactual inverse lost information")
    return {"capacity": capacity, "peak": maximum, "orders": 2, "restored": True,
            "events": list(map(len, histories[0]))}


def report():
    check(sha256((ROOT/"experiments/m29_boundary.json").read_bytes()).hexdigest(), ID)
    _, _, raw = inputs()
    hist, trace, _ = graph_replay(raw)
    buckets = {}
    cycles, retests = [], []
    for index, row in enumerate(raw["pressure"]):
        if "match" in row:
            key = compare(row, hist)
            buckets.setdefault(key, []).append(index)
            continue
        source = cut(row["radius"], row["seam"])
        on = row["m"]
        if "first" in row:
            source = trace(source, row["first"], on, row["k"])
            on ^= row["signal"]
        data = [find_cycle(source, on, row["k"], priority) for priority in (False, True)]
        if all(data):
            cycles.append({"row": index, "original": row["error"]["reason"], "packet": 1+int("first" in row),
                           "witnesses": [{"events": log, "black": b, "bridge": d} for log, b, d in data]})
        else:
            check(data, [None, None])
            check(row["error"]["type"], "Capacity")
            retests.append({"row": index, "results": [trial(row, c) for c in (16, 32, 64, 128)]})
    return {"registration": ID, "groups": buckets, "capacity": retests, "cycles": cycles}


if __name__ == "__main__":
    observed = report()
    check(observed, parse(OUTPUT.read_bytes()))
    print({k: len(v) for k, v in observed["groups"].items()})
    print(len(observed["cycles"]), "cycle witnesses and", len(observed["capacity"]), "capacity retests")

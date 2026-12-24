"""Counterfactual paired interventions for the two-packet feedback experiment."""
from collections import Counter
from dataclasses import asdict
from functools import lru_cache
from itertools import product
import numpy as np

from .edition import spec
from .evidence import canonical, check
from .feedback import Feedback
from .interference import PHASES, evolve, observe, prepare, split
from .logic import bit_rows


@lru_cache(maxsize=256)
def compare(field, word, quarters, marker, tolerance):
    """Independent numerical audit, after both the forward and inverse experiments."""
    ops = ("M" if marker != "clear" else "") + word + ("M" if marker == "erase" else "")
    state = evolve(prepare("eigen"), ops)
    reading = observe(state)
    state[1] *= PHASES[quarters]
    predicted = split(state)
    if not np.allclose(predicted, field.array(), atol=tolerance, rtol=0):
        raise ValueError("integer optics disagreement")
    ports = tuple(i for i, arm in enumerate(predicted) if np.linalg.norm(arm) > tolerance)
    check(ports, field.ports())
    return {"ticks": [word.count("A"), word.count("B")], "ports": ports,
            "before_analyzer": reading, "analysis_quarters": quarters}


def one_case(machine, inverse, args, tolerance):
    start = machine.start(*args)
    end, paths = machine.run(start)
    original, backs = inverse.reverse(end)
    if original != start:
        raise ValueError("failed full-state reversal")
    if tuple(map(len, paths)) != tuple(map(len, backs)):
        raise ValueError("different order counts")
    reads = []
    for i, (words, packet) in enumerate(zip(paths, (end.first, end.second))):
        if words:
            reads.append(compare(packet.field, words[0], *machine.settings[i], tolerance))
    if len(reads) == 2:
        if end.second.outgoing != (reads[0]["ports"][0] if machine.connected else 0):
            raise ValueError("wire did not deliver the first port")
    elif end.second != start.second:
        raise ValueError("ambiguous output changed the second packet")
    return {"input": args, "orders": paths, "backward": backs, "readings": reads,
            "state": asdict(end), "needs_coherence": len(reads) == 1}


def experiment(settings, tol):
    device = Feedback(*settings)
    inverse = Feedback(*settings)
    samples = list(bit_rows(sum(settings[:2])))
    rows = [one_case(device, inverse, args, tol)
            for args in product(range(2), range(2), samples, samples)]
    outcomes = {}
    positions = Counter()
    seen = set()
    orders = 0
    for row in rows:
        b, p = row["input"][:2]
        key = f"{b}{p}"
        edges = row["state"]["edges"]
        ports = row["readings"][0]["ports"]
        summary = {"first_ports": ports, "second_control": row["state"]["second"]["outgoing"],
                   "second_ticks": None if row["needs_coherence"] else row["readings"][1]["ticks"],
                   "match_at_stop": int(edges[0][1] == "R")}
        check(summary, outcomes.setdefault(key, summary))
        positions[summary["match_at_stop"]] += 1
        a, d = map(len, row["orders"])
        orders += (a * max(1, d)) ** 2
        seen.add(canonical(row["state"]))
    if len(seen) != len(rows):
        raise ValueError("different preparations collapsed to one complete state")
    held = sum(r["needs_coherence"] for r in rows)
    return ({"attempted": len(rows), "completed": len(rows) - held, "needs_coherence": held,
             "full_distinct": len(seen), "match_histogram": [positions[0], positions[1]],
             "order_pairs_by_composition": orders, "by_input": outcomes}, rows)


def intervention(a, b, expect_change):
    count = changes = 0
    for x, y in zip(a, b, strict=True):
        check(x["input"], y["input"])
        check(x["orders"][0], y["orders"][0])
        if x["needs_coherence"] or y["needs_coherence"]:
            raise ValueError("no deterministic port")
        if x["readings"][0]["ports"] == y["readings"][0]["ports"]:
            raise ValueError("analyzer did not flip the port")
        edge_change = x["state"]["edges"] != y["state"]["edges"]
        visit_change = x["readings"][1]["ticks"] != y["readings"][1]["ticks"]
        if edge_change != visit_change or visit_change != expect_change:
            raise ValueError("uncontrolled effect")
        changes += int(visit_change)
        count += 1
    return {"compared": count, "changed_second_routing": changes}


def artifacts():
    cfg = spec("M10")
    cases, details = {}, {}
    for name, setting in cfg["cases"].items():
        cases[name], details[name] = experiment(setting, cfg["independent_readout_tolerance"])
    effects = {a: intervention(details[a], details[b], a != "cut") for a, b in
               (("coupled", "opposite"), ("cut", "cut_opposite"), ("erased", "erased_opposite"))}
    for name in ("marked", "marked_opposite", "equal", "equal_opposite"):
        check(cases[name]["completed"], 0)
    check(cases["equal_aligned"]["needs_coherence"], 0)
    check(cases["erased"]["by_input"], cases["coupled"]["by_input"])
    totals = {k: sum(row[k] for row in cases.values())
              for k in ("attempted", "completed", "needs_coherence", "order_pairs_by_composition")}
    return {"settings": cases, "effects": effects, **totals}, {"M10-loop.json.gz": canonical(details)}

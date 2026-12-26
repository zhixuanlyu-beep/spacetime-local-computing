"""Prospective finite-ring accounting with off-line controls and real carrier switches."""
from collections import Counter
from itertools import product
from math import gcd

from .causal_clock import background
from .edition import spec
from .evidence import canonical, check
from .m19 import archive, checkpoint
from .ring_counts import envelope, final_mask
from .ring_engine import COUNTER_BITS, EVENT_LIMIT, execute, exterior, prepare, pulses
from .scale_law import cumulative


def horizon_words(r):
    length = 2*r-2
    step = next(s for s in range(3, length+3, 2) if gcd(s, length) == 1)
    masks = set()
    for m in (0, 1, 2, length//2, length-1, length):
        masks.add((1 << m)-1)
        masks.add(((1 << m)-1) << (length-m))
        masks.add(sum(1 << (i*step % length) for i in range(m)))
    return sorted(masks)


def material_words(r):
    length = 2*r-2
    return sorted({0, (1 << length)-1, (1 << (length//2))-1,
                   sum(1 << j for j in range(0, length, 2)),
                   sum(1 << j for j in range(length) if (j*j+3*j+1) % 7 < 3)})


def alternatives(r, word, b, h, actual):
    n = cumulative(b+h, b)
    folded = Counter()
    for x, amount in n.items():
        folded[(x+r) % (2*r+1)-r] += amount
    packed = (1 << word.bit_count())-1
    return {"unfolded": n == actual, "periodic": folded == actual,
            "packed": envelope(r, packed, b, h) == actual,
            "added": envelope(r, word, b, h, additive=True) == actual}


def compare(r, word, outcome):
    actual = Counter()
    h = streak = 0
    capacity = word.bit_count()
    prior = 0
    for b, turn in enumerate(outcome["returns"], 1):
        h += turn["on"]
        streak = streak+1 if turn["on"] else 0
        estimate = envelope(r, word, b, h)
        turn["negative_before"] = capacity-h+turn["on"]
        turn["predict_available"] = estimate is not None
        turn["streak_predicts"] = streak <= capacity
        turn["carrier_ok"] = turn["signal"] == (prior ^ turn["on"])
        prior = turn["on"]
        if turn["status"] == "ok":
            actual.update(turn["order"])
            turn["comparisons"] = alternatives(r, word, b, h, actual)
            turn["exact"] = bool(estimate == actual and turn["word"] == final_mask(r, word, estimate)
                                  and turn["word"].bit_count() == capacity-h
                                  and Counter(turn["order"]) == Counter(turn["alternate"]))
        elif turn["status"] == "capacity":
            turn["exact"] = None
        else:
            turn["exact"] = estimate is None and turn["status"] in ("cycle", "blocked")
    outcome["matched"] = (outcome["status"] in ("complete", "cycle", "blocked")
                          and all(outcome["restored"])
                          and all(t["exact"] and t["carrier_ok"] for t in outcome["returns"]))
    return outcome


def run(world, instructions, budget, **description):
    r, word = world.radius, exterior(world)
    item = {"r": r, "word": word, "negative": word.bit_count(), **description}
    outcome = execute(world, instructions, budget["gray"])
    item["measured"] = compare(r, word, outcome)
    if outcome["status"] == "capacity":
        retry = execute(world, instructions, budget["gray_retry"])
        item["expanded"] = compare(r, word, retry)
    return item


def varied(panel, budget):
    rows = []
    for r in panel["radii"]:
        prior = {exterior(background(r, (0, 0, 0, 0), reverse_seam=s)) for s in (False, True)}
        for word in range(1 << (2*r-2)):
            world = prepare(r, word)
            for levels in product((0, 1), repeat=panel["runs"]):
                rows.append(run(world, pulses(levels), budget, targets=levels, new_signs=word not in prior))
    return rows


def waiting(panel, budget):
    rows = []
    for r in panel["radii"]:
        for word in horizon_words(r):
            m = word.bit_count()
            world = prepare(r, word)
            for levels in ((1,)*(m+1), (0, 1)*m+(0, 0, 1)):
                rows.append(run(world, pulses(levels), budget, targets=levels))
    return rows


def carriers(panel, budget):
    rows = []
    for r in panel["radii"]:
        for word, m, gray in product(material_words(r), panel["m"], panel["gray"]):
            world = prepare(r, word, m, tuple(gray))
            rows.append(run(world, (None,)*panel["returns"], budget, m=m, gray=gray))
    return rows


def previous(cfg):
    checkpoint("M29", cfg["checkpoint"])
    data = archive("M29-scales.json.gz")
    rows, totals = [], Counter()
    for j, row in enumerate(data["pressure"]):
        k, r, u = row["k"], row["radius"], row["m"]
        v = u ^ row["signal"]
        world = background(r, (0, 0, u, 0), tuple(row["gray"]), row["seam"])
        word = exterior(world)
        first = envelope(r, word, k, k*u)
        end = envelope(r, word, 2*k, k*(u+v))
        phase = "entrance" if first is None else "continuation" if end is None else "feasible"
        record = {"row": j, "word": word, "negative": word.bit_count(), "phase": phase}
        if "match" in row:
            a, b = (Counter(data["trajectories"][row[key]]["forward"]) for key in ("first", "second"))
            record["ok"] = a == first and a+b == end
            category = "old_match" if row["match"]["sites"] else "recovered_counts"
        elif row["error"]["type"] == "Capacity":
            trial = execute(world, pulses((u,)*k+(v,)*k), 32)
            record["at_32"] = compare(r, word, trial)
            record["ok"] = phase == "feasible" and trial["matched"] and trial["status"] == "complete"
            category = "material_limit"
        else:
            record["ok"] = row["status"] == phase
            category = "direction_"+row["status"]
            if "first" in row:
                record["ok"] &= first == Counter(data["trajectories"][row["first"]]["forward"])
        record["category"] = category
        totals[category] += 1
        rows.append(record)
    return {"inputs": len(rows), "matched": sum(q["ok"] for q in rows), "groups": dict(totals)}, rows


def summary(rows):
    attempts = [r["measured"] for r in rows]
    expanded = [r["expanded"] for r in rows if "expanded" in r]
    total, failures, mismatches = Counter(), {}, []
    witnesses, same_budget = {}, None
    for index, (row, outcome) in enumerate(zip(rows, attempts, strict=True)):
        if not outcome["matched"]:
            mismatches.append(index)
        signals = sum(turn["signal"] for turn in outcome["returns"])
        total["repeated_toggles"] += signals >= 2
        previous = []
        for b, turn in enumerate(outcome["returns"], 1):
            previous.append(turn["on"])
            if turn["status"] == "capacity":
                continue
            total["tests"] += 1
            success = turn["status"] == "ok"
            total["correct_availability"] += turn["predict_available"] == success
            total["streak_correct"] += turn["streak_predicts"] == success
            if turn["streak_predicts"] != success:
                failures.setdefault("streak", [index, b])
            if not success:
                continue
            total["completed"] += 1
            total["sites_and_arrows"] += bool(turn["exact"])
            total["events"] += len(turn["order"])
            total["distinct_orders"] += turn["order"] != turn["alternate"]
            for comparator, equal in turn["comparisons"].items():
                total[comparator] += equal
                if not equal:
                    failures.setdefault(comparator, [index, b])
            # A pair with identical request and budget but different actual work.
            key = row["r"], row["negative"], tuple(previous)
            events = sum(len(t["order"]) for t in outcome["returns"][:b])
            saved = witnesses.setdefault(key, (index, b, events))
            if (same_budget is None and saved[-1] != events and
                    rows[saved[0]]["word"] != row["word"]):
                same_budget = [saved, [index, b, events]]
    return {"runs": len(rows), "matched": sum(t["matched"] for t in attempts),
            "masks": len({(r["r"], r["word"]) for r in rows}),
            "both_restored": sum(all(t["restored"]) for t in attempts),
            "outcomes": dict(Counter(t["status"] for t in attempts)), "comparisons": dict(total),
            "first_failures": failures, "same_budget": same_budget, "mismatches": mismatches,
            "expanded": len(expanded), "expanded_matched": sum(t["matched"] for t in expanded),
            "peak_counter_bits": max(t["counter_bits"] for t in attempts)}


def artifacts():
    cfg = spec("M30")
    budget, panels = cfg["budget"], cfg["panels"]
    check([budget["site_bits"], budget["max_events_per_return"]], [COUNTER_BITS, EVENT_LIMIT])
    previous_report, prior = previous(cfg)
    raw = {"retrospective": prior}
    result = {"retrospective": previous_report}
    for key, experiment in (("exhaustive", varied), ("horizon", waiting), ("matter", carriers)):
        raw[key] = experiment(panels[key], budget)
        result[key] = summary(raw[key])
    result["new_signs"] = summary([r for r in raw["exhaustive"] if r["new_signs"]])
    return result, {"M30-rings.json.gz": canonical(raw)}

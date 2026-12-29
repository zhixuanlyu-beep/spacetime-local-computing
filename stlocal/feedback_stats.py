"""Read-only contrasts for M54. No maximization over schedules or unobserved phases."""
from collections import Counter
from fractions import Fraction

from .feedback_run import linear
from .record_effects import ZERO

OBSERVATIONS = {"pairs": ("g_in", "u", "both", "drive", "chord", "port", "g_out"),
                "detector": ("left", "parity")}


def check_control(rows):
    for group, names in OBSERVATIONS.items():
        for i, base in enumerate(rows["base"][group]):
            for name in names:
                u, v, _, _, d = base[name]
                if linear((1, [u, v, 0, 0, d])) != rows["tag"][group][i][name]:
                    raise ArithmeticError("orthogonal mark differs from a mixture")
                if any(rows["swap"][group][i][name][2:4]):
                    raise ArithmeticError("unmixed matter phases interfere")
    for control in ("matter", "shape"):
        for row in rows[control]["pairs"]:
            if any(row["chord"][2:4]) or control == "shape" and row["chord"] != ZERO:
                raise ArithmeticError("chord responded without material control")


def terms(key):
    if key == "base":
        return ((1, "base"),)
    if key == "joint":
        return ((1, "base"), (-1, "clock"), (-1, "feedback"), (1, "clock_feedback"))
    return ((1, "base"), (-1, key))


def examine(cases, group, name, control):
    counts = Counter(total=0, unequal_diagonal=0, mean=0, contrast=0, probability=0,
                     active_preparations=0)
    entries = terms(control)
    onset = Counter()
    example = first_probability = maximum_at = None
    largest = Fraction()
    for key, data in cases.items():
        for prep, rows in data["effects"].items():
            seen = False
            streams = [rows[k][group] for _, k in entries]
            for i, rows_here in enumerate(zip(*streams, strict=True), 1):
                items = [(c, row[name]) for (c, _), row in zip(entries, rows_here, strict=True)]
                u, v, x, y, d = linear(*items)
                contrast = bool(x or y)
                probability = bool(contrast or u+v)
                counts["total"] += 1
                counts["unequal_diagonal"] += u != v
                counts["mean"] += u+v != 0
                counts["probability"] += probability
                counts["contrast"] += contrast
                loc = [key, prep, i]
                if probability and (first_probability is None or i < first_probability[2]):
                    first_probability = loc
                if not contrast:
                    continue
                if not seen:
                    onset[str(i)] += 1
                    seen = True
                if example is None or i < example[2]:
                    example = loc
                delta = Fraction(2*max(abs(x), abs(y)), d)
                if delta > largest:
                    largest, maximum_at = delta, loc
            counts["active_preparations"] += seen
    return {**counts, "contrast_onset": dict(onset), "first_contrast": example,
            "first_probability": first_probability, "maximum_contrast_at": maximum_at,
            "maximum_contrast": [largest.numerator, largest.denominator]}


def summary(cases, config):
    # Use protocol order for all ties even when loading sorted archival JSON.
    g = config["geometry"]
    devices = [f"{r['s']}/{r['t']}/{w}/{x}" for r in g["rings"] for w in r["words"] for x in r["sites"]]
    settings = [f"{clock}/{q}" for clock in g["clocks"] for q in g["q"]]
    if set(devices) != cases.keys() or any(
            set(settings) != case["effects"].keys() or any(
                runs.keys() != config["controls"].keys() for runs in case["effects"].values())
            for case in cases.values()):
        raise ValueError("unexpected device, preparation or comparison")
    cases = {k: {**cases[k], "effects": {s: cases[k]["effects"][s] for s in settings}} for k in devices}
    stats = {}
    for group, names in OBSERVATIONS.items():
        for name in names:
            stats[name] = {c: examine(cases, group, name, c) for c in (*config["controls"], "joint")}
    count = Counter()
    for device in cases.values():
        count["devices"] += 1
        for schedule in device["schedules"]:
            count["different_inverse"] += schedule["different_inverse"]
        for prep in device["effects"].values():
            count["preparations"] += 1
            check_control(prep)
            for run in prep.values():
                count["column_recoveries"] += 2*len(device["schedules"])
                count["verified_pairs"] += len(run["pairs"])
                count["verified_detector_visits"] += len(run["detector"])
    return {"counts": dict(count), "observations": stats,
            "chord_response": bool(stats["chord"]["base"]["contrast"]),
            "reverse_influence": bool(stats["left"]["shape"]["probability"] or
                                      stats["parity"]["shape"]["probability"])}

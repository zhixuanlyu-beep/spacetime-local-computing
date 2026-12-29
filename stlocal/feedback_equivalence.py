"""When clock-dependent routing is removed, the material channel sees only parity."""
from collections import Counter

from .chamber_field import Setting, apply, certify, operator, predicted
from .chamber_law import instructions
from .evidence import check

EQUIVALENT = ("shape", "clock", "clock_feedback")


def commute():
    """Verify U1 = U0 X_g and test commutation with X_g on every input."""
    result = {}
    words = [instructions(i) for i in (0, 1)]
    for cut in (*EQUIVALENT, "none", "feedback"):
        counts = Counter()
        for q in range(4):
            mode = Setting(q, cut=cut)
            forward = []
            for u in range(2):
                cols = operator(words, mode, u)
                check(cols, predicted(mode, u))
                certify(cols, operator(words, mode, u, True))
                forward.append(cols)
            for v in range(32):
                check(forward[1][v], forward[0][v ^ 2])
                shifted = tuple(sorted((k ^ 2, a, b) for k, a, b in forward[0][v]))
                counts["commuting_columns"] += shifted == forward[0][v ^ 2]
                counts["drive_columns"] += 1
        if cut in EQUIVALENT and counts["commuting_columns"] != 128:
            raise ArithmeticError("factorization failed")
        result[cut] = dict(counts)
    return result


def pinned(q, h):
    """On p and clock use the h branch, preserving any value of actual g."""
    raw = predicted(Setting(q, cut="feedback"), 0)
    out = []
    for v in range(32):
        chosen = (v & ~2) | (h << 1)
        if any((k & 2) != h << 1 for k, _, _ in raw[chosen]):
            raise ArithmeticError("branch changed the stored switch")
        out.append(tuple(((k & ~2) | (v & 2), a, b) for k, a, b in raw[chosen]))
    return tuple(out)


def slide_test():
    """Post-observation check of the no-feedback identity on all columns."""
    records = Counter()
    for cut in ("feedback", "none"):
        for phase in range(4):
            for u in (0, 1):
                later = predicted(Setting(phase, cut=cut), u)
                for q in range(4):
                    for h in (0, 1):
                        first = pinned(q, h)
                        for v in range(32):
                            basis = {v: (1, 0)}
                            a = apply(later, apply(first, basis))
                            b = apply(first, apply(later, basis))
                            records[cut+"_tested"] += 1
                            records[cut+"_different"] += a != b
                            if cut == "feedback" and a != b:
                                raise ArithmeticError(("noncommuting", phase, u, q, h, v))
    return dict(records)


def blind(cases):
    counts = Counter()
    for device in cases.values():
        for runs in device["effects"].values():
            ref, *others = [runs[key] for key in EQUIVALENT]
            for x, y, z in zip(ref["pairs"], *(other["pairs"] for other in others), strict=True):
                check(x["u"], y["u"])
                check(x["u"], z["u"])
                counts["u"] += 1
                counts["different_chord"] += not x["chord"] == y["chord"] == z["chord"]
                counts["different_port"] += not x["port"] == y["port"] == z["port"]
            for other in others:
                check(other["detector"], ref["detector"])
            counts["identical_detector_visits"] += len(ref["detector"])
    return dict(counts)

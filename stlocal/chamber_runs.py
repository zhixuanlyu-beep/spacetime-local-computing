"""Prepare finite mirror cases and extract field instructions from observed events."""
from collections import Counter
from itertools import product

from .chamber import Ring
from .chamber_checks import brute, ongoing, priority_check
from .chamber_law import material_law
from .evidence import check


def inputs(cfg):
    for s, t in product(cfg["small"]["s"], cfg["small"]["t"]):
        ring = Ring(s, t)
        for word in range(1 << (s+t-2)):
            yield "small", f"{s}/{t}/{word}", ring, word
    for s, t in cfg["larger"]["sizes"]:
        ring = Ring(s, t)
        size = s+t-2
        mask = (1 << size)-1
        alternating = sum(1 << k for k in range(0, size, 2))
        patterns = {"all-zero": 0, "all-one": mask, "alternating": alternating,
                    "complementary-alternating": mask ^ alternating}
        for tag in cfg["larger"]["directions"]:
            word = patterns[tag]
            yield "larger", f"{s}/{t}/{word}", ring, word


def experiment(cfg):
    geometry, codes, statistics = {}, {}, {}
    for cohort, key, ring, word in inputs(cfg):
        totals = statistics.setdefault(cohort, Counter())
        totals["entrances"] += 1
        start = ring.audit(ring.entrance(word))
        law = material_law(ring, start)
        cases = {}
        for h, b in product((0, 1), repeat=2):
            controls = (h, b)
            record = priority_check(ring, start, controls)
            actual = record["word"]
            check(actual, codes.setdefault(h, actual))
            check(record["sample"], law["source"])
            check(record["events"], 2*ring.board.s+3*ring.board.t+8)
            if cohort == "small":
                audit = brute(ring, start, controls, cfg["small"]["state_limit"])
                record["audit"] = audit
                for label in ("ideals", "arcs", "diamonds", "already_enabled_outside", "orders"):
                    totals[label] += audit[label]
                totals["max_ideals"] = max(totals["max_ideals"], audit["ideals"])
            else:
                free = [ongoing(ring, start, controls, cfg["samples"]["pairs"], high) for high in (False, True)]
                record["free"] = free
                totals["free_runs"] += len(free)
                totals["free_outside"] += sum(x["outside_boundary"] for x in free)
                totals["free_events"] += sum(x["events"] for x in free)
                totals["different_work"] += int(free[0]["events"] != free[1]["events"])
            totals["branches"] += 1
            totals["other_inverse"] += record["other_inverse"]
            totals["forward"] += 2*record["events"]
            cases[str(h)+str(b)] = record
        geometry[key] = {"cohort": cohort, "law": law, "cases": cases}
    return geometry, [codes[0], codes[1]], {k: dict(v) for k, v in statistics.items()}

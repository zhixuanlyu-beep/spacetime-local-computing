"""M53. Retained histories versus one coherent bit and immediate uncomputation."""
from collections import Counter
from fractions import Fraction
from itertools import product
import sys

from .chamber import Ring
from .edition import spec
from .evidence import canonical
from .m19 import archive
from .record_fifo import audit, classes
from .record_service import services, trial
from .record_station import readings
from .record_witness import witness


def configurations(cfg):
    for item in cfg["rings"]:
        ring = Ring(item["s"], item["t"])
        for seed, x in product(item["words"], item["sites"]):
            yield f"{ring.board.s}/{ring.board.t}/{seed}/{x}", ring, seed, x


def difference(cases, arm, other, observable):
    count = Counter(effects=0, probabilities=0, comparisons=0, conditions=0)
    first = Counter()
    best = Fraction()
    example = None
    for key, data in cases.items():
        for prep, rows in data["effects"].items():
            hit = False
            for i, (a, b) in enumerate(zip(rows[arm], rows[other], strict=True), 1):
                left, right = a[observable], b[observable]
                count["comparisons"] += 1
                count["effects"] += left != right
                p, q = readings(left)["pure"], readings(right)["pure"]
                count["probabilities"] += p != q
                if p == q:
                    continue
                if i == 1:
                    raise ArithmeticError("memory changed the first visit")
                if not hit:
                    first[str(i)] += 1
                    hit = True
                for phase, (x, y) in enumerate(zip(p, q, strict=True)):
                    gap = abs(Fraction(*x)-Fraction(*y))
                    if gap > best:
                        example, best = [key, prep, i, phase, x, y], gap
            count["conditions"] += hit
    return {**count, "first": dict(first), "maximum": [best.numerator, best.denominator],
            "example": example}


def census(cases, visits):
    contrasts = {}
    for arm, other, observable in (("xor", "fresh", "parity"), ("xor", "fresh", "left"),
                                   ("fresh", "echo", "left"), ("xor", "echo", "left")):
        contrasts[f"{arm}/{other}/{observable}"] = difference(cases, arm, other, observable)
    supports = [Counter() for _ in range(visits)]
    count = Counter(devices=len(cases))
    for device in cases.values():
        for route in device["routes"]:
            memory = route["memory"]
            if not memory["D_free"] or memory["peak_full"] != visits:
                raise ArithmeticError("export did not release D")
            count["hops_each_way_per_preparation"] += memory["hops_each_way"]
            count["different_inverses"] += route["different_inverse"]
        for case in device["effects"].values():
            count["conditions"] += 1
            count["columns_restored"] += 2*len(case)*len(device["routes"])
            for i, row in enumerate(case["fresh"]):
                size = len(row["histories"])
                supports[i][str(size)] += 1
                count["history_effects"] += size
    return {"counts": dict(count), "support_histograms": [dict(row) for row in supports],
            "contrasts": contrasts,
            "left_disturbed": any(row["probabilities"] for k, row in contrasts.items()
                                  if k.endswith("/left"))}


def artifacts():
    cfg = spec("M53")
    geometry = cfg["geometry"]
    visits = geometry["visits"]
    capacities = [audit(c) for c in range(cfg["capacity"]["max_external"]+1)]
    old = archive("M52-records.json.gz")
    example = witness()
    cases = {}
    for key, ring, seed, x in configurations(geometry):
        board, plans = services(ring, seed, x, geometry)
        table = {}
        for clock, q in product(geometry["clocks"], geometry["q"]):
            prep = f"{clock}/{q}"
            rows = trial(board, seed, x, plans, clock, q)
            references = old[key]["effects"][prep]["scatter"]
            if [r["parity"] for r in rows["xor"]] != references[:visits]:
                raise ArithmeticError(("M52 mismatch", key, prep))
            table[prep] = rows
        cases[key] = {"routes": [p.summary() for p in plans], "effects": table}
        print("M53 verified", key, file=sys.stderr, flush=True)
    result = {"capacities": capacities, "witness": example,
              "classes": [classes(j) for j in range(1, visits+1)],
              **census(cases, visits), "service_passed": True}
    return result, {"M53-histories.json.gz": canonical(cases)}

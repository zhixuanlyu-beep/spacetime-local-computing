"""Small exact controls for the M51 reader. All amplitudes use integer pairs."""
from collections import Counter
from functools import lru_cache
from itertools import product
from math import gcd

from .edition import spec
from .evidence import check
from .holdout_sensor import apparatus, challenge


def readout(g2, direction, phi, analyzer, indistinguishable=True):
    """Left-port probability in quarters, g2 = twice the real field overlap."""
    if direction not in (-1, 1):
        raise ValueError("nonadjacent material modes")
    projection = (1, 0, -1, 0)[(phi-direction*analyzer) % 4]
    return 2 + (g2*projection if indistinguishable else 0)


def quarters(values):
    if any(d <= 0 or 4*n % d or not 0 <= n <= d for n, d in values):
        raise ValueError("unexpected probability grid")
    return tuple(4*n//d for n, d in values)


def positions(geometry):
    """Move each named edge independently using the inverse index map."""
    law = geometry["transport"]
    source, perm = law["source"], law["permutation"]
    check(sorted(perm), list(range(len(perm))))
    a, b = geometry["initial"]
    check([a, b], [source, (source+1) % len(perm)])
    origin = b
    book, words = [], [[], []]
    for frame in geometry["frames"]:
        for word, pos in zip(words, (a, b)):
            word.append(str(int(pos == source)))
        a, b = perm.index(a), perm.index(b)
        sign = (b-a) if abs(b-a) == 1 else 0
        check([a, b, sign], [frame[k] for k in ("a", "b", "sign")])
        records = frame["memory"]
        if sign:
            # Repeating a copy at the original site may leave two identical
            # ones, which restore interference while leaving the record dirty.
            local = [int(a == origin), int(b != origin)]
            tags = {"none": [0, 0], "keep": [0, 1], "relay": [0, 0], "local": local}
            for name, bits in tags.items():
                check(records[name]["tags"], [v << origin for v in bits])
                check([records[name]["same"], records[name]["clean"]],
                      [bits[0] == bits[1], not any(bits)])
            moves = min(abs(origin-a), abs(origin-b))
            check(sum(op == "swap" for op, _ in records["relay"]["word"]), moves)
        else:
            check(records, {})
        book.append([a, b])
    check([a, b], geometry["initial"])
    return {"origin": origin, "length": len(perm), "frames": book,
            "words": ["".join(w) for w in words]}


def matter(data, report):
    signatures = [{k: quarters(v) for k, v in r.items()} for r in data["readouts"]]

    @lru_cache(None)
    def signature(g2, sign, local):
        result = {"input": tuple(readout(g2, sign, r, 0) for r in range(4))}
        for k, same in (("keep", False), ("none", True), ("relay", True), ("local", local)):
            result[k] = tuple(readout(g2, sign, 1, r, same) for r in range(4))
        return result

    keys = sorted(next(iter(data["cases"].values()))["trials"])
    panes, counts, audit = {}, {}, {}
    for label, case in data["cases"].items():
        info = positions(case["geometry"])
        check(sorted(case["trials"]), keys)
        group = case["cohort"]
        audit[label] = {}
        level = counts.setdefault(group, {"all": Counter(), "intact": Counter()})
        series = []
        for key in keys:
            samples = case["trials"][key]["samples"]
            aggregate = Counter()
            values = []
            for frame, (x, y, d, idx) in zip(case["geometry"]["frames"], samples, strict=True):
                if d <= 0 or y or abs(x) > d or (2*x) % d:
                    raise ValueError("overlap outside the measured five values")
                g2 = 2*x//d
                values.append(str(2+g2))
                aggregate["cuts"] += 1
                sign = frame["sign"]
                if not sign:
                    check(idx, None)
                    aggregate["blocked"] += 1
                    continue
                if type(idx) is not int or not 0 <= idx < len(signatures):
                    raise ValueError("missing adjacent readout")
                local = frame["memory"]["local"]
                if signatures[idx] != signature(g2, sign, local["same"]):
                    raise ValueError("mixer probabilities disagree")
                aggregate["adjacent"] += 1
                aggregate["visible"] += int(bool(g2))
                aggregate["dirty_visible"] += int(bool(g2) and local["same"] and not local["clean"])
            series.append("".join(values))
            level["all"].update(aggregate)
            if key.endswith("/off/none"):
                level["intact"].update(aggregate)
            audit[label][key] = [aggregate[k] for k in ("cuts", "adjacent", "visible", "dirty_visible")]
        panes[label] = {**info, "samples": series}
    for group, totals in counts.items():
        for scope, computed in totals.items():
            for k, v in computed.items():
                check(v, report["groups"][group][scope][k])
    check(len(panes)*len(keys), report["trials"])
    return {"modes": keys, "entries": panes, "totals": counts}, audit


def ranks():
    return {0, 77} | {a*10+b for a in range(1, 7) for b in range(1, 7)
                      if not (a == 6 and b < 3 or b >= 5 and a < 4)}


def waiting(data, report):
    totals, pairs = Counter(), Counter()
    for item in data["ideals"].values():
        census = dict(item["rank_counts"])
        check(sum(census.values()), item["ideals"])
        check(sum(n for k, n in census.items() if k//10 != k%10), item["unequal"])
        pairs.update(census)
        totals.update({k: item[k] for k in ("ideals", "arcs", "diamonds", "unequal", "halves")})
    check(sorted(pairs), sorted(ranks()))
    check(sorted(pairs), report["observed_ranks"])
    for k, count in totals.items():
        check(count, report["small"][k])
    maps = report["collision"]
    norms = {}
    for name in ("naive", "flagged", "two_way"):
        a, b = maps[name]
        norms[name] = [1+int(a == b), 1-int(a == b)]
    check(norms, maps["norm_squared_plus_minus"])
    views = {}
    for q, family in report["fringes"].items():
        check(family["off"], family["erase"])
        for bins in family.values():
            check([sum(row) for row in bins], [64]*4)
        views[q] = {key: quarters([(r[0], 64) for r in bins]) for key, bins in family.items()}
    return {"pairs": dict(pairs), "norms": norms, "fringes": views}, totals


def normalized(rows):
    divisor = gcd(*rows)
    if divisor <= 0:
        raise ArithmeticError("null field")
    return [v//divisor for v in rows]


def finite(clock, phases, marker, word, view):
    """Two visits collapsed to an arm sum with a net 2 or 3 cyclic shifts."""
    state = {(0, 0, j, 0): z for j, z in enumerate(clock) if any(z)}
    for letter in word:
        result = {}
        for (p, g, j, e), (x, y) in state.items():
            h = g ^ int(letter)
            for arm, out in product(range(2), repeat=2):
                shift = 2 + (arm ^ h)
                key = (out, h ^ out, (j+shift) % 4, e ^ (arm if marker == "keep" else 0))
                turn = arm*(int(phases[int(letter)]) + 2*(p ^ out)) % 4
                a, b = [(x, y), (-y, x), (-x, -y), (y, -x)][turn]
                u, v = result.get(key, (0, 0))
                result[key] = (u+a, v+b)
        state = result
    bins = [0]*(4 if view == "joint" else 2)
    for (p, g, _, _), (x, y) in state.items():
        k = {"joint": p+2*g, "p": p, "g": g, "parity": p ^ g}[view]
        bins[k] += x*x+y*y
    return normalized(bins)


def rational(word):
    """The two H gates cancel between consecutive steps. Multiply only phases."""
    x, y, d = 1, 0, 1
    for letter in word:
        if letter == "0":
            x, y, d = 3*x-4*y, 4*x+3*y, 5*d
        elif letter == "1":
            x, y = -y, x
        else:
            raise ValueError("binary word required")
    if x*x+y*y != d*d:
        raise ArithmeticError("phase norm")
    return normalized([d+x, d-x])


def terminal(data, report, cfg):
    setup = spec("M48")
    audit, settings, by_name = {}, {}, {}
    names = sorted(set(data["cases"])-{"rational/p"})
    check(len(names), report["groups"]["finite"]["count"])
    words = ["".join(bits) for n in range(cfg["short_word"]+1) for bits in product("01", repeat=n)]
    for name in names:
        prefix, view = name.rsplit("/", 1)
        clock, phase, marker = prefix.split("/")
        if prefix not in by_name:
            by_name[prefix] = apparatus(prefix, setup)
        read, _ = by_name[prefix]
        case = data["cases"][name]
        exact = case["grades"]["repair_high"]
        check(exact["result"], "exact")
        costs = {k: [v["gates"], v["wires"]] for k, v in case["hardware"].items()}
        settings[name] = {"rank": exact["rank"], "states": case["reference"]["minimal"],
                          "novel": name in report["novel"], "seen": bool(case["prior"]), "cost": costs}
        audit[name] = []
        for word in words:
            measured = finite(setup["clocks"][clock], phase, marker, word, view)
            check(measured, read(word, view))
            audit[name].append(measured)
    for _, clear in by_name.values():
        clear()
    read, clear = challenge()
    audit["rational/p"] = []
    for word in words:
        sample = rational(word)
        check(sample, read(word, "p"))
        audit["rational/p"].append(sample)
    check([rational("0"*n) for n in range(len(report["challenge"]["zeros"]))], report["challenge"]["zeros"])
    for n in range(cfg["max_word"]+1):
        row = rational("0"*n)
        check(sum(row), 5**n)
        check(row, read("0"*n, "p"))
    clear()
    return {"clocks": setup["clocks"], "views": settings, "limit": cfg["max_word"]}, audit

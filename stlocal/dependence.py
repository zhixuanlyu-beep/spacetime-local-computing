"""M41. Ask about a linear combination lost by a tentative input action."""
from fractions import Fraction
from math import gcd

from .predictive import Stop, learn, on_grid


def first_relation(rows):
    """Return the first primitive dependence; track original row coefficients."""
    n = len(rows)
    basis = []
    for i, row in enumerate(rows):
        v = list(row)
        coeff = [int(i == j) for j in range(n)]
        for k, reduced, previous in basis:
            if v[k]:
                scale = gcd(reduced[k], v[k])
                a, b = reduced[k]//scale, v[k]//scale
                v = [a*x-b*y for x, y in zip(v, reduced, strict=True)]
                coeff = [a*x-b*y for x, y in zip(coeff, previous, strict=True)]
                common = gcd(*v, *coeff)
                if common > 1:
                    v = [x//common for x in v]
                    coeff = [x//common for x in coeff]
        pivot = next((j for j, x in enumerate(v) if x), None)
        if pivot is None:
            factor = gcd(*coeff)*(1 if next(x for x in coeff if x) > 0 else -1)
            return tuple(x//factor for x in coeff)
        basis.append((pivot, v, coeff))
    return None


def fraction(x):
    return x.numerator, x.denominator


def diagnose(basis, probes, answers, scale):
    def block(u):
        return [[on_grid(answers[p+u+z], scale)[j] for z, j in probes] for p in basis]

    for u in "01":
        relation = first_relation(block(u))
        if relation is None:
            continue
        coeff = [(p, c) for p, c in zip(basis, relation, strict=True) if c]
        for z, j in probes:
            original = sum(c*on_grid(answers[p+z], scale)[j] for p, c in coeff)
            if original:
                return {"u": u, "terms": coeff, "suffix": z, "bin": j,
                        "rank": len(basis), "power": None,
                        "values": [fraction(Fraction(original, scale)), (0, 1)]}
        raise ArithmeticError("the original minor was not independent")
    return None


def fit(ask, cfg, method):
    rank, enabled = cfg["policies"][method]
    limits = {**cfg["limits"], "rank": rank}
    records = []

    def refine(basis, probes, answers, query, prefixes, suffixes, scale):
        evidence = diagnose(basis, probes, answers, scale)
        if evidence is None:
            return False
        records.append(evidence)
        u, z, j = evidence["u"], evidence["suffix"], evidence["bin"]
        for m in range(2, 1+limits["repeat"]):
            combination = Fraction(0)
            for w, coefficient in evidence["terms"]:
                bins = query(w+u*m+z)
                combination += Fraction(coefficient*bins[j], sum(bins))
            evidence["values"].append(fraction(combination))
            if combination:
                evidence["power"] = m
                suffixes.update(u*i+z for i in range(1, m))
                prefixes.update(w+u for w in basis)
                return True
        raise Stop("repeat")

    trial = learn(ask, 5, limits, repair=refine if enabled else None)
    for item in records:
        if item["power"] is not None:
            next_rank = next((h["rank"] for h in trial["history"] if h["rank"] > item["rank"]), None)
            if next_rank is None and trial.get("limit") != "rank":
                raise ArithmeticError("a completed repair did not increase rank")
            item["next_rank"] = next_rank
    return {"trial": trial, "repairs": records}

"""Frozen M48 learning policy. The only data interface is ask(word)."""
from fractions import Fraction
from hashlib import sha256

from .dependence import diagnose, fraction
from .evidence import canonical
from .predictive import Stop, learn


def attempt(ask, limits, budget, active):
    samples, repairs = [], []

    def fresh(word):
        value = tuple(ask(word))
        samples.append((word, value))
        return value

    def refine(basis, probes, answers, query, prefixes, suffixes, scale):
        evidence = diagnose(basis, probes, answers, scale)
        if evidence is None:
            return False
        repairs.append(evidence)
        u, z, j = evidence["u"], evidence["suffix"], evidence["bin"]
        for m in range(2, 1+limits["repeat"]):
            value = Fraction()
            for prefix, coefficient in evidence["terms"]:
                row = query(prefix+u*m+z)
                value += Fraction(coefficient*row[j], sum(row))
            evidence["values"].append(fraction(value))
            if value:
                evidence["power"] = m
                suffixes.update(u*i+z for i in range(1, m))
                prefixes.update(w+u for w in basis)
                return True
        raise Stop("repeat")

    trial = learn(fresh, limits["depth"], {**limits, "queries": budget},
                  repair=refine if active else None)
    for record in repairs:
        if record["power"] is not None:
            growth = next((h["rank"] for h in trial["history"] if h["rank"] > record["rank"]), None)
            # A query cap can interrupt even before the first new rank calculation.
            if growth is None and "limit" not in trial:
                raise ArithmeticError("completed repair without rank growth")
            record["next_rank"] = growth
    if (len(samples) != trial["queries"] or len(set(w for w, _ in samples)) != len(samples)
            or sha256(canonical(samples)).hexdigest() != trial["transcript"]):
        raise ArithmeticError("acquisition order or query count")
    return {"trial": trial, "repairs": repairs}, samples

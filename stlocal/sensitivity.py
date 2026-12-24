"""Post-hoc search-order sensitivity, conditioning on the frozen M2 population."""
from fractions import Fraction
from math import comb


def hit_probability(population, hits, draws):
    """Exact chance of seeing at least one hit when sampling words without replacement."""
    if (any(type(n) is not int for n in (population, hits, draws))
            or not 0 <= draws <= population or not 0 <= hits <= population):
        raise ValueError("inconsistent population")
    total = comb(population, draws)
    miss = comb(population - hits, draws)
    return Fraction(total - miss, total)


def within_length(codes, sizes, budget):
    """Keep length order, randomly permute only within equal-length tiers."""
    if (type(budget) is not int or not 0 <= budget <= len(codes)
            or not sizes or any(type(s) is not int or s <= 0 for s in sizes)
            or sum(sizes) != len(codes)):
        raise ValueError("inconsistent tiers or budget")
    start = 0
    for size in sizes:
        hits = codes.count(0, start, start + size)
        if start + size >= budget:
            return hit_probability(size, hits, budget - start)
        if hits:
            return Fraction(1)
        start += size
    raise ValueError("incomplete population")


def sensitivity(search, ic_tasks, raw, depth):
    """Expected coverage follows by linearity. No independence across tasks is needed."""
    full = short = Fraction(0)
    actual = examined = 0
    details = {}
    for name, task in search["catalog"].items():
        n, offset = task["count"], task["offset"]
        budget = min(ic_tasks[name][1], n)
        codes = raw[offset:offset + n]
        hits = codes.count(0)
        if hits != task["compatible"] or len(codes) != n:
            raise ValueError("invalid discovery population")
        base = len(search["inventory"][str(task["width"])]["alphabet"])
        unrestricted = hit_probability(n, hits, budget)
        by_length = within_length(codes, [base ** i for i in range(depth + 1)], budget)
        actual += int(0 in codes[:budget])
        examined += budget
        full += unrestricted
        short += by_length
        details[name] = {"cap": budget, "uniform": round(float(unrestricted), 9),
                         "short_first": round(float(by_length), 9)}
    return {"post_hoc": True, "examined": examined, "fixed_prefix": actual,
            "uniform_expected": round(float(full), 9),
            "short_first_expected": round(float(short), 9),
            "per_task": details}

"""Predeclared closed expressions for M29. No simulator or observer imports."""
from collections import Counter


def cumulative(a, b):
    if type(a) is not int or type(b) is not int or not 0 <= b <= a <= 2*b:
        raise ValueError("expected b <= a <= 2b")
    if not b:
        return Counter()
    counts = Counter({0: b, -1: b})
    for j in range(2, 2*a+1):
        counts[-j] = a-(j-1)//2
    for j in range(1, 2*b):
        counts[j] = b-j//2
    if counts.total() != a*a+b*b+2*b:
        raise ArithmeticError("inconsistent total")
    return counts


def prediction(k, initial, final, prefix=()):
    a = k*(1+int(initial))
    first = cumulative(a, k)
    second = cumulative(a+k*(1+int(final)), 2*k)-first
    first.subtract(prefix)
    if any(n < 0 for n in first.values()):
        raise ValueError("prefix exceeds the initial event cone")
    return +first, second


def half_units(difference, quarter):
    double = 1+(1, 0, -1, 0)[(quarter-difference) % 4]
    return double, 2-double


def law(k, m, setting, quarter):
    initial = bool(m & 1) and setting != "cut_matter"
    a = k*int(initial)
    # Equidistant outer sites differ by one startup tick on the first exposure.
    if setting in ("equal_inner", "cut_clock"):
        a = 0
    elif setting == "equal_outer":
        a += 1
    result = []
    for port, weight in enumerate(half_units(a, quarter)):
        final = initial ^ bool(port and setting != "cut_feedback")
        d = 0 if setting in ("cut_clock", "equal_inner") else k*int(final)
        result.extend(weight*n for n in half_units(d, 0))
    return tuple(result)

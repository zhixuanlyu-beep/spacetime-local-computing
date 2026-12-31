"""M69. Independent fresh record channel and exact coefficient predictions."""
from collections import Counter
from fractions import Fraction

from .evidence import check


def interval(tag):
    a, b, d = tag
    if not (0 <= a <= d and b >= 0 and d >= 1 and a*a+b*b == d*d):
        raise ValueError("a normalized real two-state record is required")
    return a, b, d


def coefficients(tag, steps):
    """Yield n, common denominator, c_n and first two Y moments at phase zero.

    f(z) = sqrt((1-Q z)/(1-Q z^2)), Q=a^2/d^2. Recurrence comes from
    logarithmic differentiation. Scale coefficient j by (4*d^2)^j to
    avoid rounding or repeated rational simplification at late prefixes.
    """
    a, _, d = interval(tag)
    factor, q = 4*d*d, 4*a*a
    den = 1
    p, r, s = 1, 0, 0
    c = first = second = 0
    for n in range(1, steps+1):
        if n > 1 and n % 2:
            j = (n-1)//2
            value = ((2*j-3)*q*p+2*(j-1)*q*factor*r-(2*j-5)*q*q*factor*s)
            next_f, remainder = divmod(value, 2*j)
            if remainder:
                raise ArithmeticError("coefficient normalization")
            p, r, s = next_f, p, r
            den *= factor
            first *= factor
            second *= factor
            c = c*factor-p
        second += den+2*first
        first += c
        yield n, den, c, first, second


def series(tag, length=2048):
    a, _, d = tag
    rows, short = {}, {}
    total = 0
    for n, den, c, first, second in coefficients(tag, length):
        if n <= 32:
            short[n] = den, first, second
        if n > 32 and n & (n-1):
            continue
        if a < d:
            # Exact norm bounds from ||T^2|| <= lambda, including lambda=0.
            limit, delta = d*d-a*a, d-a
            if (abs(first*limit-a*a*den)*delta*d**((n+1)//2) >
                    2*d*a**((n+1)//2)*limit*den):
                raise ArithmeticError("first moment outside the mixing bound")
            if (abs(second*limit-n*(d*d+a*a)*den)*delta**2 >
                    2*d*(d+3*a)*limit*den):
                raise ArithmeticError("second moment outside the mixing bound")
            total += 2
        rows[str(n)] = [hex(v) for v in (den, c, first, second)]
    if a == d:
        limits = None
    else:
        limits = [str(Fraction(a*a, d*d-a*a)), str(Fraction(d*d+a*a, d*d-a*a))]
    return rows, short, {"limits": limits, "bounds": total}


def start(j):
    x, y = ((1, 0), (0, 1), (-1, 0), (0, -1))[j]
    return {(0, 0, 0, 0): (1, 0), (1, 0, 1, 0): (1, 0),
            (0, 0, 1, 0): (x, -y), (1, 0, 0, 0): (x, y)}


def advance(rho, tag):
    """Trace one new record only. This channel is not used on reused cells."""
    p, _, d = interval(tag)
    out = {}
    for (b, x, f, y), (a, t) in rho.items():
        scale = d if b == f else p
        if not scale:
            continue
        a, t = a*scale, t*scale
        for i, k in ((0, 0), (0, 1), (1, 0), (1, 1)):
            key = i, x+b, k, y+f
            u, v = out.get(key, (0, 0))
            out[key] = (u-a, v-t) if i*b ^ k*f else (u+a, v+t)
    return {k: v for k, v in out.items() if v != (0, 0)}


def diagonal(rho, n, norm):
    weights = [[0]*(n+1) for _ in (0, 1)]
    for (b, x, f, y), (a, v) in rho.items():
        if b == f and x == y:
            if a < 0 or v:
                raise ArithmeticError("not a probability")
            weights[b][x] = a
    check(sum(map(sum, weights)), norm)
    return weights


def density_history(tag, j, short, length=32):
    norm, rho, report = 2, start(j), []
    for n in range(1, length+1):
        rho = advance(rho, tag)
        norm *= 2*tag[2]
        counts = diagonal(rho, n, norm)
        mass = [x+y for x, y in zip(*counts, strict=True)]
        mean = sum(v*(n-2*i) for i, v in enumerate(mass))
        second = sum(v*(n-2*i)**2 for i, v in enumerate(mass))
        den, m, s = short[n]
        if mean*den != (1, 0, -1, 0)[j]*m*norm or second*den != s*norm:
            raise ArithmeticError(("coefficient/channel disagreement", tag, j, n))
        report.append({"joint": counts, "norm": norm, "first": mean, "second": second})
    return report


def fresh(tags, phases):
    trials, report, totals = {}, {}, Counter()
    for a, b, d in tags:
        key = f"{a}/{d}"
        tag = a, b, d
        coeff, short, note = series(tag)
        traces = {str(j): density_history(tag, j, short) for j in phases}
        trials[key] = {"series": coeff, "density": traces}
        report[key] = note
        totals.update(cuts=sum(map(len, traces.values())), bounds=note["bounds"], series=len(coeff))
    return trials, {"by_overlap": report, "counts": dict(totals)}

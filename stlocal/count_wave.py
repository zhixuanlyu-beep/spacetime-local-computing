"""M68. Exact one-marker evolution with an independent sharp count pointer.

At a return surface x = n*J0 - y, where y is the actual pointer position.
Each column is (Re B0, Im B0, Re B1, Im B1) before the common denominator.
The phase common to both rails is restored in the separate apparatus check.
"""
from collections import Counter
from math import comb

ZERO = (0, 0, 0, 0)
COS = (1, 0, -1, 0)


def start(j, size=None):
    if size is not None and size < 1:
        raise ValueError("pointer must have at least one state")
    return [(1, 0, COS[j % 4], COS[(j-1) % 4])]+[ZERO]*((size or 1)-1)


def phase(a, b, turns):
    return ((a, b), (-b, a), (-a, -b), (b, -a))[turns % 4]


def step(wave, k=0, delta=1, *, line=False):
    if not wave or delta not in (0, 1):
        raise ValueError("invalid count state")
    out = []
    if line and delta:
        wave = wave+[ZERO]
    for x, (a, b, _, _) in enumerate(wave):
        _, _, c, d = wave[x-delta]
        if k and delta:
            c, d = phase(c, d, -k)
        out.append((a+c, b+d, a-c, b-d))
    return out


def reverse(wave, k=0, delta=1, *, line=False):
    out = []
    for x, (a, b, c, d) in enumerate(wave):
        e, f, g, h = wave[(x+delta) % len(wave)]
        if (a+c | b+d | e-g | f-h) & 1:
            raise ArithmeticError("invalid dyadic inverse")
        p, q = e-g, f-h
        if k and delta:
            p, q = phase(p, q, k)
        out.append(((a+c)//2, (b+d)//2, p//2, q//2))
    if line and delta and (out.pop() != ZERO or not out):
        raise ArithmeticError("inverse escaped the line")
    return out


def densities(wave, scale):
    """The final H has already acted. The D copy is removed reversibly."""
    weights = []
    one = real = imag = 0
    for a, b, c, d in wave:
        p = c*c+d*d
        weights.append(a*a+b*b+p)
        one += p
        real += a*c+b*d
        imag += b*c-a*d
    if sum(weights) != scale or one*(scale-one) < real*real+imag*imag:
        raise ArithmeticError("nonphysical density")
    return weights, [one, real, imag]


def moments(weights, n):
    first = second = 0
    for x, weight in enumerate(weights):
        z = n-2*x
        first += z*weight
        second += z*z*weight
    return first, second


def sign(a, b):
    """Sign of a + b sqrt(2), including a = b = 0."""
    if not a or not b or (a > 0) == (b > 0):
        return 1 if a+b > 0 else -1 if a+b < 0 else 0
    return (1 if a > 0 else -1)*(1 if a*a > 2*b*b else -1)


def bounds(n, scale, m1, m2, j):
    # Test |E[Y]-n A cos| <= sqrt(2) and 0<=E[Y^2]-n^2 A<=2.
    f = n*scale*COS[j]
    a, b = 2*(m1-f), f
    c, d = 2*(m2-n*n*scale), n*n*scale
    return [sign(a, b+2*scale) >= 0 and sign(a, b-2*scale) <= 0,
            sign(c, d) >= 0 and sign(c-4*scale, d) <= 0]


def line_trial(cfg):
    trials, bad, early, meter = {}, [], {}, Counter()
    for j in cfg["phases"]:
        wave = start(j)
        first, second, record = [], [], {}
        coins, early[j] = [], []
        for n in range(1, cfg["length"]+1):
            wave = step(wave, line=True)
            denom = 2 << n
            w, rho = densities(wave, denom)
            m1, m2 = moments(w, n)
            first.append(m1)
            second.append(m2)
            coins.append(rho)
            # y_n is the sum of conditional translations. Compare its
            # mean to the integrated prior rail probabilities, not its law.
            old = 1 if n == 1 else coins[-2][0]
            lag = (n*denom-m1)//2
            previous = 0 if n == 1 else (n-1)*(denom//2)-first[-2]
            if lag != previous+2*old:
                raise ArithmeticError("center sum rule")
            ok = bounds(n, denom, m1, m2, j)
            if not all(ok):
                bad.append([j, n, ok])
            if n <= 64:
                early[j].append((wave, w, rho))
            if n in cfg["records"]:
                record[str(n)] = w
            meter.update(surfaces=1, bounds=2, mean_checks=1)
        for _ in range(cfg["length"]):
            wave = reverse(wave, line=True)
            meter["inverse"] += 1
        if wave != start(j):
            raise ArithmeticError("incomplete line reversal")
        trials[str(j)] = {"Y": first, "Y2": second, "B": coins, "weights": record}
    controls = {}
    for n in cfg["records"]:
        # All four controls use probabilities with denominator 2^(n+1).
        scale = 2 << n
        mixed = [sum(q)//2 for q in zip(*(trials[j]["weights"][str(n)] for j in ("0", "2")),
                                        strict=True)]
        binomial = [2*comb(n, k) for k in range(n+1)]
        fixed = [scale//2]+[0]*(n-1)+[scale//2]
        if moments(binomial, n) != (0, n*scale) or moments(fixed, n) != (0, n*n*scale):
            raise ArithmeticError("endpoint control error")
        if mixed != trials["1"]["weights"][str(n)] or mixed != trials["3"]["weights"][str(n)]:
            raise ArithmeticError("imaginary phase changes the line distribution")
        controls[str(n)] = {"initial_mixture": mixed, "every_visit": binomial,
                            "no_mixing": fixed, "flat": [scale]}
        meter["controls"] += 1
    return {"line": trials, "controls": controls}, early, {"failures": bad, "checks": dict(meter)}


def fold(line, k, size):
    """Coherent image sum. Keep the relative sector phase of each winding."""
    w = [[0]*4 for _ in range(size)]
    for x, (a, b, c, d) in enumerate(line):
        p, q = phase(a, b, -k*x)
        t, u = phase(c, d, -k*x)
        bucket = w[x % size]
        bucket[0] += p
        bucket[1] += q
        bucket[2] += t
        bucket[3] += u
    return [tuple(z) for z in w]


def push_forward(weights, size):
    totals = [0]*size
    for x, v in enumerate(weights):
        totals[x % size] += v
    return totals


def rings(cfg, early):
    totals, records, digest, failures = Counter(), {}, {}, []
    for size in cfg["sizes"]:
        tally, rows = Counter(), {}
        for j in cfg["phases"]:
            for k in cfg["sectors"]:
                wave = start(j, size)
                path = []
                for n, (line, weights, base) in enumerate(early[j][:cfg["cuts"]], 1):
                    scale = 2 << n
                    wave = step(wave, k)
                    if wave != fold(line, k, size):
                        raise ArithmeticError("incorrect winding")
                    w, coin = densities(wave, scale)
                    pushed = push_forward(weights, size)
                    if n < size and (w != pushed or coin != base):
                        failures.append([size, j, k, n, "premature_alias"])
                    if n == size:
                        change = 2*(-1)**n*COS[(j-k*n) % 4]
                        if w != pushed or coin[0] != base[0]+change:
                            failures.append([size, j, k, n, "first_alias"])
                        tally.update(first=1, hidden_diagonal=int(coin[0] == base[0]),
                                     changed_B=int(coin != base))
                    if k:
                        other = rows[f"{j}/0"][n-1]
                        seen = w != other["x"] or coin != other["B"]
                        if seen and (n < size or size % 4 == 0):
                            failures.append([size, j, k, n, "sector_visible"])
                        tally["sector_changes"] += int(seen)
                    # Report the actual center position as well as the moving
                    # origin. J0=8 on the primary matched layout.
                    y = [w[(8*n-t) % size] for t in range(size)]
                    path.append({"x": w, "y": y, "B": coin, "wrap": w != pushed,
                                 "next_center": 8*scale-coin[0]})
                    tally.update(surfaces=1, incorrect_probability_sum=int(w != pushed))
                for _ in path:
                    wave = reverse(wave, k)
                    tally["inverse"] += 1
                if wave != start(j, size):
                    raise ArithmeticError("pointer inverse failed")
                rows[f"{j}/{k}"] = path
        records[str(size)], digest[str(size)] = rows, dict(tally)
        totals.update(tally)
    return records, {"totals": dict(totals), "by_size": digest, "failures": failures}

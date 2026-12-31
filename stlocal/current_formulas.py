"""M68 supplementary proofs. No import of the simulator or its recurrence."""
from fractions import Fraction
from functools import lru_cache
from math import comb

REAL = (1, 0, -1, 0)


def coefficient(d):
    """Coefficient of t^d in 1/sqrt(1+t^2)."""
    if d % 2:
        return Fraction(0)
    j = d//2
    return Fraction((-1)**j*comb(d, j), 1 << d)


def exact_moments(steps):
    """Exact Y moments for j=0, followed by Bloch factors for any j."""
    c = Fraction(1)
    first = second = Fraction(0)
    for n in range(1, steps+1):
        c -= coefficient(n-1)
        second += 1+2*first
        first += c
        twice_T = coefficient(n)-coefficient(n-1)
        yield first, second, c, 1+twice_T-2*c, c-coefficient(n)


def audit_moments(data, length):
    count = 0
    for n, (first, second, bx, by, bz) in enumerate(exact_moments(length), 1):
        for j in range(4):
            row = data[str(j)]
            cos, sin = REAL[j], REAL[j-1]
            z, x, y = row["B"][n-1]
            total = 2 << n
            derived = (first*cos, second, bx*cos, by*sin, bz*cos)
            actual = (row["Y"][n-1], row["Y2"][n-1], 2*x, -2*y, total-2*z)
            if any(value*total != target for value, target in zip(derived, actual, strict=True)):
                raise ArithmeticError(("coefficient", n, j, derived, actual))
            count += 1
    return count


@lru_cache(maxsize=1050)
def runs(n):
    """Positive compositions into p runs, indexed by p, with a zero guard."""
    if n == 0:
        return [1, 0]
    result = [0, 1]
    for j in range(1, n):
        result.append(result[-1]*(n-j)//j)
    return result+[0]


def classes(n, x):
    """Signed word sums by initial and last occupied symbol: 00, 01=10, 11."""
    ones, zeros = runs(x), runs(n-x)
    up = equal = down = 0
    for p in range(min(x, n-x+1)+1):
        a = ones[p] if (x-p) % 2 == 0 else -ones[p]
        if p+1 < len(zeros):
            up += a*zeros[p+1]
        equal += a*zeros[p]
        if p:
            down += a*zeros[p-1]
    return up, equal, down


def paths(catalogue, j, k=0, modulus=None):
    """Keep the two choices of final outgoing rail, sum all indistinguishable words."""
    size = modulus or len(catalogue)
    out = [[0]*4 for _ in range(size)]
    for x, (first, middle, last) in enumerate(catalogue):
        p = -k*x % 4
        q = (p+j) % 4
        value = out[x % size]
        for b in range(2):
            s = 1-2*b
            a, c = first+s*middle, middle+s*last
            value[2*b] += REAL[p]*a+REAL[q]*c
            value[2*b+1] += REAL[p-1]*a+REAL[q-1]*c
    return out


def read(path):
    weights = [sum(t*t for t in q) for q in path]
    z = x = y = 0
    for a, b, c, d in path:
        z += c*c+d*d
        x += a*c+b*d
        y += b*c-a*d
    return weights, [z, x, y]


def verify_counts(data):
    lines = rings = 0
    try:
        for n in sorted(set(range(1, 65)) | set(map(int, data["line"]["0"]["weights"]))):
            table = [classes(n, x) for x in range(n+1)]
            for j in range(4):
                row = data["line"][str(j)]
                weights, matter = read(paths(table, j))
                if str(n) in row["weights"]:
                    if weights != row["weights"][str(n)] or matter != row["B"][n-1]:
                        raise ArithmeticError(("incorrect line path sum", j, n))
                    lines += 1
                if n > 64:
                    continue
                for width, experiments in data["cyclic"].items():
                    N = int(width)
                    for k in range(4):
                        stored = experiments[f"{j}/{k}"][n-1]
                        w, coin = read(paths(table, j, k, N))
                        if (stored["x"] != w or stored["B"] != coin or
                                any(stored["y"][(8*n-x) % N] != p for x, p in enumerate(w))):
                            raise ArithmeticError(("winding", n, j, k, N))
                        rings += 1
    finally:
        runs.cache_clear()
    return lines, rings


def averages(size):
    """Closed form of the two components of the finite average."""
    if size < 1:
        raise ValueError("positive pointer size required")
    a, b = 1, 0
    for _ in range(size):
        a, b = 3*a+4*b, 2*a+3*b
    if a*a-2*b*b != 1:
        raise ArithmeticError("quadratic normalization")
    h = (-1)**size
    result = []
    for k in range(4):
        phase = (k*size) % 4
        denom = a-h*REAL[phase]
        result.append([Fraction(denom-b, denom), Fraction(-h*REAL[phase-1], denom)])
    return result


def masses(size, j, k, length):
    """Direct evolution in the actual y coordinate, including common phase."""
    q = {(0, 0): (1, 0), (0, 1): (REAL[j], REAL[j-1])}
    for _ in range(length):
        result = {}
        for (y, b), (x, v) in q.items():
            n = 8-b
            t = (k*n) % 4
            p = x*REAL[t]-v*REAL[t-1]
            s = x*REAL[t-1]+v*REAL[t]
            for out in (0, 1):
                key = (y+n) % size, out
                a, c = result.get(key, (0, 0))
                sign = 1-2*b*out
                result[key] = a+sign*p, c+sign*s
        q = {key: value for key, value in result.items() if value != (0, 0)}
        yield sum(x*x+y*y for (_, b), (x, y) in q.items() if b)


def prefixes(one_counts, limit):
    total = Fraction(0)
    old = Fraction(0)  # initial particle has equal weights
    checks = 0
    for n, one in enumerate(one_counts, 1):
        total += old
        error = total-n*limit
        if error*error > 2:
            raise ArithmeticError(("average bound", n, limit))
        old = 1-Fraction(one, 1 << n)
        checks += 1
    return [checks, total.numerator, total.denominator, old.numerator, old.denominator]

"""M70. Complete label acquisition, blind finite prefixes and rank probabilities."""
from collections import Counter
from fractions import Fraction
from functools import lru_cache
from random import Random

from .sign_material import PARITIES, value

OPTIONS = (0,)+PARITIES
GOOD = {m: sum(1 << (2*x+value(m, x)) for x in range(16)) for m in OPTIONS}


def signatures(pairs):
    received = 0
    for w in pairs:
        received |= 1 << w
    return received


def fits(pairs):
    """A complete check, no access to hidden words, locations or actual amplitudes."""
    return [m for m in PARITIES if all([value(m, w//2) == w % 2 for w in pairs])]


@lru_cache(maxsize=8192)
def choose(seen):
    for m in OPTIONS:
        if seen & ~GOOD[m] == 0:
            return m
    return None


def draw(seed, pairs):
    """Here the calibrator receives only independent pairs and the promised size."""
    rng = Random(seed)
    seen, log = set(), []
    while len(seen) < len(pairs):
        pair = rng.choice(pairs)
        log.append(pair)
        seen.add(pair)
    return sorted(seen), log


def passive(cfg, seed, pairs):
    sampling = cfg["calibration"]
    steps = sampling["shots"]
    p = Random(seed+10000000)
    full = signatures(pairs)
    ambiguous = choose(full) is None
    groups = {str(j): Counter() for j in steps}
    first = {}
    for _ in range(sampling["blocks"]):
        seen, prefix = 0, []
        for k in range(1, max(steps)+1):
            w = p.choice(pairs)
            prefix.append(w)
            seen |= 1 << w
            if k not in steps:
                continue
            group = groups[str(k)]
            proposal = choose(seen)
            if proposal is None:
                if not ambiguous:
                    raise ArithmeticError("refused a deterministic linear map")
                group["refuse"] += 1
            elif full & ~GOOD[proposal]:
                key = "false_accept" if ambiguous else "wrong_extension"
                group[key] += 1
                first.setdefault(f"{k}/{key}", [prefix.copy(), proposal])
            else:
                group["correct"] += 1
    return {k: dict(v) for k, v in groups.items()}, first


def rank_law(r, k):
    """Counts of k-tuples of addresses by span dimension and ambiguous pass rate."""
    rows = [1]+[0]*r
    for _ in range(k):
        nxt = [0]*(r+1)
        for d, total in enumerate(rows):
            nxt[d] += total*(1 << d)
            if d < r:
                nxt[d+1] += total*((1 << r)-(1 << d))
        rows = nxt
    if sum(rows) != 1 << (r*k):
        raise ArithmeticError("incorrect rank distribution")
    num = sum(w << d for d, w in enumerate(rows))
    rate = Fraction(num, 1 << ((r+1)*k))
    if rate > Fraction(1 << r, 1 << k):
        raise ArithmeticError("rank bound")
    return {"counts": rows, "pass": [rate.numerator, rate.denominator]}


def calibrate(cfg, n, mask, pairs):
    seed = 70000000+100000*n+mask
    transcript, shots = draw(seed, pairs)
    size = len(pairs)
    if transcript != pairs or size & (size-1):
        raise ArithmeticError("false support size")
    expected = sum(Fraction(size, j) for j in range(1, size+1))
    observed, first = passive(cfg, seed, pairs)
    ms = fits(transcript)
    if (not ms) != (1 in pairs) or 1 not in pairs and not any(w & 1 for w in pairs):
        raise ArithmeticError("invalid calibration model")
    return {"shots": shots, "expected": [expected.numerator, expected.denominator],
            "masks": ms, "passive": observed, "example": first}

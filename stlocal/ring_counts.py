"""M30 analytic counts for the exterior arc. No graph simulator imports."""
from collections import Counter
from functools import lru_cache


@lru_cache(maxsize=64)
def points(radius):
    if type(radius) is not int or radius < 3:
        raise ValueError("need a ring of at least seven black sites")
    return (*range(1, radius+1), *range(-radius, -1))


def bits(radius, word):
    length = len(points(radius))-1
    if type(word) is not int or not 0 <= word < 1 << length:
        raise ValueError("exterior mask does not fit")
    return tuple((word >> i) & 1 for i in range(length))


def envelope(radius, word, b, h, *, additive=False):
    """Componentwise least visits, or the deliberately unmerged control."""
    if type(b) is not int or type(h) is not int or not 0 <= h <= b:
        raise ValueError("invalid cumulative returns")
    negative = bits(radius, word)
    remaining, preceding = sum(negative), 0
    if h > remaining:
        return None
    result = Counter({0: b, -1: b})
    for j, site in enumerate(points(radius)):
        left = max(0, b-preceding)
        right = max(0, b+h-remaining)
        result[site] = left+right if additive else max(left, right)
        if j < len(negative):
            preceding += 1-negative[j]
            remaining -= negative[j]
    return +result


def final_mask(radius, word, counts):
    path = points(radius)
    value = 0
    for j, negative in enumerate(bits(radius, word)):
        digit = negative+counts[path[j]]-counts[path[j+1]]
        if digit not in (0, 1):
            raise ValueError("violated an edge alternation")
        value |= digit << j
    return value


def first_unavailable(word, activity):
    remaining = word.bit_count()
    for j, active in enumerate(activity, 1):
        remaining -= int(active)
        if remaining < 0:
            return j
    return None

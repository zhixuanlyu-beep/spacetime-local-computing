"""Finite name algebra and dyadic gray-chain payloads for the section 6 experiment."""
from dataclasses import dataclass
from functools import lru_cache
from itertools import product


class Conflict(ValueError):
    """Two vertices use overlapping fragments of a position."""


class Capacity(ValueError):
    """The chosen graph encoding cannot store a required gray chain."""


@dataclass(frozen=True)
class Atom:
    root: int
    path: str = ""
    tag: int = 0

    def __post_init__(self):
        if (type(self.root) is not int or self.root < 0 or type(self.tag) is not int
                or not isinstance(self.path, str) or set(self.path) - set("lr")):
            raise ValueError("not a name atom")


@dataclass(frozen=True)
class Pair:
    left: "Atom | Pair"
    right: "Atom | Pair"


def child(u, side):
    if side not in ("l", "r"):
        raise ValueError("expected l or r")
    if isinstance(u, Pair):
        return u.left if side == "l" else u.right
    return Atom(u.root, u.path + side, u.tag)


def join(u, v):
    if isinstance(u, Atom) and isinstance(v, Atom):
        if (u.root == v.root and u.tag == v.tag and u.path.endswith("l")
                and v.path == u.path[:-1] + "r"):
            return Atom(u.root, u.path[:-1], u.tag)
    return Pair(u, v)


@lru_cache(maxsize=8192)
def shift(u, t):
    if isinstance(u, Atom):
        return Atom(u.root, u.path, u.tag + t)
    return join(shift(u.left, t), shift(u.right, t))


def rename(u):
    """A nontrivial test homomorphism including nonuniform time shifts."""
    if isinstance(u, Pair):
        return join(rename(u.left), rename(u.right))
    return Atom(u.root ^ 31, ("r" if u.root % 2 else "l") + u.path, u.tag + u.root % 5 - 2)


def leaves(u):
    if isinstance(u, Atom):
        yield u.root, u.path
    else:
        yield from leaves(u.left)
        yield from leaves(u.right)


def distinct(names):
    fragments = sorted(part for name in names for part in leaves(name))
    for (a, p), (b, q) in zip(fragments, fragments[1:]):
        if a == b and q.startswith(p):
            raise Conflict("overlapping position fragments")


@lru_cache(maxsize=4096)
def redistribute(names, count, delta):
    """A local bijection between two nonempty ordered lists of live names."""
    if not names or count < 1:
        raise ValueError("no vertex to hold the name")
    bundle = names[-1]
    for name in reversed(names[:-1]):
        bundle = join(name, bundle)
    result = []
    for _ in range(count - 1):
        result.append(shift(child(bundle, "l"), delta))
        bundle = child(bundle, "r")
    return tuple(result) + (shift(bundle, delta),)


# Entries are bitfields, l=2 and r=1. The omitted endpoints are black vertices.
def canonical_chain(bits):
    length = len(bits) + 1
    if length & (length - 1) or any(type(x) is not int or not 0 <= x < 4 for x in bits):
        raise ValueError("invalid gray grid")
    while bits and not any(bits[::2]):
        bits = bits[1::2]
    return bits


def payloads(limit):
    size = 1
    while size <= limit:
        for bits in product(range(4), repeat=size - 1):
            if canonical_chain(bits) == bits:
                yield bits
        size *= 2


def stretch(bits, edges):
    scale, remainder = divmod(edges, len(bits) + 1)
    if remainder or not scale:
        raise ValueError("incompatible dyadic scale")
    result = [0] * (edges - 1)
    result[scale - 1::scale] = bits
    return tuple(result)


@lru_cache(maxsize=32768)
def merge(a, midpoint, b):
    edges = 1 + max(len(a), len(b))
    return canonical_chain(stretch(a, edges) + (midpoint,) + stretch(b, edges))


@lru_cache(maxsize=8192)
def cut(bits):
    if not bits:
        return (), 0, ()
    middle = len(bits) // 2
    return canonical_chain(bits[:middle]), bits[middle], canonical_chain(bits[middle + 1:])


def cross(a, sigma, b, c, limit):
    """Transfer two fast intervals into one slow interval and vice versa."""
    merged = merge(a, sigma, b)
    left, new_sigma, right = cut(c)
    if 1 + max(len(merged), len(left), len(right)) > limit:
        raise Capacity("gray edge budget exceeded")
    return left, new_sigma, right, merged

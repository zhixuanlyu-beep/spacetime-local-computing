"""Post-hoc, table-free decoder for the particular M23 prefix ordering.

A side of 2m external sites gives a Dyck path of length 2m+2. Left codes read
it forwards. Right codes read it backwards with the last two steps implicit.
This module does not use the arm enumeration or any archived observations.
"""
from math import comb

from .cut_memory import Pattern, Window

FULL = Window(2, "full")
LENGTHS = 14, 6


def completions(remaining, height):
    """Reflection principle for non-negative walks from height to zero."""
    if not 0 <= height <= remaining or (remaining-height) % 2:
        return 0
    up = (remaining-height)//2
    return comb(remaining, up) - (comb(remaining, up-1) if up else 0)


def walk(width, value, *, right=False, decode=False):
    """Convert between the lexicographic rank and actual signed-edge bits."""
    size = completions(width+2, 0)
    if type(value) is not int or not 0 <= value < (size if decode else 1 << width):
        raise Pattern("unused rank or malformed word")
    code, ordinal = (0, value) if decode else (value, 0)
    heights = (0, 2) if right else (0,)
    for i in reversed(range(width)):
        remaining = i if right else i+2
        skip = sum(completions(remaining, h-1) for h in heights)
        high = ordinal >= skip if decode else bool(code >> i & 1)
        if high:
            if decode:
                ordinal -= skip
                code |= 1 << i
            else:
                ordinal += skip
        change = 1 if high else -1
        heights = tuple(h+change for h in heights if h+change >= 0)
    if sum(completions(0 if right else 2, h) for h in heights) != 1:
        raise Pattern("arrows outside the Dyck family")
    return code if decode else ordinal


class Ballot:
    """Same code as M23 Ranked. Only the two lengths and the signs are needed."""
    k = 2
    left, right = LENGTHS
    columns = completions(right+2, 0)
    size = completions(left+2, 0)*columns
    width = (size-1).bit_length()
    fit = staticmethod(FULL.fit)
    next_site = staticmethod(FULL.next_site)

    @classmethod
    def validate(cls, register):
        if type(register) is not int or not 0 <= register < cls.size:
            raise Pattern("unused rank")

    @classmethod
    def expand(cls, register):
        cls.validate(register)
        a, b = divmod(register, cls.columns)
        return walk(cls.left, a, decode=True) | (walk(cls.right, b, right=True, decode=True) << cls.left)

    @classmethod
    def encode(cls, world, register=0):
        if type(register) is not int or not 0 <= register < (1 << cls.width):
            raise ValueError("bad register width")
        hi, lo = divmod(FULL.encode(world), 1 << cls.left)
        return register ^ (walk(cls.left, lo)*cls.columns+walk(cls.right, hi, right=True))

    @classmethod
    def balances(cls, world, register, central, active, right_first):
        return FULL.balances(world, cls.expand(register), central, active, right_first)

    @classmethod
    def prepare(cls, seed, register):
        """For demonstrations only. Reconstruct a preparation, never used by the inverse."""
        word = cls.expand(register)
        needed = {}
        for side in (range(-3, -17, -1), range(2, 8)):
            count = 0
            for x in side:
                i = x if x < 0 else x-1
                difference = (seed.ring.black[i]-FULL.sign(i, word))//2
                count += difference if x < 0 else -difference
                if count < 0:
                    raise Pattern("incompatible template")
                if count:
                    needed[x] = count
        events = []
        world = seed
        while needed:
            for x in needed:
                if world.enabled(x):
                    world = world.fire(x)
                    events.append(x)
                    needed[x] -= 1
                    if not needed[x]:
                        del needed[x]
                    break
            else:
                raise Pattern("prefix could not be prepared")
        if cls.encode(world) != register:
            raise Pattern("incorrectly reconstructed prefix")
        return tuple(events)

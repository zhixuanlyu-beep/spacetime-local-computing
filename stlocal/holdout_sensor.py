"""M48 terminal instruments in the clock-position basis. No reference graph."""
from functools import lru_cache
from itertools import product
from math import gcd

from .chamber_field import Setting, apply, joint, norm, operator
from .chamber_law import instructions

CHALLENGE = "rational/p"


def configurations(cfg):
    for clock, phases, marker in product(cfg["clocks"], cfg["phases"], cfg["markers"]):
        yield f"{clock}/{phases}/{marker}"


def normalized(values, view):
    if view == "joint":
        out = values
    elif view in ("p", "g", "parity"):
        wire = {"p": 1, "g": 2, "parity": 3}[view]
        yes = sum(n for i, n in enumerate(values) if (i & wire).bit_count() % 2)
        out = sum(values)-yes, yes
    else:
        raise ValueError("unknown port")
    d = gcd(*out)
    if not d or min(out) < 0:
        raise ArithmeticError("invalid probability")
    return tuple(x//d for x in out)


def apparatus(name, cfg):
    clock, phases, marker = name.split("/")
    initial = {4*j: tuple(z) for j, z in enumerate(cfg["clocks"][clock]) if any(z)}
    routes = (instructions(0), instructions(1))
    matrices = [operator(routes, Setting(int(q), marker), u) for u, q in enumerate(phases)]

    @lru_cache(maxsize=65536)
    def arrive(w):
        if not w:
            return initial
        return apply(matrices[int(w[-1])], arrive(w[:-1]))

    def observe(w, view):
        field = arrive(w)
        if norm(field) != norm(initial)*4**len(w):
            raise ArithmeticError("endpoint norm")
        return normalized(joint(field), view)
    return observe, arrive.cache_clear


def challenge():
    """Apply H, numerator of the selected phase, H, without square roots."""
    @lru_cache(maxsize=65536)
    def at(word):
        if not word:
            return 1, 0, 0, 0
        a, b, c, d = at(word[:-1])
        x, y, u, v = a+c, b+d, a-c, b-d
        if word[-1] == "0":
            x, y, u, v = 5*x, 5*y, 3*u-4*v, 4*u+3*v
        elif word[-1] == "1":
            u, v = -v, u
        else:
            raise ValueError("binary word required")
        return x+u, y+v, x-u, y-v

    def observe(word, view):
        if view != "p":
            raise ValueError("challenge exposes only p")
        a, b, c, d = at(word)
        return normalized((a*a+b*b, c*c+d*d), "p")
    return observe, at.cache_clear

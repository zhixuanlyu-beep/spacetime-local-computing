"""M55 design-time model. Only the initial material columns are propagated.

The material sweep is reduced to its two occupied edges plus a spectator.
No graph primitives or target replies are used to design the decision trees.
"""
from fractions import Fraction
from functools import lru_cache
from itertools import product

from .chamber_field import Setting, accumulate, predicted, prepare
from .record_station import D, effect, readings


def candidates(device):
    return [f"{kind}/{phase}/{tag}" for kind, phase, tag in
            product(device["types"], device["angles"], device["marker"])]


def catalogue(cfg):
    return [f"{socket}:{word}" for n in range(1, cfg["horizon"]+1)
            for socket in cfg["launch"]
            for word in ["0"*n] + ["0"*(n-j)+"1"+"0"*(j-1) for j in range(1, n+1)]]


def sweep(packet, kick):
    """The first SWAP sends position 0 to 1, then positions 1,2 scatter."""
    out = {}
    for pos, field in packet.items():
        x = (1, 0, 2)[pos]
        for v, (a, b) in field.items():
            if kick and x == 2:
                a, b = -b, a
            if x == 0:
                accumulate(out.setdefault(0, {}), v, 2*a, 2*b)
            else:
                for y in (1, 2):
                    s = 1 if x == y else -1
                    accumulate(out.setdefault(y, {}), v ^ (D if y == 1 else 0), a-s*b, b+s*a)
    return {p: f for p, f in out.items() if f}


def chamber(packet, matrices):
    out = {}
    for pos, field in packet.items():
        new = {}
        for v, (a, b) in field.items():
            for k, x, y in matrices[int(pos == 2)][v & 31]:
                accumulate(new, (v & D) | k, a*x-b*y, b*x+a*y)
        if new:
            out[pos] = new
    return out


def model(kind, words):
    cut, clock, q = kind.split("/")
    setting = Setting(int(q), cut="none" if cut == "base" else cut)
    operations = [predicted(setting, u) for u in (0, 1)]
    start = [{i: prepare(clock)} for i in (0, 2)]
    root = len(prepare(clock))
    states = {"": (start, root)}
    answers = {}
    for word in sorted(words, key=lambda w: (len(w), w)):
        old, scale = states[word[:-1]]
        updated = [sweep(p, word[-1] == "1") for p in old]
        scale *= 4
        answers[word] = readings(effect(*updated, scale))
        if len(word) % 3 == 1:
            updated = [chamber(p, operations) for p in updated]
            scale *= 4
        states[word] = updated, scale
    return answers


@lru_cache(maxsize=16384)
def quantize(value, precision):
    if precision == "exact":
        return value
    if type(precision) is not int or precision < 0:
        raise ValueError("fractional precision must be a nonnegative integer")
    v = Fraction(value)
    if not 0 <= v <= 1:
        raise ValueError("invalid observation probability")
    return str((v.numerator*(2 << precision)+v.denominator)//(2*v.denominator))


def predictions(cfg):
    device = cfg["device"]
    if (device["s"], device["t"], device["word"], device["site"], device["b"]) != (2, 4, 0, 7, 0):
        raise ValueError("model assumes this geometry and initial orientation")
    targets, queries = candidates(device), catalogue(cfg["queries"])
    words = {key.split(":")[1] for key in queries}
    channels = {kind: model(kind, words) for kind in device["types"]}
    table = {}
    for query in queries:
        launch, word = query.split(":")
        row = []
        for key in targets:
            kind, phi, marker = key.rsplit("/", 2)
            values = channels[kind][word]
            # The two sockets are idle spectators. A single unmatched marker
            # suffices to remove the off-diagonal entry of every measured effect.
            value = values["pure"][int(phi)] if marker == launch else values["mixed"]
            row.append(str(Fraction(*value)))
        table[query] = row
    return targets, queries, table

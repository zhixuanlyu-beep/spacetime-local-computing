"""Certify M39's real gate lists against the orbit of mode state numbers."""
from collections import Counter
from fractions import Fraction
from functools import lru_cache
from hashlib import sha256
from math import lcm

import numpy as np

from .evidence import canonical
from .observer_checks import propagate
from .observer_circuit import encode
from .readout_machine import minimize


@lru_cache(maxsize=4096)
def mean(bins):
    values = tuple(sum(Fraction(v, sum(group)*4)
                       for v, group in zip(column, bins, strict=True))
                   for column in zip(*bins, strict=True))
    if sum(values) != 1:
        raise ValueError("mode mixture not normalized")
    scale = lcm(*(v.denominator for v in values))
    return tuple(int(v*scale) for v in values)


def orbit(tables, limit):
    if len(tables) != 4 or limit < 1:
        raise ValueError("four modes required")
    start = (0,)*4
    ids, states, rows = {start: 0}, [start], []
    for state in states:
        parts = [t[i] for t, i in zip(tables, state, strict=True)]
        outputs = mean(tuple(tuple(r[0]) for r in parts))
        nxt = []
        for col in (1, 2):
            following = tuple(r[col] for r in parts)
            if following not in ids:
                if len(states) == limit:
                    raise OverflowError("tuple limit reached")
                ids[following] = len(states)
                states.append(following)
            nxt.append(ids[following])
        rows.append((outputs, *nxt))
    if any(len({r[u] for r in rows}) != len(states) for u in (1, 2)):
        raise ValueError("nonpermutation in product")
    return states, rows, minimize(rows)


def planes(words, width):
    words = np.asarray(words, dtype=np.uint64)
    if width > 63 or words.ndim != 1 or np.any(words >= 1 << width):
        raise ValueError("bad column width")
    return tuple(int.from_bytes(np.packbits((words >> i) & 1, bitorder="little"), "little")
                 for i in range(width))


def columns(device, states, graph):
    """Both inputs, first all zero drives then all ones. Public starts at zero."""
    layout = device.lanes
    n = len(states)
    if n != len(graph):
        raise ValueError("incomplete product")
    states = np.asarray(states, dtype=np.uint64)
    target = np.array([r[u] for u in (1, 2) for r in graph], dtype=np.int64)
    mixed = np.array([encode(row[0], layout.den) for row in graph], dtype=np.uint64)
    mode_words = [np.array([encode(r[0], layout.mode_den) for r in t], dtype=np.uint64)
                  for t in device.tables]
    data = [((1 << n)-1) << n]+[0]*layout.scratch
    for i, location in enumerate(layout.states):
        data.extend(planes(states[:, i], len(location)))
    for i, location in enumerate(layout.caches):
        if location:
            data.extend(planes(mode_words[i][states[:, i]], len(location)))
    src = [*data[:1+layout.scratch], *(x | x << n for x in data[1+layout.scratch:]),
           *([0]*len(layout.public))]
    dst = data[:1+layout.scratch]
    for i, location in enumerate(layout.states):
        dst.extend(planes(states[target, i], len(location)))
    for i, location in enumerate(layout.caches):
        if location:
            dst.extend(planes(mode_words[i][states[target, i]], len(location)))
    dst.extend(planes(np.tile(mixed, 2) ^ mixed[target], len(layout.public)))
    if len(src) != layout.width or len(dst) != layout.width:
        raise ArithmeticError("incomplete bit columns")
    return tuple(src), tuple(dst)


def certify_bundle(device, roles, states, graph):
    p, lanes = device.program, device.lanes
    if (tuple(roles[g.kind] for g in p.gates) != p.witnesses or p.width != lanes.width
            or p.scratch != lanes.scratch):
        raise ValueError("unbound program")
    for g in p.gates:
        if g.ports[-1] == 0 or any(x >= lanes.public[0] for x in g.ports[:-1]):
            raise ValueError("drive changed or public register read")
    net = p.net()
    source, goal = columns(device, states, graph)
    traces = []
    # Scheduling depends only on cursors. Perform scalar dirty round trips
    # on real cuts and use their orders on every reachable state/drive pair.
    dirty = 0
    for policy, other in (("fifo", "lifo"), ("lifo", "fifo")):
        reference = None
        for u, row in enumerate((states[0], states[-1])):
            pad = (1 << len(lanes.public))-1-u
            start = net.load(device.frame(row, u, pad))
            end = net.run(start, policy, outputs=p.outputs)
            if end.final.bits != device.after(row, u, pad):
                raise ValueError("dirty input")
            back = net.run(end.final, other, backward=True)
            if back.final != start:
                raise ValueError("did not restore the input")
            dirty += 1
            pair = end.order, back.order
            if reference is not None and pair != reference:
                raise ValueError("data-dependent order")
            reference = pair
        forward, backward = reference
        actual = propagate(p.gates, forward, source, 2*len(states))
        if actual != goal or propagate(p.gates, backward, actual, 2*len(states)) != source:
            raise ValueError("joint orbit failed")
        traces.append({"scheduler": policy, "schedule_hash": sha256(canonical(reference)).hexdigest(),
                       "other_inverse": backward != forward[::-1]})
    initial = device.frame(states[0], 0, device.public_word(states[0]))
    return {"rows_per_order": 2*len(states), "dirty_round_trips": dirty, "traces": traces,
            "wires": p.width, "temporary": p.scratch, "state": sum(map(len, lanes.states)),
            "cache": sum(map(len, lanes.caches)), "accumulator": len(lanes.public),
            "preparation_x": sum(initial), "gates": len(p.gates),
            "contacts": p.width+sum(net.ends), "cursor_bits": sum((n+1).bit_length() for n in net.ends),
            "depth": net.depth, "types": dict(Counter(g.kind for g in p.gates)),
            "breakdown": device.bill}

"""Finite memory, visibility and information remaining outside the observer."""
from collections import Counter
from dataclasses import asdict
from functools import lru_cache
from itertools import product
from math import cos, hypot, pi, sin, sqrt

import numpy as np

from .edition import spec
from .evidence import canonical, check
from .interference import PHASES, evolve, observe, prepare
from .observer import (LINKS, PORTS, SHAPE, SLOTS, authorize, distinguish,
                       execute, reduced, support)


def near(a, b, tol):
    if not np.allclose(a, b, atol=tol, rtol=0):
        raise ValueError(f"observer disagreement: {a} vs {b}")


def rounded(x):
    return round(float(x), 11) + 0.


def source(clock):
    name, a, b = clock
    signal = evolve(prepare(name), "A"*a + "B"*b)
    initial = np.zeros(SHAPE, dtype=complex)
    initial[:, :, 0, :] = signal
    return initial, observe(signal)


def measure(state, tol):
    """Tomography outside the controller. No result is routed back into a gate."""
    near([np.vdot(branch, branch) for branch in state], [.5, .5], tol)
    path = reduced(state, (0,))
    probabilities = [np.linalg.norm((state[0] + phase * state[1]) / sqrt(2))**2
                     for phase in PHASES]
    v = hypot(probabilities[0] - probabilities[2], probabilities[1] - probabilities[3])
    near(v, 2 * abs(path[0, 1]), tol)
    distance = {name: distinguish(state, axes) for name, axes in (
        ("clock", (1,)), ("observer", (2,)), ("environment", (3,)),
        ("records", (2, 3)), ("hidden", (1, 2, 3)))}
    near(v*v + distance["hidden"]**2, 1, tol)
    if max(distance.values()) > distance["hidden"] + tol:
        raise ValueError("discarding a subsystem increased trace distance")
    return {"visibility": v, "probabilities": probabilities, "distance": distance,
            "p_one": {PORTS[i]: reduced(state, (i,))[1, 1].real for i in (2, 3)}}


def archive(data):
    return {"visibility": rounded(data["visibility"]),
            "probabilities": list(map(rounded, data["probabilities"])),
            **{key: {k: rounded(d) for k, d in data[key].items()} for key in ("distance", "p_one")}}


def audit_channel(word, theta, tol):
    identity = np.eye(32, dtype=complex)
    base = identity.reshape(*SHAPE, 32)
    out = execute(base, word, theta)
    matrix = out.reshape(32, 32)
    near(matrix.conj().T @ matrix, identity, tol)
    near(matrix @ matrix.conj().T, identity, tol)
    near(execute(out, word, theta, inverse=True), base, tol)
    inputs = {PORTS[q]: support(matrix, q, tol) for q in (2, 3)}
    if any("clock" in sites for sites in inputs.values()):
        raise ValueError("hidden clock accessed")
    return inputs


def oracle(word, theta, initial):
    """Branch inner products from the separate two-record circuit."""
    c, s = cos(theta), sin(theta)
    if word in ("", "WU", "WSSU", "WCCU"):
        factor, m, e = 1., 0., 0.
    elif word in ("W", "WSS", "WCC"):
        factor, m, e = c, s, 0.
    elif word == "WS":
        factor, m, e = c, 0., s
    elif word == "WC":
        factor, m, e = c, s*s, s*s
    elif word == "WCU":
        # After a local undo the environment still has the path tag.
        factor, m, e = c*c, abs(s*c), s*s
    else:
        raise ValueError("unregistered record policy")
    return initial * factor, m, e


def artifacts():
    cfg = spec("M12")
    tol = cfg["tolerance"]
    check({op: [PORTS[i] for i in edge] for op, edge in LINKS.items()}, cfg["links"])
    check(dict(zip(PORTS, SHAPE)), cfg["registers"])

    @lru_cache(maxsize=None)
    def channel(prefix, index):
        a, b = cfg["angles_pi"][index]
        return audit_channel(prefix, pi*a/b, tol)

    @lru_cache(maxsize=None)
    def reading(clock, index, prefix):
        a, b = cfg["angles_pi"][index]
        theta = pi*a/b
        initial, baseline = source(cfg["clocks"][clock])
        state = execute(initial, prefix, theta)
        data = measure(state, tol)
        if not prefix:
            near(data["probabilities"], baseline["probabilities"], tol)
        if prefix in ("WU", "WCCU", "WSSU"):
            near(state, initial, tol)
        v, m, e = oracle(prefix, theta, baseline["visibility"])
        near([data["visibility"], data["distance"]["observer"], data["distance"]["environment"]],
             [v, m, e], tol)
        return archive(data) | {"support": channel(prefix, index)}

    rows, counts, slices = [], Counter(), {}
    for policy, clock, index, capacity in product(
            cfg["policies"], cfg["clocks"], range(len(cfg["angles_pi"])), cfg["capacity"]):
        word = cfg["policies"][policy]
        auth = authorize(word, capacity)
        if auth.rollback() != "ready":
            raise ValueError("availability label did not reverse")
        counts[auth.refusal or "accepted"] += 1
        trace = []
        for end in range(len(auth.completed) + 1):
            prefix = auth.completed[:end]
            label = authorize(prefix, capacity).label
            trace.append({"prefix": prefix, "label": label, "reserved": SLOTS[label],
                          **reading(clock, index, prefix)})
        work = len(auth.completed)
        rows.append({"policy": policy, "clock": clock, "angle_pi": cfg["angles_pi"][index],
                     "capacity": capacity, **asdict(auth), "gates": work, "rollback_gates": work,
                     "trace": trace})
        if capacity == [1, 1] and clock == "equal" and index in (2, 4):
            slices.setdefault(str(cfg["angles_pi"][index]), {})[policy] = trace[-1]
    channels = channel.cache_info().currsize
    return ({"conditions": len(rows), "decisions": dict(counts),
             "distinct_angle_prefixes": channels, "basis_round_trips": 32*channels,
             "amplitude_tolerance": tol, "equal_arm_examples": slices},
            {"M12-observer.json.gz": canonical(rows)})

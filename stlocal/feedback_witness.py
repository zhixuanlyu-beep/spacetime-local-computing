"""M54 direct pure-state replay for a selected record in the archive."""
from .chamber_field import Setting
from .coherent_pulse import weight
from .feedback_run import plans
from .issuer_checks import kind
from .pulse_order import SHARED
from .record_station import D, apply, coherent, fraction, readings


def chance(packet, norm, test):
    return fraction(sum(a*a+b*b for s, f in packet.items()
                        for k, (a, b) in f.items() if test(s, k)), norm)


def direct(ring, schedule, seed, site, clock, q, phase, tag):
    mode = Setting(q)
    start = coherent(ring, seed, clock, phase, tag)
    packet, norm = start, weight(start)
    openings, outputs, closings = [], [], []
    for i, event in enumerate(schedule.events, 1):
        x, _, sel = event
        anchor = [i, list(event)]
        if x == ring.a.fast and sel == SHARED:
            u = chance(packet, norm, lambda s, v: s.material[-1])
            g = chance(packet, norm, lambda s, v: v & 2)
        packet, shift = apply(ring, packet, kind(event), 0, mode, site, True)
        norm <<= shift
        if x == ring.a.fast and sel == SHARED:
            h = chance(packet, norm, lambda s, v: s.chords[0] == 1)
            openings.append({"event": anchor, "u": u, "g_in": g, "chord": h})
        if x == ring.a.center and sel == SHARED:
            closings.append({"event": anchor, "port": chance(packet, norm, lambda s, v: v & 1),
                             "g_out": chance(packet, norm, lambda s, v: v & 2)})
        if x == site:
            left = chance(packet, norm, lambda s, v: s.material[ring.swaps[site]])
            outputs.append({"event": anchor, "left": left,
                            "parity": chance(packet, norm, lambda s, v: v & D)})
    if weight(packet) != norm:
        raise ArithmeticError("direct input norm drift")
    for event in schedule.reverse:
        packet = apply(ring, packet, kind(event), 0, mode, site, True, True)[0]
    if packet != start:
        raise ArithmeticError("phase not recovered")
    return {"open": openings, "close": closings, "detector": outputs}


def replay(ring, seed, site, pairs, prep, cases):
    clock, q = prep.split("/")
    _, (first, _) = plans(ring, seed, pairs)
    recorded = {}
    for name, tag in (("base", False), ("tag", True)):
        for phase in range(4):
            got = direct(ring, first, seed, site, clock, int(q), phase, tag)
            for part, events in got.items():
                reference = cases[name]["detector" if part == "detector" else "pairs"]
                for row, expected in zip(events, reference, strict=True):
                    for k, value in row.items():
                        if k != "event" and readings(expected[k])["pure"][phase] != value:
                            raise ArithmeticError(("phase replay disagrees", part, k, value))
            recorded[f"{name}/{phase}"] = got
    return recorded

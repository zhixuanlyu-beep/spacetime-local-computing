"""M54. Measure actual graph openings and their local causes on an M46 stream."""
from dataclasses import dataclass
from hashlib import sha256
from math import gcd, lcm

from .chamber_field import Setting
from .coherent_pulse import fixed_lane, lane, weight
from .evidence import canonical
from .issuer_checks import front, kind
from .local_issuer import Issuer
from .pulse_order import SHARED, inverse_order, precedence, priority
from .record_effects import I, ZERO, blocks, sample, total
from .record_station import apply, incident


@dataclass(frozen=True)
class FirstPair(Setting):
    """External intervention. The gate has no clock or pair index."""
    pin: int = 0

    def __post_init__(self):
        if self.pin not in (0, 1) or self.cut == "shape":
            raise ValueError("incompatible geometry intervention")


def linear(*terms):
    """Unbounded signed effects, also used for counts above one."""
    d = lcm(*(r[4] for _, r in terms))
    vals = [sum(c*r[i]*(d//r[4]) for c, r in terms) for i in range(4)] + [d]
    common = gcd(*vals)
    return [v//common for v in vals]


def selected(groups, test):
    return total(v for k, v in groups.items() if test(*k))


@dataclass(frozen=True)
class Schedule:
    events: tuple
    frames: tuple
    reverse: tuple

    def summary(self):
        return {"work": len(self.events), "forward": self.events,
                "different_inverse": self.reverse != self.events[::-1],
                "reverse_sha256": sha256(canonical(self.reverse)).hexdigest()}


def plans(ring, seed, pairs):
    if type(pairs) is not int or pairs < 1:
        raise ValueError("positive number of pairs required")
    start = ring.entrance(seed)
    board = Issuer(ring, 0)
    graph = precedence(ring, start, 0, pairs)
    undo = inverse_order(graph, set(graph))
    schedules = []
    for high in (False, True):
        tokens = board.entrance(start)
        events, _ = priority(graph, high)
        reverse, _ = priority(undo, high)
        frames = []
        for back, route in ((False, events), (True, reverse)):
            for event in route:
                pulse = kind(event)
                new = board.move(tokens, pulse, back)
                if new is None or board.move(new, pulse, not back) != tokens:
                    raise ArithmeticError("illegal local permit")
                tokens = new
                if not back:
                    frames.append(tokens)
            if tokens != board.entrance(start):
                raise ArithmeticError("permit imbalance")
        schedules.append(Schedule(tuple(events), tuple(frames), tuple(reverse)))
    return board, schedules


def before_open(columns, scale):
    data = blocks(*columns, scale, lambda s, v: ((v >> 1) & 1, s.material[-1]))
    return {"g_in": selected(data, lambda g, u: g), "u": selected(data, lambda g, u: u),
            "both": selected(data, lambda g, u: g and u)}


def opened(columns, scale, mode, row):
    data = blocks(*columns, scale, lambda s, v: ((v >> 1) & 1, s.chords[0]))
    pin = fixed_lane(mode)
    if any(chord not in (-1, 1) or (chord == 1) != (g if pin is None else pin)
           for g, chord in data):
        raise ArithmeticError("wrong physical chord")
    row["drive"] = selected(data, lambda g, chord: g)
    row["chord"] = selected(data, lambda g, chord: chord == 1)
    expect = row["g_in"]
    if mode.cut != "matter":
        expect = linear((1, expect), (1, row["u"]), (-2, row["both"]))
    if row["drive"] != expect or row["chord"] != (expect if pin is None else (ZERO, I)[pin]):
        raise ArithmeticError("joint material and switch law failed")


def closed(columns, scale, mode, row):
    data = blocks(*columns, scale, lambda s, v: (v & 1, (v >> 1) & 1))
    row["port"] = selected(data, lambda p, g: p)
    row["g_out"] = selected(data, lambda p, g: g)
    disabled = mode.cut in ("feedback", "clock_feedback")
    old = selected(data, lambda p, g: g if disabled else g ^ p)
    if old != row["drive"] or any(s.chords[0] != -1 for col in columns for s in col):
        raise ArithmeticError("earlier control not recoverable on close")


def active(columns, scale, sel, mode, role, row):
    """Count only fired blocks. step has checked their physical directions."""
    def label(s, v):
        if sel != SHARED and lane(v, mode) != sel:
            return "wait"
        if role == "C":
            return "C"
        return "F2" if s.half & 1 else "F1"

    for key, block in blocks(*columns, scale, label).items():
        if key != "wait":
            row[key] = linear((1, row[key]), (1, block))


def validate(pairs, signals):
    if len(signals) != 3*len(pairs):
        raise ArithmeticError("bad station stride")
    prev = ZERO
    for row in pairs:
        if row["g_in"] != prev:
            raise ArithmeticError("lost feedback between visits")
        h = row["chord"]
        if (row["F1"] != linear((1, I), (1, h)) or row["F2"] != linear((2, I), (-1, h))
                or row["C"] != linear((2, I))):
            raise ArithmeticError("incorrect actual event budget")
        prev = row["g_out"]


def run(board, plan, seed, site, clock, q, control, pin=None):
    ring = board.ring
    initial = [incident(ring, seed, clock, a, control == "tag") for a in (0, 1)]
    mode = Setting(q, cut="none" if control in ("base", "tag", "swap") else control)
    ordinary = mode
    if pin is not None:
        mode = FirstPair(q, cut=mode.cut, pin=pin)
    forced_events = {}
    mix = control != "swap"
    columns, scale = initial, weight(initial[0])
    pairs, signals = [], []
    for event, frame in zip(plan.events, plan.frames, strict=True):
        x, _, sel = event
        if mode is not ordinary:
            forced_events[event] = mode
        first = x == ring.a.fast and sel == SHARED
        last = x == ring.a.center and sel == SHARED
        if first:
            row = {"F1": ZERO, "F2": ZERO, "C": ZERO, **before_open(columns, scale)}
            pairs.append(row)
        outputs = [apply(ring, p, (x, sel), 0, mode, site, mix) for p in columns]
        if outputs[0][1] != outputs[1][1]:
            raise ArithmeticError("unequal scaling")
        scale <<= outputs[0][1]
        columns = [p for p, _ in outputs]
        if first or last or x == site:
            for packet in columns:
                front(board, 0, frame, packet, forced=fixed_lane(mode))
                if any(sum(state.material) != 1 for state in packet):
                    raise ArithmeticError("lost charge")
        if first:
            opened(columns, scale, mode, row)
        if last:
            closed(columns, scale, mode, row)
        if x == site:
            signals.append(sample(columns, scale, ring.swaps[x], "xor", 0))
        if x in (ring.a.fast, ring.a.center):
            active(columns, scale, sel, mode, ring.switches[x][1], row)
        if last:
            mode = ordinary
    validate(pairs, signals)
    final = columns
    for event in plan.reverse:
        mode = forced_events.get(event, ordinary)
        columns = [apply(ring, p, kind(event), 0, mode, site, mix, True)[0] for p in columns]
    if columns != initial:
        raise ArithmeticError("failed full reversal")
    return {"pairs": pairs, "detector": signals}, final


def trial(board, schedules, seed, site, clock, q, control, pin=None):
    low, high = (run(board, plan, seed, site, clock, q, control, pin) for plan in schedules)
    if low != high:
        raise ArithmeticError(("scheduling dependence", seed, site, clock, q, control))
    return low[0]

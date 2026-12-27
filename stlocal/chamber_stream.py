"""M43 supplement. Free-running execution when the opening controller is definite.

There is no sampling of an indefinite control. The general coherent experiment
uses a different, aligned two-visit interface. This test applies gates at sites.
"""
from collections import Counter
from hashlib import sha256
from itertools import product

from .chamber_field import Setting, apply, gate, norm, prepare
from .chamber_law import material_law, predicted_trajectory
from .chamber_runs import inputs
from .evidence import canonical, check, parse
from .protocol import ROOT

EXPERIMENT = "b2bb9c24b041962c877727469ea3b30ea08e04c05c4201727ba8d5f2bbe7b4a2"


def protocol():
    raw = (ROOT/"experiments/m43_stream.json").read_bytes()
    check(sha256(raw).hexdigest(), EXPERIMENT)
    return parse(raw)


def definite(field):
    values = {(v >> 1) & 1 for v in field}
    if len(values) != 1:
        raise ValueError("indefinite controller requires the coherent interval interface")
    return values.pop()


def move(ring, state, field, x, mode, b, back=False):
    """The graph reads its own local control, never an anticipated pulse."""
    if mode.marker != "off" or mode.cut != "none":
        raise ValueError("unsupported live stream configuration")
    local = x in ring.switches and ring.switches[x][0] == 0
    h = 0
    if local:
        if back and x == ring.a.center and not state.half & 1 and ring.code(state, 0) == 0:
            # As yet no branch of the prior pair has been reconstructed.
            h = definite(gate(field, "feed", 0, mode, True))
        else:
            h = definite(field)
            if not back:
                sample = ring.sample(state, x)
                if sample is not None:
                    h ^= sample
    nxt = ring.move(state, x, (h, b), back)
    if nxt is None:
        return None
    if not local:
        return nxt, field, None, False
    before, after = (nxt, state) if back else (state, nxt)
    _, slot, role = ring.label(before, x)
    u = ring.sample(before, x)
    actions = {"F": ("F",), "W": ("W",),
               "C": ("X", "q", "H", "feed") if slot else ("X",)}[role]
    if u is not None:
        actions = ("drive", "H", *actions)
    for action in reversed(actions) if back else actions:
        field = gate(field, action, u or 0, mode, back)
    if back and u is not None:
        if any(a % 4 or c % 4 for a, c in field.values()):
            raise ArithmeticError("inexact inverse normalization")
        field = {v: (a//4, c//4) for v, (a, c) in field.items()}
    opening = None if u is None else (u, int(after.chords[0] >= 0))
    return nxt, field, opening, role == "C" and slot == 1


def forward(ring, first, initial, mode, b, pairs, high):
    state, field = first, initial
    counts, events, words, chords, visits = [0]*ring.n, [], [], [], []
    sites = tuple(reversed(range(ring.n))) if high else tuple(range(ring.n))
    for _ in range(20*ring.n*(pairs+1)):
        for x in sites:
            result = move(ring, state, field, x, mode, b)
            if result is None:
                continue
            state, field, opening, closed = result
            counts[x] += 1
            events.append(x)
            if opening is not None:
                words.append(opening[0])
                chords.append(opening[1])
            if closed:
                if len(words) != len(visits)+1 or norm(field) != norm(initial)*4**len(words):
                    raise ArithmeticError("local closing norm")
                visits.append(field)
            break
        else:
            raise ArithmeticError("no live move")
        if len(visits) == pairs:
            return state, field, counts, (events, words, chords, visits)
    raise OverflowError("closing count")


def backward(ring, state, field, mode, b, counts, high):
    """No forward trace or record of the material or chord decisions is an input."""
    sites = tuple(reversed(range(ring.n))) if high else tuple(range(ring.n))
    pending, undo = list(counts), []
    for _ in range(sum(pending)):
        for x in sites:
            if not pending[x]:
                continue
            result = move(ring, state, field, x, mode, b, True)
            if result is not None:
                state, field, _, _ = result
                pending[x] -= 1
                undo.append(x)
                break
        else:
            raise ArithmeticError("no eligible inverse")
    return state, field, undo


def setting(ring, word, load, mode, b, pairs, high, ops):
    law = material_law(ring, ring.entrance(word))
    index = (law["source"]+int(load == "other")) % len(law["permutation"])
    first = ring.entrance(word, tuple(int(i == index) for i in range(ring.board.t-1)))
    initial = prepare("k1")
    state, field, counts, trace = forward(ring, first, initial, mode, b, pairs, high)
    old, restored, undo = backward(ring, state, field, mode, b, counts, not high)
    if old != first or restored != initial:
        raise ArithmeticError("live inverse")
    events, words, chords, visits = trace
    expected, _ = predicted_trajectory(law, first.material, pairs)
    check(words, expected)
    predicted = initial
    for u, link, actual in zip(words, chords, visits, strict=True):
        check(link, definite(predicted) ^ u)
        predicted = apply(ops[u][0], predicted)
        if predicted != actual:
            raise ArithmeticError("unmatched return")
    outside = state.black != first.black or state.chords != first.chords or state.half != 0
    return {"events": len(events), "counts": counts, "drives": words, "chords": chords,
            "changes": sum(a != c for a, c in zip(chords, chords[1:])),
            "outside": outside, "other_inverse": events[::-1] != undo,
            "orders": sha256(canonical([events, undo])).hexdigest(),
            "returns": sha256(canonical(visits)).hexdigest()}


def audit(cfg, operators):
    count = protocol()["pairs"]
    stats, results = Counter(), {}
    for cohort, key, ring, word in inputs(cfg):
        if cohort != "larger":
            continue
        for b, load, q in product((0, 1), ("first", "other"), (1, 3)):
            mode = Setting(q)
            both = [setting(ring, word, load, mode, b, count, high, operators[mode.key])
                    for high in (False, True)]
            results[f"{key}/{b}/{load}/{q}"] = both
            for k in ("chords", "returns", "drives"):
                check(both[0][k], both[1][k])
            stats["different_work"] += int(both[0]["events"] != both[1]["events"])
            for r in both:
                stats.update(runs=1, returns=count, outside=int(r["outside"]),
                             other_inverse=int(r["other_inverse"]), events=r["events"],
                             changed=int(r["changes"] > 0), changes=r["changes"])
    return dict(stats), results

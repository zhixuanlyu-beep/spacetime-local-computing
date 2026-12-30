"""M64 supplement. A complementary quadrature at the 25th physical mixer."""
from collections import Counter, defaultdict

from .access_law import decoder
from .access_vectors import project, step
from .observer_permits import Permits
from .observer_wave import Apparatus, marker, phase
from .readout_backaction import columns
from .readout_gates import apply, plan, tagged
from .readout_search import correct

CHECKPOINTS = (1, 6, 12, 24)


def unpack(raw, r):
    out = {}
    for i, amp in raw.items():
        if i >> (r+2) not in (0, 1) or (i >> r) & 3 not in (0, 3):
            raise ArithmeticError("not at an observer cut")
        out[i >> (r+2), (i >> r) & 1, i % (1 << r)] = amp
    return out


def marks_at_cut(pair, frame, r, a, answers, offset):
    """Retain and actually undo every learned circuit, then share equal inputs."""
    raw = {i: (x, y) for i, x, y in frame}
    kept, undone = None, None
    for answer in answers.values():
        circuit = plan(*answer)
        if offset:
            result = columns(pair, r, frame, a, answer)
        else:
            result, _ = tagged(frame, answer)
        after = apply(result, circuit, 1, True)
        restored = {i: (x*circuit["scale"]**2, y*circuit["scale"]**2) for i, (x, y) in raw.items()}
        if after != restored:
            raise ArithmeticError("record not erased")
        if kept is None:
            scale = circuit["scale"]
            kept, undone = result, after
        elif ({i: (x*scale, y*scale) for i, (x, y) in result.items()} !=
              {i: (x*circuit["scale"], y*circuit["scale"]) for i, (x, y) in kept.items()}):
            raise ArithmeticError("program-dependent mark")
    if not kept:
        raise ArithmeticError("need a privileged reference")
    return {key: unpack(packet, r) for key, packet in
            (("none", raw), ("retained", kept), ("erased", undone))}


def physical(device, layout, k, r, m, packet, expected):
    """One shared legal prefix, four physical phase settings, exact inverses.

    The tag is a spectator. Distinct sectors may never be added coherently.
    All amplitudes, not just the final port probabilities, must agree.
    """
    ctrl = device.ctrl
    marker0 = marker(layout[1], device.port)
    cuts = [ctrl.ring.entrance(ctrl.word, layout[-1]+b) for b in ("10", "01")]
    groups = defaultdict(dict)
    for (tag, b, mem), (re, im) in packet.items():
        groups[tag][cuts[b], k, b, mem] = (re, 0, im, 0)
    rounds = 25-m
    path = (ctrl.clear,)+(ctrl.order*((layout[1]+5)*rounds))[:-3]
    seen = [dict() for _ in range(4)]

    def sequence(state, marks, flags, sites, reverse):
        count = 0
        for x in sites:
            if not ctrl.enabled(flags, x, reverse):
                raise ArithmeticError("illegal continuation")
            flags ^= ctrl.flip[x]
            state, marks, hit = device.step(state, marks, x, r, reverse)
            count += int(hit and x == ctrl.mixer)
        return state, marks, flags, count

    def plate(q, turn):
        out = {}
        for key, z in q.items():
            cut, _, d, _ = key
            b = (cut.cells >> device.port) & 1
            if d or cut != cuts[b]:
                raise ArithmeticError("misplaced phase plate")
            out[key] = phase(z, b*turn)
        return out

    boundary = ctrl.flip[ctrl.clear]
    for tag, start in groups.items():
        pre, marks, flags, n = sequence(start, marker0, boundary, path, False)
        if n != rounds-1 or marks != marker0:
            raise ArithmeticError("wrong trigger")
        for turn in range(4):
            q, marks1, flags1, n = sequence(plate(pre, turn), marks, flags, ctrl.names[:2], False)
            if (marks1, flags1, n) != (marker0, boundary, 1):
                raise ArithmeticError("wrong final observer boundary")
            for (cut, sector, b, mem), (x, p, y, s) in q.items():
                if p or s or cut != cuts[b] or sector != k:
                    raise ArithmeticError("lost an output sector")
                seen[turn][tag, b, mem] = x, y
            q, marks2, flags2, n = sequence(q, marks1, flags1, ctrl.names[1::-1], True)
            if ((marks2, flags2, n) != (marks, flags, 1) or
                    plate(q, -turn) != {i: tuple(2*x for x in z) for i, z in pre.items()}):
                raise ArithmeticError("phase plate inverse")
        restored, marks3, flags3, n = sequence(pre, marks, flags, reversed(path), True)
        if ((marks3, flags3, n) != (marker0, boundary, rounds-1) or
                restored != {i: tuple(x << n for x in z) for i, z in start.items()}):
            raise ArithmeticError("common prefix inverse")
    if seen != expected:
        raise ArithmeticError("reduced and apparatus fringes differ")
    return 4*len(groups)

def fringes(cfg, learned, source, cuts=CHECKPOINTS):
    layout = cfg["layouts"]["longer"]
    device = Apparatus(Permits(*layout[:3]))
    results, counts = {}, Counter()
    for key, lesson in learned["tasks"].items():
        r, u, m = map(int, key.split("/"))
        base = f"{r}/{u}"
        pair = [row["reads"][m-1]["vector"] for row in source["longer"][base]]
        answers = {s: data["runs"]["exact"]["answer"] for s, data in lesson["lessons"].items()
                   if data["runs"]["exact"]["answer"] is not None}
        constructed = decoder(r, u, m)
        if (constructed is not None) != ("local" in answers) or (constructed and not correct(pair, constructed)):
            raise ArithmeticError("closed-form word inconsistent with M64")
        counts.update(tasks=1, synthesized=int(constructed is not None),
                      same_minimum=int(bool(constructed) and list(constructed) == answers["local"]))
        trials = []
        for offset, name in enumerate(("longer", "quadrature")):
            for a, row in enumerate(source[name][base]):
                frame = row["reads"][m-1]["vector"]
                starts = marks_at_cut(pair, frame, r, a, answers, offset)
                readings = {}
                for keep, state in starts.items():
                    q = state
                    # The center on the P10 path makes 9 steps per ten-slot pass.
                    for _ in range(24-m):
                        q = step(q, r, u, common=9*u)
                    ports = [step(q, r, u, common=9*u, turn=j) for j in range(4)]
                    readings[keep] = [project(v) for v in ports]
                    counts["phase_readings"] += 4
                    if m in cuts and keep != "erased":
                        sectors = physical(device, layout, u, r, m, state, ports)
                        counts.update(apparatus=4, sector_inverses=sectors)
                theory = [1-(1-2*a)*(1, 0, -1, 0)[(offset+turn) % 4] for turn in range(4)]
                if (readings["none"] != theory or readings["erased"] != theory or
                        readings["retained"] != ([1]*4 if offset else theory)):
                    raise ArithmeticError("unexpected fringe")
                trials.append({"offset": offset, "a": a, **readings})
                counts.update(trials=1, programs=len(answers), displaced=offset,
                              local_displaced=offset*int("local" in answers),
                              changed_standard=int(readings["retained"][0] != theory[0]),
                              changed_complement=int(readings["retained"][3] != theory[3]))
        results[key] = {"synthesized": constructed, "answers": answers, "trials": trials,
                        "physical": m in cuts}
    return results, dict(counts)

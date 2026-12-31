"""M67. Exercise the resident path at the M61 reader's actual local permissions."""
from collections import Counter
from itertools import product

from .evidence import check
from .observer_permits import Permits
from .observer_wave import Apparatus, prepare, marker
from .reader_bank import tape_shift
from .reader_dynamics import distance, local, readouts, run
from .reader_packets import gate, primitive, service


def encode(q, width, r):
    """Index the inert background for tensor simulation. It has no bank port."""
    labels, v = {}, {}
    for (cut, k, d, pack), (a, b, c, e) in q.items():
        if b or e:
            raise ArithmeticError("radical part outside matched layout")
        part = labels.setdefault((cut, k), len(labels))
        work, mem = divmod(pack, 1 << r)
        if work >= 1 << (width-r-2):
            raise ArithmeticError("workspace overflow")
        i = (part << width) | (work << (r+2)) | (d << r) | mem
        v[i] = a, c
    if len(v) != len(q):
        raise ArithmeticError("aliased background")
    return v, tuple(labels)


def decode(v, labels, width, r):
    q = {}
    for key, (a, c) in v.items():
        group, reg = divmod(key, 1 << width)
        d = (reg >> r) & 1
        if reg >> (r+1) & 1:
            raise ArithmeticError("accessed reserved particle lane")
        pack = ((reg >> (r+2)) << r) | (reg & ((1 << r)-1))
        q[(*labels[group], d, pack)] = (a, 0, c, 0)
    return q


def reader(q, bank, tape, back=False):
    r, width = bank.r, bank.width
    state, labels = encode(q, width, r)
    after, tape, cost = service(state, bank, tape, back)
    return decode(after, labels, width, r), tape, cost, after


def splice(device, q, marks, flags, bank, tape, visit):
    """Move one simultaneously enabled remote pulse inside the selected lane.

    Perform the same two permissions in both serial orders and with the
    remote pulse just after a Hadamard in the active decoder, if present.
    """
    ctrl = device.ctrl
    sites = [i for i in range(ctrl.ring.n) if ctrl.enabled(flags, i)]
    if not sites:
        return None
    x = sites[0]
    o = ctrl.reader
    if ctrl.flip[o] & ctrl.flip[x] or not ctrl.enabled(flags, o):
        raise ArithmeticError("dependent witness")
    if not ctrl.enabled(flags ^ ctrl.flip[o], x) or not ctrl.enabled(flags ^ ctrl.flip[x], o):
        raise ArithmeticError("lost local permission")

    def remote(state):
        nxt, moved, hit = device.step(state, marks, x, bank.r)
        if hit or moved != marks:
            raise ArithmeticError("remote action changed a reader control")
        return nxt

    first, end, _, _ = reader(remote(q), bank, tape)
    last, end2, _, _ = reader(q, bank, tape)
    width, r = bank.width, bank.r
    v, ids = encode(q, width, r)
    for g in bank.record:
        v = gate(v, g)
    line = list(bank.dispatch(tape))
    point = next((i for i, (g, live) in enumerate(line) if live and g[0] == "H"), len(line)//2)
    for i, (g, live) in enumerate(line):
        if live:
            v = gate(v, g)
        if i == point:
            v, ids = encode(remote(decode(v, ids, width, r)), width, r)
    middle = decode(primitive(v), ids, width, r)
    if first != middle or first != remote(last) or end != end2 or end != tape_shift(tape):
        raise ArithmeticError("interleaved witness changed the final state")
    return {"visit": visit, "remote": x, "flags": flags, "gate": line[point],
            "inside_after": point+1+len(bank.record), "after_flags": flags ^ ctrl.flip[o] ^ ctrl.flip[x]}


def one(layout, device, bank, u, j, high, length, expected, c, z, absent):
    ctrl, r = device.ctrl, bank.r
    q0 = prepare(ctrl, layout[-1], f"k{u}", j)
    q = start = {(cut, k, d, m | ((c+2*z) << r)): value for (cut, k, d, m), value in q0.items()}
    tape = bank.table
    seed = marks = marker(layout[1], "absent" if absent else device.port)
    counts = [0]*ctrl.size
    flags, issued, observations = 0, [], []
    cost, recovered = Counter(), Counter()
    limit = length*(layout[1]+5)
    witness = None
    while counts[ctrl.reader] < limit:
        x = ctrl.pick(flags, high)
        counts[x] += 1
        issued.append(x)
        if x == ctrl.reader and marks.cells & (1 << device.port):
            m = len(observations)+1
            target = expected[m-1]
            if m == 10:
                witness = splice(device, q, marks, flags, bank, tape, m)
            q, tape, price, local_view = reader(q, bank, tape)
            cost.update(price)
            check(tape, target["tape"])
            check(price, target["fee"])
            check(distance(local(local_view, r), target["local"]), [0, 1])
            obs = readouts(local_view, r, bank.width)
            check(obs, {k: target[k] for k in obs})
            observations.append({"permit": len(issued), "m": m, "O": counts[x],
                                 "receiver_steps": cost["steps"], "read": obs, "charge": price})
        else:
            q, marks, hit = device.step(q, marks, x, r)
            if hit and x == ctrl.reader:
                raise ArithmeticError("escaped reader activation")
        flags ^= ctrl.flip[x]
        if len(issued)+cost["steps"] > 2_000_000:
            raise ArithmeticError("budget exceeded")
    check(len(observations), 0 if absent else length)
    if absent:
        check(tape, bank.table)
        if any((m >> r) != c+2*z for (_, _, _, m) in q):
            raise ArithmeticError("touched workspace without marker")
    leave = counts.copy()
    inverse = []
    # The remaining counts state which finite causal ideal is being undone.
    # The undo choice is made from local arrows, not a replay of 'issued'.
    for _ in range(sum(counts)):
        x = ctrl.pick(flags, not high, remaining=counts)
        inverse.append(x)
        flags ^= ctrl.flip[x]
        counts[x] -= 1
        if x == ctrl.reader and marks.cells & (1 << device.port):
            q, tape, price, _ = reader(q, bank, tape, True)
            recovered.update(price)
        else:
            q, marks, _ = device.step(q, marks, x, r, back=True)
    before, labels = encode(q, bank.width, r)
    restore = decode(primitive(before), labels, bank.width, r)
    if (restore != start or flags or any(counts) or marks != seed or
            tape != bank.table or recovered != cost):
        raise ArithmeticError(("ring reverse failed", u, j, high, length))
    return {"stops": observations, "permissions": len(issued), "frontier": leave,
            "work": dict(cost), "interleave": witness, "reverse_reordered": issued[::-1] != inverse}


def samples(cfg):
    for kind, mode in enumerate(("primary", "secondary")):
        for args in product(cfg[mode+"_modes"], cfg[mode+"_sectors"], cfg[mode+"_phases"]):
            yield (kind, *args, 1, 0, False)
    yield (0, "shared", 1, 3, 0, 1, False)
    yield (0, "shared", 1, 3, 1, 0, True)


def trials(cfg, banks):
    records, meter = [], Counter()
    devices = [Apparatus(Permits(*layout[:3])) for layout in cfg["layouts"]]
    length = cfg["through"]
    for kind, mode, u, j, c, z, absent in samples(cfg):
        bank = banks[mode]
        a, offset = divmod((j-u) % 4, 2)
        expected = [] if absent else run(bank, u, a, offset, length, c, z,
                                         verify=mode != "early", frames=True)[0]
        pair = [one(cfg["layouts"][kind], devices[kind], bank, u, j, high, length, expected,
                    c, z, absent) for high in (False, True)]
        for trial in pair:
            w = trial["interleave"]
            meter.update(orders=1, observations=len(trial["stops"]), splice=int(bool(w)),
                         changed_reverse=int(trial["reverse_reordered"]),
                         absent=int(absent), permissions=trial["permissions"],
                         hadamard=int(bool(w) and w["gate"][0][0] == "H" and w["gate"][1]))
        meter.update(pairs=1, distinct_work=int(pair[0]["permissions"] != pair[1]["permissions"]))
        records.append({"layout": kind, "mode": mode, "u": u, "j": j, "c": c, "z": z,
                        "absent": absent, "runs": pair})
    return records, dict(meter)

"""M71. Certificate and installed graph are two separate levels of retention."""
from collections import Counter
from itertools import product

GATES = (2, 3, 4, 5, 0)
MAX = (2, 2, 2, 2, 1)
ONLINE = ("cold", "proof", "image", "split", "gap")


def cells(state):
    return sum(int(v != 0)+g*int(v == 2) for v, g in zip(state, GATES, strict=True))


STATES = tuple(sorted(product(*(range(v+1) for v in MAX)), key=lambda s: (cells(s), s)))
INDEX = {state: i for i, state in enumerate(STATES)}
SIZE = tuple(map(cells, STATES))
LABELS = tuple(sum(map(bool, s)) for s in STATES)
ZERO = STATES[0]


def requests(tapes, name, length):
    count = Counter()
    result = []
    for key in tapes["orders"][name][:length]:
        view = tapes["visits"][key][count[key]]
        count[key] += 1
        result.append((key, view["C"], len(view["shots"])))
    if len(result) != length:
        raise ValueError("insufficient requests")
    return result


def decide(mode, state, stamps, now, key, current, budget, rent):
    """Information boundary. Only current verified terms and retained labels.

    Current terms are known after a miss is served, or from the retained
    certificate. Neither expected avoided shots nor future visits are inputs.
    """
    if mode == "cold":
        return ZERO
    if mode not in ONLINE or budget < 1 or rent < 0:
        raise ValueError("invalid policy or budget")
    target = list(state)
    gap = now-stamps[key] if state[key] else 1
    target[key] = 0
    if mode == "gap":
        u, v = current["expected"]
        if u <= v*(2+gap*(1+rent)):
            return tuple(target)
    older = sorted((i for i, t in enumerate(target) if t), key=stamps.__getitem__)
    if mode in ("proof", "image"):
        target[key] = 2 if mode == "image" and current["g"] and 1+current["g"] <= budget else 1
        for i in older:
            if cells(target) <= budget:
                break
            target[i] = 0
        return tuple(target)

    target[key] = 1
    # Never displace a certificate to mount a graph. Discard the oldest
    # installed images first, then the oldest certificates if still necessary.
    for i in older:
        if cells(target) <= budget:
            break
        target[i] = 1
    for i in older:
        if cells(target) <= budget:
            break
        target[i] = 0
    if (current["g"] and sum(map(bool, target))+current["g"] <= budget
            and (mode == "split" or current["P"] > gap*rent*current["g"])):
        target[key] = 2
        for i in older:
            if cells(target) <= budget:
                break
            if target[i]:
                target[i] = 1
    return tuple(target)


def stream(mode, keys, tasks, budget, rent):
    """No length argument or lookahead. A terminal marker releases the last decision."""
    path, state, stamps = [], ZERO, {}
    for now, key in enumerate(keys):
        state = decide(mode, state, stamps, now, key, tasks[key], budget, rent)
        stamps = {i: now if i == key else stamps[i] for i, v in enumerate(state) if v}
        path.append(INDEX[state])
    if path:
        path[-1] = 0
    return path


def bill(tasks, jobs, path, budget, rent, *, trace=False):
    """Replay with checked resource transitions, before the common identity fee."""
    previous = 0
    total, rows = Counter(), []
    for pos, ((key, c, shots), nxt) in enumerate(zip(jobs, path, strict=True)):
        if not 0 <= nxt < len(STATES):
            raise ValueError("unknown state")
        before, after = STATES[previous], STATES[nxt]
        if SIZE[nxt] > budget or any(a > b and i != key
                                      for i, (a, b) in enumerate(zip(after, before, strict=True))):
            raise ValueError("over capacity or illicit prefetch")
        task = tasks[key]
        level = before[key]
        positive = task["parity"] is not None
        setup = c if not level else 0
        load = task["P"] if level != 2 else 0
        occupancy = rent*SIZE[nxt]
        reads = LABELS[nxt]
        writes = 2*int(bool(after[key]))
        live = task["live"]
        amount = setup+load+live+occupancy+reads+writes
        total.update(total=amount, setup=setup, positive_setup=setup if positive else 0,
                     refusal_setup=0 if positive else setup, installation=load, execution=live,
                     rent=occupancy, lookup=reads, update=writes, duration_slots=SIZE[nxt],
                     calibrated=int(not level), refused=int(not positive), delivered=int(positive),
                     shots=shots if not level else 0, proof_hits=int(bool(level)),
                     image_hits=int(level == 2), installs=int(bool(load)),
                     negative_hits=int(bool(level) and not positive))
        if trace:
            rows.append({"position": pos, "key": key, "before": before, "after": after,
                         "slots": SIZE[nxt], "hit": level, "shots": shots if not level else 0,
                         "setup": setup, "install": load, "live": live, "rent": occupancy,
                         "read": reads, "write": writes, "subtotal": amount})
        previous = nxt
    if previous:
        raise ValueError("terminal marker did not release the cache")
    if trace:
        return rows
    return dict(total)

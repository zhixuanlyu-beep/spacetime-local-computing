"""M61 runs. Logging and stopping are entirely outside the local device."""
from .observer_wave import marginal, marker, prepare, read_joint


def fire_at(t, position, number):
    if position == "dense":
        return number
    if position == "absent":
        raise ValueError("no marker")
    period = t+5
    return ((position-(t-2)-1) % period)+1+(number-1)*period


def experiment(device, prefix, hand, source, capacity, position, reads, high,
               *, detail=False, planned=None):
    ctrl = device.ctrl
    if capacity not in range(4) or type(reads) is not int or reads < 1:
        raise ValueError("positive event horizon and at most three observer bits")
    start = q = prepare(ctrl, prefix, hand, source)
    seed = marks = marker(ctrl.ring.t, position)
    flags, scale = 0, len(start)
    counts = [0]*ctrl.size
    path, writes, work, numbers = [], [], [], []
    activated = [0, 0, 0]
    blank = position == "absent"
    horizon = reads if blank else fire_at(ctrl.ring.t, position, reads)
    # If O has acted h times, each other site has acted at most h+diameter
    # times. E is adjacent to O. This watchdog never selects a pulse.
    limit = (horizon+ctrl.size+2)*ctrl.size
    while len(path) < limit:
        if planned is not None:
            if len(path) == len(planned):
                break
            x = planned[len(path)]
            if not ctrl.enabled(flags, x):
                raise ValueError("incompatible preplanned cut")
        else:
            x = ctrl.pick(flags, high)
        flags ^= ctrl.flip[x]
        counts[x] += 1
        path.append(x)
        q, marks, hit = device.step(q, marks, x, capacity)
        if hit:
            i = x-ctrl.ring.n
            activated[i] += 1
            if x == ctrl.mixer:
                scale *= 2
            if x == ctrl.reader:
                writes.append(read_joint(q, capacity, scale))
                work.append(len(path))
                numbers.append(counts[x])
                a, b = ctrl.interval(counts[x])
                if not a <= len(path) <= b:
                    raise ArithmeticError("O outside causal bounds")
            if planned is None and x == ctrl.clear and activated[2] == reads:
                break
        if blank and x == ctrl.reader and counts[x] == reads:
            break
    else:
        raise ArithmeticError("missed observer frontier")
    if planned is None:
        if activated != ([0]*3 if blank else [reads]*3):
            raise ArithmeticError("inconsistent trigger counts")
        if not blank and numbers != [fire_at(ctrl.ring.t, position, r+1) for r in range(reads)]:
            raise ArithmeticError("marker did not arrive when predicted")
        if blank and any(d or mem for _, _, d, mem in q):
            raise ArithmeticError("readout without a marker")

    # A complementary local priority and down-set counts, no path replay.
    left, inverse, reverse_mixes = counts.copy(), [], 0
    for _ in range(sum(left)):
        x = ctrl.pick(flags, not high, remaining=left)
        flags ^= ctrl.flip[x]
        left[x] -= 1
        inverse.append(x)
        q, marks, hit = device.step(q, marks, x, capacity, back=True)
        reverse_mixes += int(hit and x == ctrl.mixer)
    if any(left) or flags or marks != seed or reverse_mixes != activated[0]:
        raise ArithmeticError("incorrect inverse frontier or marker")
    restored = {k: tuple(c << reverse_mixes for c in z) for k, z in start.items()}
    if q != restored:
        raise ArithmeticError("exact amplitudes did not return")
    result = dict(joint=writes, fires=numbers, work=work, stop=counts, active=activated,
                  cost=[activated[0]+activated[2]+activated[1]*int(capacity > 0),
                        activated[1]*max(0, capacity-1)],
                  reordered=inverse != path[::-1])
    if detail:
        result.update(path=path, undo=inverse)
    return result


def pair(device, prefix, hand, source, capacity, position, reads, *, detail=False):
    runs = [experiment(device, prefix, hand, source, capacity, position, reads, high, detail=detail)
            for high in (False, True)]
    row = dict(prefix=prefix, hand=hand, source=source, capacity=capacity, position=position)
    for common in ("joint", "fires", "active", "cost"):
        v, w = [data.pop(common) for data in runs]
        if v != w:
            raise ArithmeticError(("schedule dependence", common, v, w))
        row[common] = v
    row["runs"] = runs
    return row


def probability(joint, capacity):
    """Probability of a set latch, and of the observer's newest slot."""
    return (marginal(joint, 1 << capacity),
            marginal(joint, 1) if capacity else None)

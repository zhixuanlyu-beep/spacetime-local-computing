"""M64. Fresh M61 runs. A host records integer amplitudes, never samples during a run."""
from collections import defaultdict
from itertools import product

from .observer_permits import Permits
from .observer_wave import Apparatus, marker, prepare, read_joint


def vector(q, layout, ctrl, k, r, scale):
    """Factor out the common physical background at the designated O cut."""
    prefix = layout[-1]
    columns = [ctrl.ring.entrance(ctrl.word, prefix+b) for b in ("10", "01")]
    out = []
    for (cut, sector, latch, memory), (re, sr, im, si) in q.items():
        if sr or si or cut != columns[latch] or sector != k or not 0 <= memory < 1 << r:
            raise ArithmeticError("lost the logical cut")
        out.append([(3*latch << r)+memory, re, im])
    if sum(a*a+b*b for _, a, b in out) != scale or len({i for i, _, _ in out}) != len(q):
        raise ArithmeticError("inconsistent logical amplitudes")
    return sorted(out)


def partial(groups):
    """Trace out the group key, retaining coherences within each group."""
    sums = defaultdict(lambda: [0, 0])
    for group in groups.values():
        for i, a, b in group:
            for j, c, d in group:
                z = sums[i, j]
                z[0] += a*c+b*d
                z[1] += b*c-a*d
    return [[i, j, a, b] for (i, j), (a, b) in sorted(sums.items()) if a or b]


def local_state(q, r):
    groups = defaultdict(list)
    for (cut, k, d, m), (a, b, c, e) in q.items():
        if b or e:
            raise ArithmeticError("unexpected radical")
        groups[cut, k].append([(d << r)+m, a, c])
    return partial(groups)


def trace(device, layout, k, r, source, count, asynchronous=False):
    ctrl = device.ctrl
    start = q = prepare(ctrl, layout[-1], f"k{k}", source)
    seed = marks = marker(layout[1], device.port)
    visits = [0]*ctrl.size
    flags, scale = 0, len(q)
    orders, reads = [], []
    length = layout[1]+5
    limit = (count*length+ctrl.size+2)*ctrl.size
    while len(orders) < limit:
        x = ctrl.pick(flags, True) if asynchronous else ctrl.order[len(orders) % ctrl.size]
        if not ctrl.enabled(flags, x):
            raise ArithmeticError("blocked permission")
        flags ^= ctrl.flip[x]
        visits[x] += 1
        orders.append(x)
        q, marks, hit = device.step(q, marks, x, r)
        if hit and x == ctrl.mixer:
            scale *= 2
        if hit and x == ctrl.reader:
            m = len(reads)+1
            if visits[x] != length*m or scale != 2 << m:
                raise ArithmeticError("wrong activation")
            frame = {"work": len(orders), "local": local_state(q, r), "joint": read_joint(q, r, scale)}
            if not asynchronous:
                if flags != ctrl.flip[ctrl.clear] or marks != seed:
                    raise ArithmeticError("not at a matched observer cut")
                frame["vector"] = vector(q, layout, ctrl, k, r, scale)
            reads.append(frame)
            if m == count:
                break
    else:
        raise ArithmeticError("unreached readout")
    # Undo from this down-set using local priority, without reading the path.
    reverse = []
    mixes = 0
    for _ in range(sum(visits)):
        x = ctrl.pick(flags, not asynchronous, remaining=visits)
        flags ^= ctrl.flip[x]
        visits[x] -= 1
        q, marks, hit = device.step(q, marks, x, r, back=True)
        mixes += int(hit and x == ctrl.mixer)
        reverse.append(x)
    if (any(visits) or mixes != count or flags or marks != seed or
            q != {s: tuple(c << mixes for c in z) for s, z in start.items()}):
        raise ArithmeticError("source was not restored")
    return reads, reverse != orders[::-1]


def trajectory(device, layout, k, r, a, offset, count):
    u = k*int(layout[-1][-1])
    source = (u+2*a+offset) % 4
    first, second = [trace(device, layout, k, r, source, count, flag) for flag in (False, True)]
    reads = []
    for m, (v, w) in enumerate(zip(first[0], second[0], strict=True), 1):
        if v["local"] != w["local"] or v["joint"] != w["joint"]:
            raise ArithmeticError("a scheduled observer state depends on external priority")
        den, values = v["joint"]
        weight = sum(aa for i, aa, _ in values if i >> r)
        if any(bb for _, _, bb in values) or (2*weight) % den:
            raise ArithmeticError("latch probability is not dyadic in halves")
        reads.append({"work": [v["work"], w["work"]], "vector": v["vector"],
                      "joint": v["joint"], "p2": 2*weight//den})
    if not offset and reads[-1]["p2"] != 2*a:
        raise ArithmeticError("25th record does not supply the label")
    return {"j": source, "reads": reads, "reordered": [first[1], second[1]]}


def sample(cfg, name, offset=0):
    layout = cfg["layouts"][name]
    device = Apparatus(Permits(*layout[:3]))
    data = {}
    for r, k in product(cfg["capacities"], cfg["frequencies"]):
        data[f"{r}/{k}"] = [trajectory(device, layout, k, r, a, offset, cfg["target"])
                             for a in (0, 1)]
    return data

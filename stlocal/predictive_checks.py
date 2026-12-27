"""M40. Verify a synthesized port graph on the entire certified embedding."""
from collections import Counter
from hashlib import sha256

import numpy as np

from .evidence import canonical
from .mode_checks import planes
from .observer_checks import propagate


def packets(device, embedding):
    coordinates, values, targets = embedding
    p = device.program
    scale = device.model["scale"]
    n = len(values)
    out = device.denominator
    if max(scale, out) >= 1 << 30 or np.any(values*out % scale):
        raise ValueError("incompatible public precision")
    bins = values*out//scale
    words = np.zeros(n, dtype=np.uint64)
    if len(device.public) > 63:
        raise ValueError("public register too large")
    for i, column in enumerate(bins.T):
        words |= column.astype(np.uint64) << (out.bit_length()*i)
    after = np.concatenate((targets[:, 0], targets[:, 1]))
    source = [((1 << n)-1) << n]+[0]*p.scratch
    goal = source.copy()
    for column in coordinates.T:
        source.extend(x | (x << n) for x in planes(column, device.bits))
        goal.extend(planes(column[after], device.bits))
    source.extend([0]*len(device.public))
    goal.extend(planes(np.tile(words, 2) ^ words[after], len(device.public)))
    if len(source) != p.width or len(goal) != p.width:
        raise ValueError("incomplete placement")
    return tuple(source), tuple(goal), words


def certify(device, roles, embedding):
    p = device.program
    if tuple(roles[g.kind] for g in p.gates) != p.witnesses:
        raise ValueError("primitive witnesses")
    if sum(device.bill.values()) != len(p.gates):
        raise ValueError("gate total")
    for g in p.gates:
        if g.ports[-1] == 0 or any(w >= device.public[0] for w in g.ports[:-1]):
            raise ValueError("dirty output or input contract")
    net = p.net()
    coordinates, _, targets = embedding
    source, goal, nums = packets(device, embedding)
    n = len(nums)
    schedules = []
    for first, last in (("fifo", "lifo"), ("lifo", "fifo")):
        trace = None
        for u, i in enumerate((0, n-1)):
            y = int(targets[i, u])
            acc = (1 << len(device.public))-1-u
            cut = net.load(device.frame(u, coordinates[i].tolist(), acc))
            end = net.run(cut, first, outputs=p.outputs)
            wanted = device.frame(u, coordinates[y].tolist(), acc ^ int(nums[i]) ^ int(nums[y]))
            back = net.run(end.final, last, backward=True)
            if end.final.bits != wanted or back.final != cut:
                raise ArithmeticError("scalar gate equation")
            pair = end.order, back.order
            if trace is not None and trace != pair:
                raise ArithmeticError("data-dependent choices")
            trace = pair
        forward, reverse = trace
        result = propagate(p.gates, forward, source, 2*n)
        if result != goal or propagate(p.gates, reverse, result, 2*n) != source:
            raise ArithmeticError("graph did not preserve the predictive embedding")
        schedules.append({"scheduler": first, "other_inverse": forward[::-1] != reverse,
                          "schedule_hash": sha256(canonical(trace)).hexdigest()})
    start = device.frame(0, device.model["initial"], int(nums[0]))
    return {"gates": len(p.gates), "types": dict(Counter(g.kind for g in p.gates)),
            "state": p.output_count-len(device.public), "temporary": p.scratch,
            "wires": p.width, "depth": net.depth, "accumulator": len(device.public),
            "contacts": p.width+sum(net.ends), "cursor_bits": sum((x+1).bit_length() for x in net.ends),
            "preparation_x": sum(start), "rows_per_order": 2*n, "dirty_round_trips": 4,
            "breakdown": device.bill, "traces": schedules}

"""Local readout on a running named mirror pair. No joint cuts are requested."""
from collections import Counter
from functools import lru_cache

from .m33 import Trial
from .mirror_material import signature
from .packet import CLOSE, MIDDLE, OPEN, SECOND, prepare, step
from .period_law import predict


def instruction(region, before, x):
    """The moving packet reads only three incident directions and one neighbor."""
    if x not in (region.fast, region.middle, region.center):
        return None
    fw, wc, _ = region.internal
    code = tuple((before.state >> i) & 1 for i in (fw, wc, region.chord))
    if x == region.fast and code == (0, 0, 0):
        return OPEN, before.cells[region.middle].bits & 1
    if x == region.middle and code == (1, 0, 1):
        return MIDDLE, 0
    if x == region.fast and code == (0, 1, 0):
        return SECOND, 0
    if x == region.center and code == (1, 1, 1):
        return CLOSE, 0
    raise ValueError("packet absent at the selected local event")


def forecast(grid, word, data, count):
    """Initial source lane per first-F event. Never queries an event order."""
    if type(count) is not int or count < 1 or type(data) is not int or not 0 <= data < 1 << grid.lanes:
        raise ValueError("invalid drive forecast")
    sources = []
    lane = 2*grid.board.regions[0].middle
    source_at = predict(grid, word)
    for _ in range(count):
        sources.append(lane)
        lane = source_at[lane]
    return tuple(sources), tuple(data >> i & 1 for i in sources)


def payload(grid, word, load):
    if load in ("low", "high"):
        return 1 << (2*grid.board.regions[0].middle + int(load == "high"))
    return grid.profile(load, word)


def backward(grid, world, counts, limit, high):
    """Recover both material and local inverse controls from the terminal cut."""
    remaining = list(counts)
    order, local = [], []
    sites = range(grid.n-1, -1, -1) if high else range(grid.n)
    for _ in range(sum(counts)):
        for x in sites:
            if not remaining[x] or grid.board.candidate(world.state, x, back=True) is None:
                continue
            prev = world.fire(grid, x, limit, back=True)
            op = instruction(grid.board.regions[0], prev, x)
            if op is not None:
                local.append(op)
            order.append(x)
            remaining[x] -= 1
            world = prev
            break
        else:
            raise ValueError("no legal inverse within the frame")
    return world.validate(grid, limit), order, tuple(local)


def trace(grid, word, data, high, count, limit, budget=4096):
    """Run until a local readout returns count times. Priorities are never reset."""
    if type(count) is not int or count < 1 or type(budget) is not int or budget < 1:
        raise ValueError("invalid local stopping bound")
    if type(limit) is not int or limit < 1 or limit & (limit-1):
        raise ValueError("expected dyadic capacity")
    trial = Trial(grid, word, data, limit, budget.bit_length())
    board = grid.board
    local, at, returns = [], [], []
    sites = range(grid.n-1, -1, -1) if high else range(grid.n)
    while len(returns) < count:
        if len(trial.events) == budget:
            trial.status = "event_limit"
            break
        before = trial.world
        x = next((i for i in sites if board.candidate(before.state, i) is not None), None)
        if x is None:
            trial.status = "blocked"
            break
        if not trial.run((x,)):
            break
        op = instruction(board.regions[0], before, x)
        if op is not None:
            local.append(op)
            at.append(len(trial.events))
            if op[0] == CLOSE:
                returns.append(len(trial.events))

    restored, inverse, backward_ops = backward(grid, trial.world, trial.counts, limit, not high)
    if restored != trial.initial or backward_ops != tuple(reversed(local)):
        raise ArithmeticError("material inverse or local controls disagree")
    if any(op[0] != j % 4 for j, op in enumerate(local)):
        raise ArithmeticError("an out of order visit reached the packet")
    return {"status": trial.status, "rejected": trial.rejected, "limit": limit,
            "order": trial.events, "inverse": inverse, "other_order": inverse != trial.events[::-1],
            "counts": trial.counts, "counter_bits": grid.n*trial.counter_bits,
            "local": tuple(local), "back": backward_ops, "at": at, "returns": returns,
            "tagged": signature(trial.world), "state": trial.world.state, "payload": trial.payload,
            "peak": trial.peak, "restored": True}


@lru_cache(maxsize=8192)
def replay(local, back, device):
    """Apply the event transducer, including incomplete prefixes and their inverse.

    The graph cannot read this packet. Thus equivalent local event words can
    share this computation even if their distant graph cuts are different.
    """
    initial = state = prepare(device.clock).validate()
    settings = Counter()
    weights = []
    peak = len(state.terms)
    for op in local:
        state, support = step(state, device, op)
        peak = max(peak, support)
        settings.update(device.gates(*op))
        if op[0] == CLOSE:
            weights.append(state.read(len(weights)+1))
    terminal = (state.h, state.terms)
    for op in back:
        state, support = step(state, device, op, back=True)
        peak = max(peak, support)
    if state != initial:
        raise ArithmeticError("packet not restored")
    return {"weights": tuple(weights), "terminal": terminal, "peak_support": peak,
            "gates": settings.total(), "readout_cnot": settings["copy_p"]+settings["copy_g"],
            "link_controls": settings["u0"]+settings["u1"], "packet_wire_hops": 7*len(local),
            "restored": True}

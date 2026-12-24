"""Causal graph visits drive an exact clock and a second graph edit."""
from collections import Counter
from dataclasses import asdict, replace
from itertools import product

from .causal_clock import (COUNTER_BITS, Packet, backward, background, expose,
                           forward, impulse, rewind, tags_only)
from .dilation import Unready, bits
from .dyadic import Capacity
from .edition import spec
from .evidence import canonical, check
from .feedback import Wave, ZERO
from .interference import observe


def chamber(world, radius):
    g = world.ring
    return {"active": world.active, "bridge": g.bridge,
            "black": [asdict(g.cells[x]) for x in range(-radius, radius+1)],
            "signs": [g.black[x] for x in range(-radius, radius)],
            "lines": [[asdict(s) for s in g.lines[x]] for x in range(-radius, radius)]}


def run_order_audit(source, cap):
    """Enumerate every linearization of an independently measured event multiset."""
    init = Wave.source().mix()
    target, observed, events = expose(source, init, guard=True)
    quota = Counter(events)
    addresses = sorted(quota)
    queue = {(0,)*len(quota): (source, init, 1)}
    edges = cuts = 0
    for i in range(len(events)):
        next_layer = {}
        for progress, (world, field, ways) in queue.items():
            cuts += 1
            if cuts > cap:
                raise Capacity("causal cut limit")
            advanced = False
            for j, x in enumerate(addresses):
                if progress[j] == quota[x] or not world.enabled(x):
                    continue
                key = progress[:j] + (progress[j]+1,) + progress[j+1:]
                if x == 0 and key[j] == 2 and i != len(events)-1:
                    raise ValueError("chosen multiset contains activity beyond the readout")
                advanced = True
                after, out = world.fire(x), impulse(field, x)
                edges += 1
                if after.fire(x, back=True) != world or impulse(out, x, back=True) != field:
                    raise ValueError("failed local inverse")
                if key in next_layer:
                    saved, value, previous = next_layer[key]
                    if (saved, value) != (after, out):
                        raise ValueError("order changed a causal cut")
                else:
                    previous = 0
                    after.validate()
                next_layer[key] = after, out, previous + ways
            if not advanced:
                raise ValueError("legal order cannot reach the same readout")
        queue = next_layer
    ((world, field, count),) = queue.values()
    if (world, field) != (target, observed.field):
        raise ValueError("off-line enumeration disagrees with probe")
    return {"cuts": cuts+1, "edges": edges, "orders": count, "events": len(events),
            "clocks": observed.ticks(), "example": events}


def experiment(world, phase, link, *, right=False, guard=False):
    terminal, logs = forward(world, phase, link, right, guard)
    terminal.world.validate()
    restored = backward(terminal, phase, link, not right)
    if restored != world:
        raise ValueError("graph did not return to input")
    observed = (terminal.first.ticks(), terminal.second.ticks())
    check(observed, [(trace.count(-2), trace.count(1)) for trace in logs])
    active = world.particle().active
    expected = active ^ bool(terminal.first.port() if link else 0)
    check(expected, terminal.world.active)
    check(observed, [(4 if flag else 2, 2) for flag in (active, expected)])
    check(terminal.first.port(), int(active) ^ (phase//2))
    check(terminal.second.port(), int(expected))
    number = sum(1 for (a, _) in terminal.world.edges() if a[1] == "d")
    check(number, 2*int(expected))
    record = {"first_on": active, "first_port": terminal.first.port(),
              "second_on": expected, "second_port": terminal.second.port(),
              "ticks": observed, "counts": [len(xs) for xs in logs],
              "d_edges": number, "max_counter": max(*terminal.first.counters, *terminal.second.counters),
              "max_gray_edges_out": max(map(len, terminal.world.ring.lines)) + 1}
    return record, terminal, logs


def census(cfg):
    g, ctrl = cfg["geometry"], cfg["controls"]
    radius = g["radii"][0]
    rows, tally = [], Counter()
    by_input = {}
    for local, gray in product(product(g["cell_states"], repeat=len(g["foreground"])), g["gray"]):
        world = background(radius, local, tuple(gray))
        for phase, link in ctrl["settings"]:
            record, end, logs = experiment(world, phase, link)
            for backwards_order in (False, True):
                recovered = tags_only(end.world, end.first.field, end.second.field,
                                      phase, link, backwards_order)
                if recovered != world:
                    raise ValueError("tag-only test failed on a minimal zero-tag input")
                tally["posthoc_tag_only_inverses"] += 1
            key = local, tuple(gray), phase, link
            by_input[key] = record
            rows.append({"local": local, "gray": gray, "quarter": phase,
                         "connected": link, **record,
                         "end_bits": [s.bits for s in end.world.ring.cells],
                         "end_gray": [bits(line) for line in end.world.ring.lines]})
            tally["restored"] += 1
            tally["graph_firings"] += sum(map(len, logs))
            tally["max_counter"] = max(tally["max_counter"], record["max_counter"])
            tally["max_gray_edges_out"] = max(tally["max_gray_edges_out"], record["max_gray_edges_out"])
            tally["largest_address"] = max(tally["largest_address"],
                                            max(abs(x) for log in logs for x in log))
    for (local, gray, q, link), a in by_input.items():
        if q != 0:
            continue
        b = by_input[local, gray, 2, link]
        check(a["ticks"][0], b["ticks"][0])
        if a["first_port"] == b["first_port"]:
            raise ValueError("phase intervention did not change the output")
        effect = a["ticks"][1] != b["ticks"][1]
        check(effect, link)
        label = "connected" if link else "cut"
        tally[label + "_pairs"] += 1
        tally[label + "_changed"] += int(effect)
        if link and not (local[2] & 1):
            other = (*local[:2], local[2] | 1, local[3])
            control = by_input[other, gray, q, link]
            if control["ticks"][0] == a["ticks"][0]:
                raise ValueError("particle did not change clock counts")
            tally["particle_pairs"] += 1
    tally["counter_bits"] = 2 * (2*radius+1) * COUNTER_BITS
    return dict(tally), rows


def interference(world):
    """The echo uses two new central returns, with the clock sockets exchanged."""
    zero = Wave(((1, 0),) + (ZERO,)*15, 1)
    output = {}
    for label, source, echo, mark, erase in (
            ("zero", zero, False, False, False), ("eigen", Wave.source(), False, False, False),
            ("echo", zero, True, False, False), ("record", zero, True, True, False),
            ("unrecord", zero, True, True, True)):
        state = source.mix()
        mid, first, _ = expose(world, state.mark() if mark else state)
        field = first.field
        counts = [first.ticks()]
        if echo:
            end, second, _ = expose(mid, field, swapped=True)
            field = second.field
            counts.append(second.ticks()[::-1])
        if erase:
            field = field.mark()
        data = observe(field.array())
        output[label] = {"updates": counts, "reading": data}
        # Reverse from the final field and the two counter frames only.
        if erase:
            field = field.mark()
        if echo:
            mid, field = rewind(end, Packet(field, second.counters), swapped=True)
        start, field = rewind(mid, replace(first, field=field))
        if mark:
            field = field.mark()
        if field.mix(True) != source or start != world:
            raise ValueError("echo did not reverse")
    check([output[k]["reading"]["visibility"] for k in ("zero", "eigen", "echo", "record", "unrecord")],
          [float(not world.active), 1., 1., 0., 1.])
    return output


def representatives(cfg):
    geometry = cfg["geometry"]
    orders, optics, cases = {}, {}, []
    for p, chain in product((0, 1), geometry["gray"]):
        local = 0, 0, p, 0
        label = f"{p}/{len(chain)}"
        source = background(geometry["radii"][0], local, tuple(chain)).particle()
        orders[label] = run_order_audit(source, cfg["audits"]["max_cuts"])
        optics[label] = interference(source)
        for phase, link in cfg["controls"]["settings"]:
            model = snapshot = None
            for radius, seam in product(geometry["radii"], (False, True)):
                start = background(radius, local, tuple(chain), seam)
                left, terminal, trace = experiment(start, phase, link, guard=True)
                right, other, alternate = experiment(start, phase, link, right=True, guard=True)
                if (terminal, left) != (other, right):
                    raise ValueError("dependency order changed the result")
                current = chamber(terminal.world, 18)
                if snapshot is None:
                    model, snapshot = left, current
                check(model, left)
                check(snapshot, current)
                cases.append({"input": label, "phase": phase, "connected": link, "radius": radius,
                              "reversed_seam": seam, "left_first": trace, "right_first": alternate,
                              "measurements": left, "window": current})
    return orders, optics, cases


def stress(cfg):
    rows = []
    for radius in cfg["geometry"]["short_background_test"]:
        for seam in (False, True):
            try:
                source = background(radius, (0, 0, 1, 0), (), seam)
                row, _, _ = experiment(source, 2, True, guard=True)
                outcome = row["ticks"]
            except (ValueError, Capacity, Unready) as failure:
                outcome = [type(failure).__name__, str(failure)]
            rows.append({"radius": radius, "reverse_seam": seam, "outcome": outcome})
    return rows


def nonzero_tag_control():
    """Changing a distant initial tag breaks the additional peeling assumption."""
    start = background(20, (0, 0, 0, 0))
    outside = 18
    cells = list(start.ring.cells)
    cells[outside] = replace(cells[outside], name=replace(cells[outside].name, tag=1))
    start = replace(start, ring=replace(start.ring, cells=tuple(cells))).validate()
    end, words = forward(start, 0, True)
    restored = tags_only(end.world, end.first.field, end.second.field, 0, True)
    if any(outside in order for order in words) or backward(end, 0, True) != start or restored == start:
        raise ValueError("missing nonzero-tag control")
    return {"position": outside, "initial_tag": 1, "instrumented_inverse": True,
            "tags_only_inverse": False, "observed_tag": restored.ring.cells[outside].name.tag}


def artifacts():
    cfg = spec("M18")
    order, optics, witnesses = representatives(cfg)
    totals, rows = census(cfg)
    return ({"census": totals, "representative_pairs": len(witnesses),
             "orders": order, "optics": optics, "short_backgrounds": stress(cfg),
             "posthoc_nonzero_control": nonzero_tag_control()},
            {"M18-causal.json.gz": canonical({"census": rows, "witnesses": witnesses})})

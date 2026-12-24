"""Coherent continuation of the M10 census and a graph interferometer."""
from collections import Counter
from dataclasses import replace
from itertools import product

from .coherent import (BASIS, GRAPHS, PHASE, RAILS, ROLES, apply, audit, block,
                       checked_visit, graph_index, norm2, tick, words)
from .edition import spec
from .evidence import canonical, check
from .feedback import Feedback
from .junction import rewire
from .logic import bit_rows


def signal(clock):
    if clock == "zero":
        return {0: 1}
    if clock != "eigen":
        raise ValueError("unsupported clock")
    return {2*i: PHASE[-i % 4] for i in range(4)}


def initial(g):
    source = signal("eigen")
    return {(g, 0, i, j): a*b for i, a in source.items() for j, b in source.items()}


def packed(vector):
    return [[*key, int(z.real), int(z.imag)] for key, z in sorted(vector.items())]


def returned(input_vector, output, inverse):
    """Compare coherent recombination with complete dephasing of only G."""
    sums, populations = [], []
    for g in range(2):
        component = {key: amp for key, amp in output.items() if key[0] == g}
        populations.append(norm2(component))
        back = apply(inverse, component)
        sums.append(sum(amp.conjugate() * back.get(ket, 0) for ket, amp in input_vector.items()))
    if sum(populations) != 256 or apply(inverse, output) != {
            key: 16*z for key, z in input_vector.items()}:
        raise ValueError("state or norm lost")
    # Source denominator is 4. Two visits and their inverses multiply it by 16.
    check(norm2({0: sum(sums)}), 256**2)
    return {"graph_p": [x / 256 for x in populations],
            "coherent_return": 1, "dephased_return": norm2(dict(enumerate(sums))) / 256**2}


def packets_at(edges):
    return tuple(dict((rail, name) for name, rail in edges)[rail] for rail in RAILS)


def m10_case(machine, undo, args, output):
    """Keep every nonzero port in the exact, independent M10 implementation."""
    start = machine.start(*args)
    original, _ = machine.run(start)
    edges, first, words1 = machine.visit(0, start.edges, start.first, False)
    if first != original.first or first.pulses != packets_at(edges):
        raise ValueError("first packet changed")
    a, recovered1, _ = undo.visit(0, edges, first, True)
    if a != start.edges or recovered1 != start.first:
        raise ValueError("first tape inverse failed")
    ports = first.field.ports()
    held = original.second.outgoing is None
    check(held, len(ports) == 2)
    complete, branches = {}, []
    for port in ports:
        t = port if machine.connected else 0
        second = replace(start.second, incoming=t)
        end, other, words2 = machine.visit(1, edges, second, False)
        if not held and (other != original.second or end != original.edges):
            raise ValueError("M10 single-port answer changed")
        if (other.pulses != packets_at(end) or rewire(end, t) != edges or other.outgoing != t):
            raise ValueError("failed to decode a pulse or control")
        prev, recovered, _ = undo.visit(1, end, other, True)
        if prev != edges or replace(recovered, incoming=recovered.incoming ^ t) != start.second:
            raise ValueError("second tape or control inverse failed")
        g = graph_index(end)
        if other.field.denominator_squared * first.field.denominator_squared != 256:
            raise ValueError("normalization changed")
        for i, f in enumerate(first.field.amplitudes):
            if i >> 3 != port or not complex(*f):
                continue
            for j, s in enumerate(other.field.amplitudes):
                if complex(*s):
                    complete[g, t, i, j] = complex(*f) * complex(*s)
        branches.append({"port": port, "matching": g, "second_control": t,
                         "ticks": [words2[0].count(name) for name in ROLES],
                         "orders": [len(words1), len(words2)]})
    if complete != output:
        raise ValueError("coherent output disagrees with a port, tape or exact amplitude")
    field = list(map(lambda z: complex(*z), first.field.amplitudes))
    overlap = sum(field[i] * field[i+8].conjugate() for i in range(8))
    contrast2 = 4 * norm2({0: overlap}) / first.field.denominator_squared**2
    return {"held": held, "branches": branches, "first_port_visibility_squared": contrast2}


def compare(setting):
    l, r, quarter, marker, connected = setting
    lengths = l, r
    first, reverse1 = checked_visit(lengths, quarter, marker)
    second, reverse2 = checked_visit(lengths, int(l != r), "clear")
    schedules = words(lengths)
    model, undo = Feedback(*setting), Feedback(*setting)
    inputs = tuple(bit_rows(l+r))
    stats, kets, tapes = Counter(reproduced=0, continued=0), {}, []
    for external in (0, 1):
        forward = block(first, second, external, connected)
        inverse = block(reverse1, reverse2, external, connected, True)
        stats["entries"] += audit(forward, inverse, BASIS, 4)
        stats["columns"] += len(BASIS)
        for g in (0, 1):
            key = f"{g}{external}"
            src = initial(g)
            output = apply(forward, src)
            tests = returned(src, output, inverse)
            repeated = len(schedules)**2
            mistake = norm2({k: repeated*z for k, z in output.items()}) / 256
            check(mistake, float(repeated**2))
            for one, two in product(inputs, repeat=2):
                args = (g, external, one, two)
                result = m10_case(model, undo, args, output)
                check(result, kets.setdefault(key, result))
                stats["continued" if result["held"] else "reproduced"] += 1
                stats["physical_branches"] += len(result["branches"])
                tapes.append({"input": args, "ket": key, "branch_count": len(result["branches"])})
            check(tests["dephased_return"], .5 if result["held"] else 1.)
            kets[key] = {**result, **tests, "numerators": packed(output)}
    info = {"matrix_blocks": 2, "orders_per_visit": schedules,
            "wrong_schedule_sum_norm_squared": mistake, **stats,
            "by_input": {key: {k: v for k, v in val.items() if k != "numerators"}
                         for key, val in kets.items()}}
    return info, {"kets": kets, "tapes": tapes, "amplitude_denominator": 16}


def graph_probe(cfg):
    table, raw = [], []
    for lengths, clock, marker in product(cfg["lengths"], cfg["clocks"], cfg["markers"]):
        source = {(0, k): a for k, a in signal(clock).items()}
        prob = []
        for phase in cfg["analysis_quarters"]:
            op, inverse = checked_visit(tuple(lengths), phase, marker, "graph")
            result = apply(op, source)
            check(norm2(result), 4 * norm2(source))
            if apply(inverse, result) != {k: 4*a for k, a in source.items()}:
                raise ValueError("graph recombination lost information")
            observed = norm2({k: a for k, a in result.items() if k[0] == 0}) / norm2(result)
            l, r = lengths
            if marker == "mark" or (clock == "zero" and l != r):
                expected = .5
            else:
                expected = norm2({0: PHASE[l] + PHASE[(r+phase) % 4]}) / 4
            check(observed, expected)
            prob.append(observed)
            raw.append([lengths, clock, marker, phase, packed(result), norm2(result)])
        contrast = (prob[0] - prob[2])**2 + (prob[1] - prob[3])**2
        table.append({"lengths": lengths, "clock": clock, "tag": marker,
                      "p_g0": prob, "visibility_squared": contrast})
    return table, raw


def local_checks():
    for g, edges in enumerate(GRAPHS):
        check(graph_index(edges[::-1]), g)
        changed = tuple((ROLES.index(a)+7, RAILS.index(b)+60) for a, b in edges)
        check(graph_index(changed, (7, 8), (60, 61)), g)
    for code, rail in product(range(16), RAILS):
        out = tick(code, rail)
        check(tick(out, rail, True), code)
        check(out & 9, code & 9)
        if RAILS[code >> 3] != rail:
            check(code, out)


def artifacts():
    cfg = spec("M13")
    check(cfg["basis"]["matchings"], GRAPHS)
    check(cfg["basis"]["dimension"], len(BASIS))
    local_checks()
    settings, rows = {}, {}
    for key, case in spec("M10")["cases"].items():
        settings[key], rows[key] = compare(case)
    totals = {name: sum(m[name] for m in settings.values()) for name in
              ("matrix_blocks", "columns", "reproduced", "continued", "physical_branches")}
    check((totals["reproduced"], totals["continued"]), (1600, 640))
    probes, records = graph_probe(cfg["topology_probe"])
    return ({"totals": totals, "settings": settings, "graph_interference": probes,
             "graph_probe_matrices": len(records)//len(cfg["topology_probe"]["clocks"])},
            {"M13-coherent.json.gz": canonical({"feedback": rows, "probes": records})})

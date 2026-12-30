"""M64. Predict on an uncalibrated phase, retain the label bit, then physically continue."""
from .observer_permits import Permits
from .observer_wave import Apparatus, marker, norm
from .readout_gates import tagged


def columns(source, r, off_axis, label, answer):
    """The displaced state is a superposition of the two matched calibrations.

    Check *all* amplitudes of the actual circuit, including relative phases.
    The orthogonal label is retained rather than erased in the unobserved sum.
    """
    output, factor = tagged(off_axis, answer)
    expected = {}
    for i, vector in enumerate(source):
        sign = 1-2*(label ^ i)
        for j, re, im in vector:
            expected[j | (i << (r+2))] = ((re-sign*im)*factor, (im+sign*re)*factor)
    if {k: (2*x, 2*y) for k, (x, y) in output.items()} != expected:
        raise ArithmeticError("wrong coherent extension of the learned program")
    return output


def continue_one(device, layout, r, k, active):
    """At the matched cut issue E, then ordinary permits through the next O."""
    ctrl = device.ctrl
    seed = marker(layout[1], device.port)
    sectors = {}
    for i, (a, b) in active.items():
        branch = (i >> (r+1)) & 1
        d, mem = (i >> r) & 1, i & ((1 << r)-1)
        tag = i >> (r+2)
        if branch != d or tag not in (0, 1):
            raise ArithmeticError("escaped the matched subspace")
        cut = ctrl.ring.entrance(ctrl.word, layout[-1]+("01" if branch else "10"))
        sectors.setdefault(tag, {})[cut, k, d, mem] = (a, 0, b, 0)
    start = sum(a*a+b*b for a, b in active.values())
    total = weight = 0
    for q in sectors.values():
        flags = ctrl.flip[ctrl.clear]
        marks = seed
        count = 0
        for x in (ctrl.clear,)+ctrl.order*(layout[1]+5):
            if not ctrl.enabled(flags, x):
                raise ArithmeticError("blocked continuation")
            flags ^= ctrl.flip[x]
            q, marks, hit = device.step(q, marks, x, r)
            count += int(hit and x == ctrl.mixer)
            if hit and x == ctrl.reader:
                break
        if count != 1 or flags != ctrl.flip[ctrl.clear] or marks != seed:
            raise ArithmeticError("missed next read")
        for (_, _, d, _), z in q.items():
            value, radical = norm(z)
            if radical:
                raise ArithmeticError("unexpected radical")
            total += value
            weight += value*d
    if total != 2*start or 2*weight % total:
        raise ArithmeticError("failed probability check")
    return 2*weight//total


def disturbance(cfg, trained, matched, displaced):
    layout = cfg["layouts"]["longer"]
    device = Apparatus(Permits(*layout[:3]))
    trials = {}
    for key, lesson in trained["tasks"].items():
        r, u, m = map(int, key.split("/"))
        base = f"{r}/{u}"
        source = [r0["reads"][m-1]["vector"] for r0 in matched[base]]
        ordinary = [r0["reads"][m]["p2"] for r0 in matched[base]]
        rows = []
        for a, row in enumerate(displaced[base]):
            off = row["reads"][m-1]["vector"]
            normal = row["reads"][m]["p2"]
            kept = None
            checked = []
            for access, detail in lesson["lessons"].items():
                answer = detail["runs"]["exact"]["answer"]
                if answer is None:
                    continue
                wired = columns(source, r, off, a, answer)
                checked.append(access)
                # All learned words on this pair implement the same two columns.
                # Propagate a single representative after those equalities hold.
                if kept is None:
                    kept = continue_one(device, layout, r, u, wired)
            if not checked or 2*kept != sum(ordinary):
                raise ArithmeticError("mixture disagreement")
            # tagged() checked exact reversal. The restored column is the original
            # input up to the verified common normalization. Re-issue the gates.
            erased = continue_one(device, layout, r, u, {i: (a0, b) for i, a0, b in off})
            if erased != normal:
                raise ArithmeticError("uncomputation left a trace")
            rows.append({"reference": normal, "retained": kept, "erased": erased, "checked": checked})
        trials[key] = rows
    return trials

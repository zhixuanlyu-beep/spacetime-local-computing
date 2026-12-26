"""Counter-free cut decoder tests, including non-injectivity with all physical tags."""
from collections import Counter
from dataclasses import asdict, replace
from hashlib import sha256
from itertools import product

from .causal_clock import (COUNTER_BITS, Packet, backward, background, forward, rewind)
from .cut_memory import (Audit, EVENT_LIMIT, Observation, Pattern, Window, advance,
                         port, receive, send)
from .dilation import Boundary, Unready
from .dyadic import Capacity
from .edition import spec
from .evidence import canonical, check, parse
from .feedback import Wave
from .m18 import chamber, nonzero_tag_control, stress
from .prefixes import experiment as prefix_experiment
from .protocol import ROOT

ODD_ID = "9f39447aa6f3cdc823cc0856cc50601e3d01b4a850f92678ca542400fd2a1dd3"


def digest(data):
    return sha256(canonical(data)).hexdigest()


def extra():
    data = (ROOT / "experiments" / "m23_odd.json").read_bytes()
    check(sha256(data).hexdigest(), ODD_ID)
    return parse(data)["extra_quarters"]


def prelim(start, window, mask):
    """Prepare one of the allowed starts, without touching either clock socket."""
    if type(mask) is not int or not 0 <= mask < (1 << len(window.sources)):
        raise ValueError("bad preliminary cut")
    for j, x in enumerate(window.sources):
        if mask >> j & 1:
            start = start.fire(x)
    return start


def signed(start, window, register):
    window.validate(register)
    b = list(start.ring.black)
    for j, i in enumerate(window.selected):
        b[i] = 1 - 2*((register >> j) & 1)
    return replace(start, ring=replace(start.ring, black=tuple(b))).validate()


def tagged(start):
    cells = list(start.ring.cells)
    for x, tag in ((-6, -3), (4, 2), (18, 1)):
        cells[x] = replace(cells[x], name=replace(cells[x].name, tag=tag))
    return replace(start, ring=replace(start.ring, cells=tuple(cells))).validate()


def classification(exc):
    if isinstance(exc, Boundary):
        return "escape"
    if isinstance(exc, Capacity):
        return "gray_capacity" if "gray" in str(exc) else "event_capacity"
    if isinstance(exc, Unready):
        if "superposition" in str(exc):
            return "two_ports"
        return "deadlock" if "blocked" in str(exc) else "activation"
    if str(exc) == "directed cycle":
        return "cycle"
    raise exc


def counter_oracle(start, end, w, q, link, traces):
    """Separate full-counter reference. Its event counts never enter receive()."""
    if w.k == 2:
        ref, logs = forward(start, q, link, True)
        if (ref.world, ref.first.field, ref.second.field) != (end.world, end.first, end.second):
            raise ValueError("M18 boundary mismatch")
        if backward(ref, q, link, False) != start:
            raise ValueError("M18 inverse mismatch")
        for events, audit in zip(logs, traces, strict=True):
            if Counter(events) != Counter(audit.events):
                raise ValueError("M18 firing census mismatch")
        return
    world = end.world
    for j, field in ((1, end.second.mix(True)), (0, end.first.mix(True).phase(-q))):
        count = Counter(traces[j].events)
        if max(count.values()) >= 1 << COUNTER_BITS:
            raise Capacity("oracle counter budget")
        frame = tuple(count[world.address(i)] for i in range(len(world.ring.cells)))
        world, field = rewind(world, Packet(field, frame), right_first=True)
        if field.mix(True) != Wave.source():
            raise ValueError("M18 packet mismatch")
        if j:
            world = world.toggle(port(end.first) if link else 0)
    if world.particle() != start:
        raise ValueError("M18 reference lost the initial cut")


def verify_record(start, end, w, q, link, traces, alternate):
    received = (Audit([]), Audit([]))
    recovered = receive(end, w, q, link, right=not alternate, audits=received)
    if recovered != start:
        raise ValueError("cut recovery failed")
    for direct, inverse in zip(traces, received, strict=True):
        if Counter(direct.events) != Counter(inverse.events):
            raise ValueError("inverse selected another event set")
    return sum(a.scans for a in received), max(a.largest for a in received)


def probe(start, w, q, link, *, secondary=None, guard=False, both=True):
    traces = (Audit([]), Audit([]))
    try:
        if guard:
            start.particle().validate()
        end = send(start, w, q, link, audits=traces, guard=guard)
        end.world.validate()
    except ValueError as failure:
        return {"status": classification(failure), "failure": str(failure),
                "prefix": [a.events for a in traces]}, None, traces
    if both:
        other = send(start, w, q, link, right=True)
        if end != other:
            raise ValueError("legal schedule changed the optical or graph output")
    counter_oracle(start, end, w, q, link, traces)
    total = Counter(traces[0].events + traces[1].events)
    first_on = end.world.active ^ bool(port(end.first) if link else 0)
    measured = dict(w.balances(end.world, end.register, 2*w.k,
                               w.k*(int(first_on)+int(end.world.active)), True))
    measured[0] = 2*w.k
    if total != Counter(measured):
        raise ValueError("edge balance does not predict actual firings")
    scans, peak = verify_record(start, end, w, q, link, traces, False)
    if secondary:
        other = replace(end, register=secondary.encode(start))
        verify_record(start, other, secondary, q, link, traces, True)
    row = {"status": "restored", "code": end.register, "members": [min(total), max(total)],
           "ticks": [[t.events.count(-2), t.events.count(1)] for t in traces],
           "max_total": max(total.values()), "max_sweep": peak, "scanned": scans,
           "events": total.total(), "first": end.first.ports(), "second": end.second.ports()}
    return row, end, traces


def summarize(rows):
    good = [r for r in rows if r["status"] == "restored"]
    counts = Counter(r["status"] for r in rows)
    result = {"attempts": len(rows), "outcomes": dict(counts)}
    if good:
        result.update({"total_events": sum(r["events"] for r in good),
                       "range": [min(r["members"][0] for r in good), max(r["members"][1] for r in good)],
                       "max_scanned": max(r["scanned"] for r in good),
                       "max_balance": max(r["max_total"] for r in good)})
    return result


def calibration(d):
    paired, fixed = Window(2), Window(2, "fixed")
    rows = []
    for local, gray in product(product(range(4), repeat=4), d["gray"]):
        start = background(d["baseline_radius"], local, tuple(gray))
        for q, link in d["settings"]:
            row, end, _ = probe(start, paired, q, link, secondary=fixed)
            if end is None:
                raise ValueError("lost a previously closed M18 member")
            rows.append({"local": local, "gray": gray, "phase": q, "connected": link, **row})
    return rows


def ambiguity(d):
    paired, full = Window(2), Window(2, "full")
    seed = background(d["baseline_radius"], (0, 0, 1, 0), (0, 2, 2))
    inputs, classes, rows, examples = set(), {}, [], []
    for mask in range(1 << len(paired.sources)):
        start = prelim(seed, paired, mask).validate()
        if start in inputs:
            raise ValueError("duplicate preliminary cut")
        inputs.add(start)
        row, end, traces = probe(start, paired, 2, True, secondary=full, both=False)
        if end is None:
            raise ValueError("ambiguity test left its aperture")
        # Compare the complete immutable objects, without relying on hashes.
        bare = (end.world, end.first, end.second)
        members = classes.setdefault(bare, {})
        if end.register in members:
            raise ValueError("two origins have the same augmented observation")
        members[end.register] = mask
        rows.append({"mask": mask, "start_digest": digest(asdict(start)),
                     "terminal_digest": digest([asdict(piece) for piece in bare]), **row})
        if mask in (0, 1):
            examples.append({"mask": mask, "start": asdict(start), "events": [a.events for a in traces],
                             "record": end.register})
    bare, members = max(classes.items(), key=lambda pair: len(pair[1]))
    witness = None
    if len(members) > 1:
        a, b = examples
        if members.get(a["record"]) != 0 or members.get(b["record"]) != 1:
            raise ValueError("single-bit examples not in the largest class")
        flipped = a["record"] ^ b["record"]
        if flipped.bit_count() != 1:
            raise ValueError("expected one-bit difference")
        changed = receive(Observation(*bare, a["record"] ^ flipped), paired, 2, True)
        if changed != prelim(seed, paired, 1):
            raise ValueError("changed record should decode the other initial cut")
        witness = {"examples": examples, "common_end": [asdict(part) for part in bare],
                   "differing_bit": flipped.bit_length()-1, "preliminary_site": paired.sources[0]}
    summary = {**summarize(rows), "independent_sources": paired.sources, "classes": len(classes),
               "largest_preimage": len(members), "minimum_bits": (len(members)-1).bit_length(),
               "retained_bits": paired.width, "one_bit_witness": witness is not None}
    return summary, rows, witness


def arbitrary(d, extra_q):
    full, paired = Window(1, "full"), Window(1)
    rows = []
    for bit in (0, 1):
        base = background(d["baseline_radius"], (0, 0, bit, 0), (0, 2, 2))
        for mask in range(1 << full.width):
            start = signed(base, full, mask)
            check(full.encode(start), mask)
            try:
                paired.encode(start)
                smaller = paired
            except Pattern:
                smaller = None
            for q in (2, *extra_q) if bit else (2,):
                row, _, _ = probe(start, full, q, True, secondary=smaller, guard=True)
                rows.append({"bit": bit, "signs": mask, "phase": q, "paired": bool(smaller),
                             "supplement": q != 2, **row})
    return rows


def scale(d, extra_q):
    rows, windows = [], {}
    for k, bit, gray in product(d["k"], (0, 1), d["gray"]):
        w = Window(k, "paired")
        settings = list(d["settings"])
        if bit and k % 2:
            settings.extend((q, True) for q in extra_q)
        for (q, link), r, seam in product(settings, d["geometry"], (False, True)):
            start = tagged(background(r, (0, 0, bit, 0), tuple(gray), seam))
            row, end, _ = probe(start, w, q, link, secondary=Window(k, "fixed"))
            area = chamber(end.world, 8*k+1) if end else row["status"]
            key = (bit, tuple(gray), k, q, link)
            signature = digest([area, asdict(end.first), asdict(end.second)]) if end else area
            check(signature, windows.setdefault(key, signature))
            rows.append({"bit": bit, "gray": gray, "k": k, "radius": r, "seam": seam,
                         "phase": q, "connected": link, "window_digest": signature,
                         "supplement": q in extra_q, **row})
    return rows


def split(rows):
    return {label: summarize([r for r in rows if r["supplement"] == value])
            for value, label in ((False, "primary"), (True, "supplement"))}


def limits():
    world = background(20, (0, 0, 1, 0), (0, 2, 2)).particle()
    w = Window(2)
    while not world.enabled(0):
        world = world.fire(w.next_site(world, False))
    failures = {}
    for name, action in (("gray", lambda: world.fire(0, limit=1)),
                         ("time", lambda: advance(world, w, limit=0)),
                         ("halo", lambda: w.fit(background(16, (0, 0, 1, 0))))):
        try:
            action()
        except (Capacity, Boundary) as error:
            failures[name] = classification(error)
    check(failures, {"gray": "gray_capacity", "time": "event_capacity", "halo": "escape"})
    return failures


def artifacts():
    d = spec("M23")["domain"]
    check([d["events_per_packet"], d["max_gray_edges"]], [EVENT_LIMIT, 16])
    extra_q = extra()
    amb, classes, witness = ambiguity(d)
    small = arbitrary(d, extra_q)
    sizes = scale(d, extra_q)
    old = calibration(d)
    short = stress(spec("M18"))
    control = nonzero_tag_control()
    tagged_start = background(20, (0, 0, 0, 0))
    cells = list(tagged_start.ring.cells)
    cells[18] = replace(cells[18], name=replace(cells[18].name, tag=1))
    tagged_start = replace(tagged_start, ring=replace(tagged_start.ring, cells=tuple(cells)))
    sample, _, _ = probe(tagged_start, Window(2, "fixed"), 0, True, secondary=Window(2))
    control["bounded_recovery"] = sample["status"] == "restored"
    result = {"supplement_sha256": ODD_ID, "original": summarize(old), "collisions": amb,
              "arbitrary": split(small), "paired_eligible": sum(r["paired"] for r in small
                                                               if not r["supplement"]),
              "scale": split(sizes), "limited": limits(), "nonzero": control, "short": short,
              "bits": {str(k): {mode: Window(k, mode).width for mode in ("fixed", "paired", "full")}
                       for k in d["k"]},
              "reference_bits": 2*COUNTER_BITS*(2*d["baseline_radius"]+1)}
    prefix_summary, prefix_evidence = prefix_experiment()
    result["prefixes"] = prefix_summary
    raw = {"original": old, "collisions": classes, "witness": witness, "arbitrary": small, "scale": sizes,
           "prefixes": prefix_evidence}
    return result, {"M23-cuts.json.gz": canonical(raw)}

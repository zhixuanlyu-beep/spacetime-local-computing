"""Calibrations and graph-driven interference are separate experiments."""
import gzip
from hashlib import sha256

import numpy as np

from .evidence import canonical, parse, path_for
from .geometry import Router, paths_for
from .interference import (SHAPE, close, evolve, inverse_matrix_audit, observe, prepare,
                           schedules)
from .protocol import protocol


def configurations(order):
    return {
        "equal": ("zero", order + "BB"),
        "unequal": ("zero", order),
        "eigen": ("eigen", order),
        "catch_up": ("zero", order + "AABBBB"),
        "marked": ("zero", order + "MAABBBB"),
        "unmarked": ("zero", order + "MAABBBBM"),
        "partial": ("partial", order),
    }


def calibrations(orders):
    expected = protocol()["quantum"]["visibility"]
    out = {}
    for order in orders:
        for name, (clock, ops) in configurations(order).items():
            state = prepare(clock)
            final = evolve(state, ops)
            reading = observe(final)
            close(reading["visibility"], expected[name], name)
            close(evolve(final, ops[::-1], inverse=True), state, "full reversal")
            if name in out and out[name]["measurement"] != reading:
                raise ValueError("different observables across independent orders")
            out.setdefault(name, {"clock": clock, "sample_events": ops, "measurement": reading})
    if set(out) != set(expected):
        raise ValueError("missing calibration")
    return out


def all_route_orders(router, start, expected_orders):
    """Walk legal graph schedules for one payload, propagating all 16 basis columns."""
    identity = np.eye(16, dtype=np.complex128).reshape(*SHAPE, 16)
    pending = [(start, identity, "")]
    representative = None
    seen = set()
    while pending:
        state, matrix, word = pending.pop()
        allowed = router.enabled(state)
        if not allowed:
            if representative is None:
                representative = matrix
            close(matrix, representative, "route schedules represent one operator")
            if word in seen:
                raise ValueError("duplicate route schedule")
            seen.add(word)
        for op in allowed:
            next_state = router.step(state, op)
            if op in ("A", "B"):
                pending.append((next_state, evolve(matrix, op), word + op))
            else:
                pending.append((next_state, matrix, word))
    if len(seen) != expected_orders:
        raise ValueError("missing routed order")
    return len(seen)


def routed_measurements():
    path = path_for("M6")
    doc = parse(path.read_bytes())
    key = "M6-routes.json.gz"
    raw = gzip.decompress((path.parent / key).read_bytes())
    if sha256(raw).hexdigest() != doc["raw_sha256"][key]:
        raise ValueError("unbound route evidence")
    events = parse(raw)
    if events.keys() != doc["result"]["layouts"].keys():
        raise ValueError("incomplete route inventory")
    reports, details = {}, {}
    for layout, cases in events.items():
        lengths = tuple(map(int, layout.split("/")[0].split("-")))
        router = Router(paths_for(*lengths))
        timings = []
        row = doc["result"]["layouts"][layout]
        if not cases or len(cases) != row["cases"]:
            raise ValueError("incomplete route cases")
        for index, case in enumerate(cases):
            frames = tuple(tuple(tuple(arm) for arm in frame) for frame in case["inputs"])
            start = router.start(frames)
            if index == 0:
                orders = all_route_orders(router, start, row["proof_per_case"]["orders"])
            for policy in protocol()["schedules"]:
                log = case["runs"][policy]["trace"]
                # Verify against living port transitions, then drive amplitudes by actual events.
                end, rebuilt = router.run(start, policy)
                if canonical(rebuilt) != canonical(log):
                    raise ValueError("bad geometry trace")
                psi = prepare()
                order = ""
                for tick in log:
                    event = tick["event"]
                    if event in ("A", "B"):
                        psi = evolve(psi, event)
                        order += event
                result = observe(psi)
                # Postcondition only. No modulo-clock test participates in the evolution.
                close(result["visibility"], int(end.lanes[0].clock == end.lanes[1].clock),
                      "basis clock overlap")
                timings.append([policy, order, result["visibility"]])
                if layout in reports and reports[layout]["measurement"] != result:
                    raise ValueError("payload or scheduler changed path measurement")
                reports.setdefault(layout, {"sample_events": order, "measurement": result})
        reports[layout]["checked_traces"] = len(timings)
        reports[layout]["operators_checked_on_first_payload"] = orders
        details[layout] = timings
    return reports, details


def artifacts():
    cfg = protocol()["quantum"]
    orders = list(schedules(*cfg["orders"]))
    routed, details = routed_measurements()
    return ({"orders": orders, "dimension": cfg["dimension"], "tolerance": cfg["tolerance"],
             "inverse": inverse_matrix_audit(orders), "calibration": calibrations(orders),
             "routed": routed}, {"M7-ticks.json.gz": canonical(details)})

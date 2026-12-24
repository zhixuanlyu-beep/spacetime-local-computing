"""Check actual local tick rates, payload preservation and schedule independence."""
from itertools import product
from math import comb

from .evidence import canonical
from .geometry import CapacityError, DIRECT, Lane, Router, Snapshot, pack, paths_for, unpack
from .logic import bit_rows
from .protocol import protocol


def traffic(a, b, n):
    """Exhaust through two meetings. Four meetings use cyclic, nonconstant traffic."""
    choices = tuple(product(bit_rows(a), bit_rows(b)))
    if n <= 2:
        yield from product(choices, repeat=n)
    else:
        for j in range(len(choices)):
            yield tuple(choices[(j + k) % len(choices)] for k in range(n))


def experiment(router, frames, policies):
    start = router.start(frames)
    lengths = [len(p) for p in router.paths]
    expected = Snapshot(tuple(Lane(path[0], len(path) * len(frames) % 4,
                                   ((),) * len(path), (), tuple(f[i] for f in frames))
                              for i, path in enumerate(router.paths)))
    proof = router.explore(start, expected)
    if router.explore(expected, start, True) != proof:
        raise ValueError("routing reachability changed in reverse")
    if proof["orders"] != comb(sum(lengths), lengths[0]) ** len(frames):
        raise ValueError("incomplete order inventory")
    runs = {}
    for p, inv in zip(policies, policies[1:] + policies[:1]):
        end, log = router.run(start, p)
        restored, back = router.run(end, inv, True)
        if end != expected or restored != start:
            raise ValueError("routed state or payload mismatch")
        counts = tuple(sum(row["event"] == c for row in log) for c in "AB")
        if counts != tuple(n * len(frames) for n in lengths):
            raise ValueError("bad tick count")
        runs[p] = {"ticks": counts, "trace": log, "inverse_policy": inv, "back": back}
    return {"inputs": frames, "delivered": [a.delivered for a in expected.lanes],
            "proof": proof, "runs": runs}


def controls():
    # An information-losing projection, included only to exhibit the collision.
    forgotten = {}
    full = []
    blocked = []
    restricted = Router(paths_for(2, 1), capacity=0)
    for bits in bit_rows(2):
        packet = pack(bits)
        if unpack(packet, 2) != bits:
            raise ValueError("failed bridge")
        full.append([packet.head, packet.edges])
        forgotten.setdefault(packet.head, []).append(bits)
        try:
            restricted.run(restricted.start(((bits, (0,)),)), "fifo")
        except CapacityError:
            blocked.append(bits)
    if len(set(map(canonical, full))) != 4 or len(blocked) != 2:
        raise ValueError("insensitive buffer control")
    return {"distinguishable": full, "forced_drop_collisions": list(forgotten.values()),
            "zero_capacity_rejected": blocked}


def artifacts():
    config = protocol()
    spec = config["geometry"]
    summaries, archive = {}, {}
    for a, b in product(spec["arm_lengths"], repeat=2):
        router = Router(paths_for(a, b), spec["aux_capacity"])
        for n in spec["meetings"]:
            key = f"{a}-{b}/{n}"
            rows = [experiment(router, frames, config["schedules"]) for frames in traffic(a, b, n)]
            archive[key] = rows
            sample = rows[0]
            trace = sample["runs"]["fifo"]["trace"]
            peaks = [max(sum(e != DIRECT for e in r["links"]) for r in row["runs"]["fifo"]["trace"])
                     for row in rows]
            summaries[key] = {"cases": len(rows), "ticks": sample["runs"]["fifo"]["ticks"],
                              "proof_per_case": sample["proof"], "peak_aux_both_arms": max(peaks),
                              "clock_readings": [s["clocks"] for s in trace if s["event"] == "pack"],
                              "trace_id": key + "/0"}
    return ({"layouts": summaries, "controls": controls()},
            {"M6-routes.json.gz": canonical(archive)})

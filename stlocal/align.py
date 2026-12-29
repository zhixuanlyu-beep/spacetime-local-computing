"""M60 follow-up. A fixed list of sites for every word in an entrance subspace.

Run with --write only to refresh the supplementary files. The default compares
all records and never writes into the checkout.
"""
import argparse
from collections import Counter
import gzip
from hashlib import sha256

from .common_pulses import pulse
from .edition import spec
from .evidence import canonical, check, parse
from .m60 import conditions
from .protocol import ROOT
from .return_hardware import certify, script
from .stream_law import predict, samples
from .stream_ring import StreamRing

PIN = "e7b1ed7e9406955331e2cf47565a56d9fd10f810f5cf94c288e938171cbae3f8"
RAW = ROOT/"benchmarks/M60-align.json.gz"
SUMMARY = ROOT/"benchmarks/M60-align.json"


def sweep(ring, word, high=False):
    """One address per site. Only the initial polarities are input."""
    if not 0 <= word < 1 << (ring.s-1):
        raise ValueError("all fast exterior polarities must be zero")
    board = ring.rim.board
    slow = board.path_order(board.seed(word), ring.slow, high)
    a, b = ring.regions
    return (*ring.fast, a.middle, b.middle, *slow, a.center, b.center)


def boundary(ring, start):
    """The slow edges that initially carry zero, including the B endpoint."""
    return [i for i in range(1, ring.s+1) if not ((start.black >> i) & 1)]


def trial(ring, start, order):
    # Raw row: kind, pulse number, site (-1 for arrival), active steps,
    # first slow delay discrepancy (0 if none). For a failed run do not
    # reinterpret a backward pulse as a wait.
    p = predict(ring, start)
    vacant = boundary(ring, start)
    stationary = set(range(1, ring.s))-set(vacant)
    history = [0]*len(vacant)
    state, k, actions = start, [0]*ring.n, 0
    discrepancy, ordinal = 0, 0
    for i in range(p.length):
        for x in order:
            ordinal += 1
            dst, sign = pulse(ring, state, x)
            if sign == -1:
                return ["reverse", ordinal, x, actions, discrepancy]
            if sign:
                if x in (ring.fast[0], ring.fast[-1]):
                    samples(ring, state, x, p, k)
                actions += 1
                k[x] += 1
            state = dst
        history = history[1:]+[int(p.extra[1][i])]
        if (not state.black & 1 or any(not (state.black >> j) & 1 for j in stationary)
                or [(state.black >> j) & 1 for j in vacant] != history):
            discrepancy = discrepancy or i+1
    hand = (p.length % 4 + 4*(p.visits % 4))*17
    if state != start._replace(hands=hand) or tuple(k) != p.quotas:
        return ["end", ordinal, -1, actions, discrepancy]
    for x in reversed(order*p.length):
        state, sign = pulse(ring, state, x)
        if sign == 1:
            raise ArithmeticError("reverse instruction advanced")
    if state != start:
        raise ArithmeticError("inverse word failed")
    return ["return", ordinal, -1, actions, discrepancy]


def layouts(cfg):
    for key, settings in cfg["suite"].items():
        ss = settings["s"]
        for s in (ss if isinstance(ss, list) else [ss]):
            for t in settings["t"]:
                for w in range(1 << (s-1)):
                    if key in ("canonical", "long") and w != 0:
                        continue
                    if key == "aligned" and (s == 3 or s-w.bit_count() != 3):
                        continue
                    if key == "misaligned" and s-w.bit_count() == 3:
                        continue
                    yield key, s, t, w


def inputs(key, t):
    n = t-1
    if key == "long":
        return ["0"*n, "1"*n, "1"+"0"*(n-1), ("10"*n)[:n], "0"*(n-1)+"1"]
    return (format(i, f"0{n}b") for i in range(1 << n))


def joint_experiment():
    """Use the new sequence with the *original* pulse and interferometer."""
    p = spec("M60")["panel"]
    r = StreamRing(3, 4)
    sites = sweep(r, 0)*(r.t+5)
    plan = {"combined": dict(status="found", sites=sites)}
    devices = {}
    for name, key in (("normal", "basis"), ("blind", "blocked"),
                      ("clock", "basis"), ("blind_clock", "blocked")):
        program = script(r, 0, p[key], plan, key == "blocked")
        devices[name] = certify(r, 0, p["basis"], p[key], program, name.endswith("clock"))
    cfg = spec("M60")
    measurements = {f"{h}/{k}": conditions(devices, k, h)
                    for h in cfg["hands"] for k in cfg["phases"]}
    return dict(devices=devices, experiments=measurements)


def build():
    data = (ROOT/"experiments/m60_align.json").read_bytes()
    if sha256(data).hexdigest() != PIN:
        raise ValueError("changed M60 alignment design")
    cfg = parse(data)
    physical, totals = {}, {}
    for key, s, t, w in layouts(cfg):
        ring = StreamRing(s, t)
        orders = [sweep(ring, w, high) for high in (False, True)]
        group = totals.setdefault(key, Counter())
        group["layouts"] += 1
        group["different_orders"] += orders[0] != orders[1]
        cases = []
        complete = True
        for bits in inputs(key, t):
            state = ring.entrance(w, bits)
            readings = [trial(ring, state, o) for o in orders]
            group["inputs"] += 1
            for kind, issued, _, active, error in readings:
                group[kind] += 1
                if error:
                    group["delay_error"] += 1
                if kind == "return":
                    group["actions"] += active
                    group["idles"] += issued-active
                else:
                    complete = False
            if readings[0] != readings[1]:
                group["different_outcomes"] += 1
            cases.append([bits, *readings])
        if complete:
            group["universal"] += 1
        physical[f"{s}/{t}/{w}"] = dict(group=key, orders=orders, rows=cases)
    raw = canonical(dict(physical=physical, joint=joint_experiment()))
    return dict(registration=PIN, totals=totals, sha256=sha256(raw).hexdigest()), raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    summary, raw = build()
    if args.write:
        import json
        SUMMARY.write_text(json.dumps(summary, indent=2, sort_keys=True)+"\n")
        RAW.write_bytes(gzip.compress(raw, mtime=0))
    else:
        check(parse(SUMMARY.read_bytes()), summary)
        if gzip.decompress(RAW.read_bytes()) != raw:
            raise ValueError("inconsistent alignment archive")
    print("M60 matched delays", summary["totals"])


if __name__ == "__main__":
    main()

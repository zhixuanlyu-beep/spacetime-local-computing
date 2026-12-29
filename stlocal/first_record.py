"""Retrospective M52 experiment. Forecast only the first visit, replay any prefix."""
from collections import Counter
import gzip
from hashlib import sha256
from itertools import product
import json

from .chamber_field import Setting
from .coherent_pulse import weight
from .detector_runs import geometries
from .edition import spec
from .evidence import canonical, parse
from .issuer_checks import POLICIES, choose, front
from .local_issuer import Issuer
from .protocol import ROOT
from .pulse_order import SHARED
from .record_station import apply, effect, incident

PROTOCOL = "69a8ebb453dd3ca502680a73d985adbe548d5e2d262d08dfb340b074010b11f0"
SWITCH = {"zero": 0, "plus": 1, "minus": -1}


def law(t, fast_word, i, switch):
    """Indices 0 and t−1 are endpoints. The low bit touches endpoint zero."""
    if t < 4 or not 0 < i < t-1 or not 0 <= fast_word < 1 << (t-1) or switch not in SWITCH:
        raise ValueError("invalid chain or switch")
    left = int(not fast_word & ((1 << i)-2))
    right_mask = (1 << (t-2))-(1 << i)
    right = int(fast_word & right_mask == right_mask)
    if not (left or right):
        return [0, 0, 0, 0, 1]
    w = SWITCH[switch] if fast_word >> (t-2) else 1
    return [left, right, 0, -left*right*w, 2]


def input_column(ring, seed, clock, arm, switch, tag=False):
    packet = incident(ring, seed, clock, arm, tag)
    sign = SWITCH[switch]
    if sign:
        for field in packet.values():
            field.update({v | 2: (a*sign, b*sign) for v, (a, b) in field.items()})
    return packet


def online(board, seed, x, clock, q, switch, policy, visits=1, *, tag=False, mix=True):
    """Two input columns, no schedule supplied. Reverse budget is a pulse histogram."""
    ring = board.ring
    if x not in ring.swaps or type(visits) is not int or visits < 1 or switch not in SWITCH:
        raise ValueError("invalid station, horizon or switch")
    start = board.entrance(ring.entrance(seed))
    mode = Setting(q)
    columns = [input_column(ring, seed, clock, arm, switch, tag) for arm in (0, 1)]
    base = weight(columns[0])
    current, tokens = columns, start
    budget = Counter()
    forwards, backwards, hits = [], [], []
    # The host may stop after reading D. It never supplies a trigger to the station.
    for k in range(1, 100*ring.n*(visits+1)):
        pulse, tokens = choose(board, tokens, policy)
        budget[pulse] += 1
        forwards.append(pulse)
        updates = [apply(ring, packet, pulse, 0, mode, x, mix) for packet in current]
        current = [p for p, _ in updates]
        if updates[0][1] != updates[1][1]:
            raise ArithmeticError("inconsistent power")
        base <<= updates[0][1]
        if pulse == (x, SHARED):
            for packet in current:
                front(board, 0, tokens, packet)
            hits.append((k, effect(*current, base)))
            if len(hits) == visits:
                break
    else:
        raise OverflowError("issuer did not deliver")
    other = POLICIES[POLICIES.index(policy) ^ 1]
    for _ in range(sum(budget.values())):
        pulse, tokens = choose(board, tokens, other, budget)
        budget[pulse] -= 1
        backwards.append(pulse)
        current = [apply(ring, packet, pulse, 0, mode, x, mix, True)[0] for packet in current]
    if current != columns or tokens != start or any(budget.values()):
        raise ArithmeticError("online replay failed")
    return hits, forwards, backwards


def protocol():
    data = (ROOT/"experiments/m52_first.json").read_bytes()
    cfg = parse(data)
    if (sha256(data).hexdigest() != PROTOCOL or cfg["interventions"] != SWITCH
            or sha256((ROOT/"results/M52.json").read_bytes()).hexdigest() != cfg["primary_sha256"]):
        raise ValueError("modified primary or protocol")
    return cfg


def experiment():
    cfg = protocol()
    main = spec("M52")
    raw = gzip.decompress((ROOT/"results/M52-records.json.gz").read_bytes())
    doc = parse((ROOT/"results/M52.json").read_bytes())
    if sha256(raw).hexdigest() != doc["raw_sha256"]["M52-records.json.gz"]:
        raise ValueError("modified measurements")
    archive = parse(raw)
    cases = {}
    counts, responses = Counter(), Counter()
    prep = main["preparation"]
    for key, ring, seed, x in geometries(main["geometry"]):
        board = Issuer(ring, 0)
        fast = seed >> (ring.board.s-1)
        i = ring.fast.index(x)
        items = {}
        for clock, q, switch in product(prep["clocks"], prep["q"], SWITCH):
            want = law(ring.board.t, fast, i, switch)
            if switch == "zero" and archive[key]["effects"][f"{clock}/{q}"]["scatter"][0] != want:
                raise ValueError(("primary disagrees", key, clock, q, want))
            outcomes = []
            for policy in cfg["policies"]:
                hits, path, back = online(board, seed, x, clock, q, switch, policy)
                if hits[0][1] != want:
                    raise ValueError(("first-visit counterexample", key, clock, q, switch, policy, hits, want))
                counts["different_inverse"] += path[::-1] != back
                counts["columns_recovered"] += 2
                counts["runs"] += 1
                outcomes.append([len(path), sha256(canonical([path, back])).hexdigest()])
            counts["unequal_work"] += outcomes[0][0] != outcomes[1][0]
            counts["conditions"] += 1
            responses[switch] += bool(want[3])
            items[f"{clock}/{q}/{switch}"] = [want, outcomes]
        cases[key] = items
    return {"protocol": PROTOCOL, "devices": len(cases), "counts": dict(counts),
            "responses": dict(responses), "ordered_runs_sha256": sha256(canonical(cases)).hexdigest()}


def main():
    print(json.dumps(experiment(), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

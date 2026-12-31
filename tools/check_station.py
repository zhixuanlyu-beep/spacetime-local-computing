"""M67 check with no simulator imports. Derive responses from the M66 columns."""
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def raw(folder, name):
    payload = gzip.decompress((ROOT/folder/name).read_bytes())
    stage = name.split("-")[0] if folder == "results" else "M67-timing"
    note = json.loads((ROOT/folder/(stage+".json")).read_bytes())
    signature = note["raw_sha256"][name] if folder == "results" else note["sha256"]
    require(sha256(payload).hexdigest() == signature, "invalid payload")
    return json.loads(payload)


def partial(state):
    # M66 indices contain high bit B, then D, then three memory bits.
    # This uses Python integers even when the squared norms exceed 2**53.
    entries = defaultdict(lambda: [0, 0])
    for i, (a, b) in state.items():
        for j, (x, y) in state.items():
            if i >> 4 == j >> 4:
                p = entries[i & 15, j & 15]
                p[0] += a*x+b*y
                p[1] += b*x-a*y
    return entries


def reference(row, a, offset, retain):
    columns = [{i: (x, y) for i, x, y in v} for v in row["vectors"]]
    full, split = {}, {}
    if not offset:
        full = split = columns[a]
    else:
        for b, column in enumerate(columns):
            sign = 1 if a == b else -1
            for i, (x, y) in column.items():
                p, q = full.get(i, (0, 0))
                full[i] = p+x-sign*y, q+y+sign*x
                split[i+32*b] = x-sign*y, y+sign*x
    one = partial(full)
    two = partial(split) if retain else one
    total = sum(x*x+y*y for x, y in full.values())
    w = sum(v[0] for (i, j), v in two.items() if i == j and i & 8)
    delta = 0
    for key in one.keys() | two.keys():
        x, y = one[key]
        p, q = two[key]
        delta += (p-x)**2+(q-y)**2
    return {"d": Fraction(w, total), "distance": Fraction(delta, total**2),
            "z": Fraction(1, 2) if offset and retain else Fraction(int(retain)*a),
            "fidelity": Fraction(1, 2) if offset and retain else Fraction(1),
            "dirty": Fraction(0), "c": Fraction(1)}


def path_check(body, order, back, width):
    require(sorted(order) == list(range(len(body))), "not a permutation")
    progress = [-1]*width
    for index in (reversed(order) if back else order):
        for port in body[index][1:]:
            require(index > progress[port], "overtake on a shared wire")
            progress[port] = index


def timing(data, clocks, counts):
    guards = data["banks"]["shared"]["front_bits"]
    for name, item in clocks.items():
        sequence = item["gates"]
        require(len(sequence) == item["bill"]["forward"], "wrong work")
        codes = item["orbit"]
        require(len(codes) == len(set(codes)) == 24, "period")
        for phase in range(24):
            bits = [(codes[phase] >> i) & 1 for i in range(item["bill"]["state"]+item["bill"]["scratch"])]
            active = []
            for op, *ports in sequence:
                if op == "pass":
                    if bits[ports[0]]:
                        active.append(ports[1:])
                elif op == "SWAP":
                    i, j = ports
                    bits[i], bits[j] = bits[j], bits[i]
                elif op in ("X", "CX", "CCX"):
                    bits[ports[-1]] ^= int(all(bits[i] for i in ports[:-1]))
                else:
                    require(op == "record", "unexpected gate")
            wanted = [[i, g] for i, mask in enumerate(guards) if mask & (1 << phase)
                      for g in range(len(data["banks"]["shared"]["paths"][i]))]
            require(active == wanted, name)
            require(sum(b << i for i, b in enumerate(bits)) == codes[(phase+1) % 24], "shift")
            counts["timer_transitions"] += 1


def audit():
    rows = raw("results", "M66-advice.json.gz")["3"]["contexts"]
    data = raw("results", "M67-station.json.gz")
    extra = raw("benchmarks", "M67-timing.json.gz")
    counts = Counter()
    for key, circuits in data["compiled"].items():
        r = 3 if key == "whole" else int(key)
        for circuit in circuits:
            body = circuit["gates"]
            require(all(r+1 not in g[1:] and len(g) <= 4 for g in body), "unauthorized access")
            for path, undo in circuit["orders"]:
                path_check(body, path, False, r+4+circuit["scratch"])
                path_check(body, undo, True, r+4+circuit["scratch"])
                counts["gate_schedules"] += 2
    for key, trace in data["logical"].items():
        mode, sector, label, axis = key.split("/")
        u, a, offset = map(int, (sector, label, axis))
        bank_id = ("known"+str((u+int(mode == "wrong")) % 4)
                   if mode in ("known", "wrong") else mode)
        bank = data["banks"][bank_id]
        visits = 0
        for i, event in enumerate(trace):
            tick = i % 24
            lanes = [k for k, v in enumerate(bank["front_bits"]) if v & (1 << tick)]
            visits += len(lanes)
            live = sum(len(bank["paths"][k]) for k in lanes)
            overhead = 3+23*len(bank["paths"])
            fee = event["fee"]
            require(event["m"] == i+1 and event["calls"] == visits and
                    fee["on"] == live and fee["calls"] == len(lanes) and
                    fee["steps"] == overhead+live+fee["idle"] ==
                    overhead+sum(map(len, bank["paths"])), "accounting")
            counts["ledger"] += 1
            if mode in ("early", "wrong"):
                continue
            expect = reference(rows[u*24+tick], a, offset, visits & 1)
            require(event["exact"] and all(Fraction(*event[k]) == v for k, v in expect.items()), key)
            counts["coherent"] += 1
    for sample in data["physical"]:
        for series in sample["runs"]:
            if sample["absent"]:
                require(not series["stops"] and not series["work"], "no marker")
                continue
            a, offset = divmod((sample["j"]-sample["u"]) % 4, 2)
            source = data["logical"]["{}/{}/{}/{}".format(sample["mode"], sample["u"], a, offset)]
            subtotal = 0
            for i, stop in enumerate(series["stops"]):
                subtotal += stop["charge"]["steps"]
                require(subtotal == stop["receiver_steps"] and
                        stop["O"] == (i+1)*(9+sample["layout"]), "physical cut")
                if sample["c"]:
                    require(all(source[i][k] == v for k, v in stop["read"].items()), "trajectory")
                else:
                    require(stop["read"]["z"] == [1, 1] and stop["read"]["dirty"] == [0, 1], "control")
                counts["physical"] += 1
    timing(data, extra["clocks"], counts)
    for phase in range(24):
        failures = False
        for u in range(4):
            for a in (0, 1):
                trial = extra["shifts"][f"{phase}/{u}/{a}"]
                failures |= bool(trial["misses"])
                counts["error_then_restoration"] += int(trial["end"] and bool(trial["misses"]))
                if phase in (0, 1):
                    mode = "shared" if phase == 0 else "early"
                    path = data["logical"][f"{mode}/{u}/{a}/0"]
                    require(trial["misses"] == [x["m"] for x in path if x.get("action") is False],
                            "incorrect missed operation")
        require(failures == bool(phase), "alignment diagnosis")
    return dict(counts)


if __name__ == "__main__":
    print("M67 independent audit OK", audit())

"""M71. Forward interval packing independent of the backward cache optimization."""
from collections import Counter
from functools import lru_cache
import gzip
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path, digest=None):
    blob = (ROOT/path).read_bytes()
    if path.endswith(".gz"):
        blob = gzip.decompress(blob)
    if digest:
        require(sha256(blob).hexdigest() == digest, path)
    return json.loads(blob)


def size(word):
    return sum(1+(i+2)*(v-1) for i, v in enumerate(word) if v)


@lru_cache(None)
def links(capacity, k):
    """Each request closes an old interval and starts a new one for key k only."""
    allowed = list(product(range(3), range(3), range(3), range(3), range(2)))
    pool = {state: i for i, state in enumerate(allowed) if size(state) <= capacity}
    return {i: [(pool[new], new[k]) for v in range(3)
                if (new := state[:k]+(v,)+state[k+1:]) in pool] for state, i in pool.items()}


def optimum(cards, capacity, rent):
    """Install-at-use only. Any idle downgrade can move to the opening endpoint."""
    after = {}
    arcs = []
    cold = 0
    for slot in reversed(range(len(cards))):
        k, c, q = cards[slot]
        cold += c+q["P"]+q["live"]
        values = [0]
        if k in after:
            j, payout = after[k]
            distance = j-slot
            cert = payout-2-distance*(1+rent)
            values.append(cert)
            if q["P"]:
                values.append(cert+q["P"]-distance*rent*q["g"])
        after[k] = slot, c
        arcs.append((k, values))
    frontier = {0: 0}
    for k, values in reversed(arcs):
        table = links(capacity, k)
        costs = {}
        for entering, saved in frontier.items():
            for leaving, level in table[entering]:
                if level < len(values):
                    total = saved+values[level]
                    if total > costs.get(leaving, -1):
                        costs[leaving] = total
        frontier = costs
    require(set(frontier) == {0}, "unclosed interval")
    return cold-frontier[0]


def prices(item, log, domain, cut):
    """Reconstruct calibration and live tariff from the physical source."""
    n, mask = map(int, item["instrument"].split("/"))
    k = mask.bit_count()
    w = (8*n).bit_length()
    dist = sum(n-i for i in range(n) if mask >> i & 1)
    active = mask | (1 << n)
    # Per controlled +1 on a w-bit word, 3w-4 gates in the paid ripple.
    prep = (n*(2*n+1)+10*n+2*dist+2*k+4*w+8+(active & (active >> 1)).bit_count()
            +k+k*(3*w-4)+k+1)
    require(item["R"] == prep, "adapter tariff")
    pairs = domain["device"]["pairs"]
    require(item["pairs"] == pairs, "wrong calibration alphabet")
    if item["parity"] is not None:
        mask = domain["calibration"]["masks"][0]
        a = mask.bit_count()
        g = a+1
        require(item["parity"] == mask and g == item["g"], "parity length")
        # Probe all 32 standalone rows twice. Each service has |pairs|
        # addresses and eight tests, both directions, with lane costs.
        fixed = 16*len(pairs)+64*a+16*len(pairs)*5*(6+g)
        fixed += (16+7*a)+(19+7*g)+(21+7*g)
        require(item["P"] == 19+7*g and item["live"] == prep+1+2*(g+6), "live tap")
    else:
        fixed = 15*len(pairs)
        require(not domain["calibration"]["masks"] and not item["P"] and not item["live"],
                "invalid refusal")
    require(fixed == item["fixed"], ("setup", fixed, item["fixed"]))
    for tape in log:
        shots = tape["shots"]
        if cut:
            span = {0}
            for letter in shots:
                require(len(span) < len(pairs), "late calibration")
                span |= {p ^ letter for p in span}
            require(sorted(span) == pairs, "incomplete rank")
        else:
            require(sorted(set(shots)) == pairs and shots[-1] not in shots[:-1], "calibration stop")
        require((tape["sample"] in pairs if item["P"] else tape["sample"] is None), "tap")
        require(tape["C"] == fixed+(prep+5)*len(shots), "calibration toll")


def audit(cut=False):
    doc = read("results/M71.json")
    spec = read("experiments/m71.json", doc["protocol"])
    name = "M71-bindings.json.gz"
    data = read("results/"+name, doc["raw_sha256"][name])
    packs = read("experiments/m71_tapes.json.gz", doc["result"]["tapes"])
    if cut:
        meta = read("benchmarks/M71-anytime.json")
        new = read("benchmarks/M71-anytime.json.gz", meta["sha256"])
        data["scenarios"] = new["replay"]
        for cohort, tape in packs.items():
            next_tape = new["tapes"][cohort]
            require(next_tape["orders"] == tape["orders"], "unpaired demands")
            for old, alt in zip(tape["visits"], next_tape["visits"], strict=True):
                for a, b in zip(old, alt, strict=True):
                    require(a["sample"] == b["sample"] and a["shots"][:len(b["shots"])] == b["shots"],
                            "different live call or fabricated calibration")
        packs = new["tapes"]
    former = read("results/M70-signs.json.gz", spec["primary"])
    for task in packs.values():
        for item, log in zip(task["tasks"], task["visits"], strict=True):
            prices(item, log, former["instruments"][item["instrument"]], cut)
    pool = data["states"]
    require(len(set(map(tuple, pool))) == len(pool) == 162, "state inventory")
    stats = Counter()
    for key, st in data["scenarios"].items():
        tag, mode, n, b, r = key.split("/")
        n, b, r = int(n), int(b), int(r)
        source = packs[tag]
        stream, tasks = source["orders"][mode], source["tasks"]
        seen, jobs = Counter(), []
        for i in stream[:n]:
            price = source["visits"][i][seen[i]]["C"]
            seen[i] += 1
            jobs.append((i, price, tasks[i]))
        optimum_cost = optimum(jobs, b, r)
        stats["packing"] += 1
        for strategy, record in st["runs"].items():
            last, fee, used, refused = pool[0], 0, 0, 0
            for (i, setup, task), pos in zip(jobs, record["path"], strict=True):
                state = pool[pos]
                require(size(state) <= b and all(state[j] <= last[j] for j in range(5) if j != i),
                        "invalid cache transition")
                charge = (setup if not last[i] else 0)+(task["P"] if last[i] < 2 else 0)
                fee += task["live"]+charge+size(state)*r+sum(map(bool, state))+2*int(bool(state[i]))
                used += int(last[i] > 0)
                refused += int(task["parity"] is None)
                last = state
            actual = record["bill"]
            require(not any(last) and (fee, used, refused) ==
                    (actual["total"], actual["proof_hits"], actual["refused"]), "unpaid job")
            require(fee >= optimum_cost, "below feasible bound")
            if strategy == "oracle":
                require(fee == optimum_cost, (key, fee, optimum_cost))
            stats["steps"] += n
        savings, denom = st["break_even"]
        require((savings, denom) == (st["runs"]["cold"]["bill"]["total"]-optimum_cost, n),
                "hint break-even")
    return dict(stats)


if __name__ == "__main__":
    print("M71 independent interval optimization", audit())
    print("M71 with a rank certificate", audit(True))

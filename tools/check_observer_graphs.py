"""Re-evaluate all M37 raw instructions without project imports."""
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def require(ok, label):
    if not ok:
        raise ValueError("circuit mismatch: "+label)


def load(name, digest):
    raw = gzip.decompress((ROOT / name).read_bytes())
    require(sha256(raw).hexdigest() == digest, name)
    return json.loads(raw)


def bits(x, size):
    return [(x >> j) & 1 for j in range(size)]


def equation(source, gate, mask):
    *control, y = gate[1:]
    if gate[0] == "X":
        source[y] ^= mask
    elif gate[0] == "CX":
        source[y] ^= source[control[0]]
    elif gate[0] == "CCX":
        source[y] ^= source[control[0]] & source[control[1]]
    else:
        raise ValueError("unknown instruction")


def audit(raw, machine, den):
    data = raw["checks"]
    word, order = raw["word"], raw["numbering"]
    k = (len(machine)-1).bit_length()
    start = 1+data["temporary"]
    acc = start+k
    bits_per_bin = den.bit_length()
    width = acc+len(machine[0][0])*bits_per_bin
    require(width == data["wires"] and k == data["state"], "width")
    require(sorted(order) == list(range(len(machine))) and order[0] == 0, "labeling")
    clock = [0]*width
    for g in word:
        require(g[0] == ("X", "CX", "CCX")[len(g)-2], "arity")
        require(len(set(g[1:]))+1 == len(g) and g[-1] != 0, "distinct ports and retained drive")
        require(all(0 <= w < width for w in g[1:]), "wire")
        require(all(w < acc for w in g[1:-1]), "dirty output feeds circuit")
        h = 1+max(clock[w] for w in g[1:])
        for w in g[1:]:
            clock[w] = h
    require(max(clock) == data["depth"] and len(word) == data["gates"], "work and depth")
    require(width+sum(len(g)-1 for g in word) == data["contacts"], "contacts")
    numerator = []
    for row, _, _ in machine:
        parts = [den*v for v in row]
        require(all(x % sum(row) == 0 for x in parts), "denominator")
        numerator.append([z for x in parts for z in bits(x//sum(row), bits_per_bin)])
    require(sum(numerator[0]) == data["preparation_x"], "preparation")
    base, target = [0]*width, [0]*width
    used = 0
    for s in range(1 << k):
        for u in (0, 1):
            pad = bits((s*257+u*71) ^ 0xaaaa, width-acc)
            before = [u]+[0]*data["temporary"]+bits(s, k)+pad
            after = before.copy()
            if s < len(machine):
                z = order[s]
                following = machine[z][1+u]
                after[start:acc] = bits(order.index(following), k)
                for j in range(width-acc):
                    after[acc+j] ^= numerator[z][j] ^ numerator[following][j]
            for j in range(width):
                base[j] |= before[j] << used
                target[j] |= after[j] << used
            used += 1
    live = base.copy()
    for g in word:
        equation(live, g, (1 << used)-1)
    require(target == live, "numerical gate output")
    for g in word[::-1]:
        equation(live, g, (1 << used)-1)
    require(base == live, "reverse")
    return used


def predict_factorization(table, den):
    """Plain and shared counts from subset supports alone, before gate synthesis."""
    k = (len(table)-1).bit_length()
    padded = 1 << k
    reading = [sum(((v*den)//sum(bins)) << (j*den.bit_length()) for j, v in enumerate(bins))
               for bins, _, _ in table]+[0]*(padded-len(table))
    move, undo = [], []
    for bit in (1, 2):
        permutation = [row[bit] for row in table]+list(range(len(table), padded))
        move.extend(z | ((reading[z] ^ reading[j]) << k) for j, z in enumerate(permutation))
        undo.extend(permutation.index(i) for i in range(padded))
    plain = shared = 3*k
    for values in (move, undo):
        prefixes = set()
        for mask in range(2*padded):
            sub = mask
            coefficient = values[0]
            while sub:
                coefficient ^= values[sub]
                sub = mask & (sub-1)
            count = coefficient.bit_count()
            wires = tuple(i for i in range(k+1) if (1 << i) & mask)
            plain += count*(1+2*max(0, len(wires)-2))
            shared += count
            if count:
                prefixes.update(wires[:d] for d in range(2, len(wires)))
        shared += 2*len(prefixes)
    return plain, shared


def main():
    cfg = json.loads((ROOT / "experiments/m37.json").read_bytes())
    main = json.loads((ROOT / "results/M37.json").read_bytes())
    obs = load("benchmarks/M34-observers.json.gz", cfg["observers_sha256"])
    material = load("results/M34-pulses.json.gz", cfg["pulses_sha256"])
    data = load("results/M37-circuits.json.gz", main["raw_sha256"]["M37-circuits.json.gz"])
    stats = Counter()
    for view, entries in data["views"].items():
        done = set()
        for name, record in entries.items():
            table = obs["devices"][name][view]
            expected = predict_factorization(table, cfg["views"][view][1])
            actual = tuple(len(record["circuits"]["bfs/"+mode]["word"]) for mode in ("plain", "shared"))
            require(expected == actual, "cost identity")
            stats["exact_savings"] += actual[0]-actual[1]
            for alt, labels in record["settings"].items():
                other = obs["devices"][alt][view]
                require(sorted(labels) == list(range(len(other))) and labels[0] == 0, "settings")
                require(alt not in done, "duplicated assignment")
                done.add(alt)
                for j, k in enumerate(labels):
                    row, a, b = table[j]
                    require([row, labels[a], labels[b]] == other[k], "not isomorphic")
            for candidate in record["circuits"].values():
                stats["codes"] += audit(candidate, table, cfg["views"][view][1])
                stats["graphs"] += 1
        require(done == set(obs["devices"]), "missing setting")
        stats["settings"] += len(done)
    for name, item in data["campaign"].items():
        table = obs["devices"][name]["joint"]
        require(set(item["runs"]) == set(material["optics"]), "drive list")
        for word, run in item["runs"].items():
            state = 0
            weights = material["optics"][word]["devices"][name]["weights"]
            for symbol, (j, value), wanted in zip(word, run["cuts"], weights, strict=True):
                state = table[state][1+int(symbol)]
                require(j == state and all(((value >> (4*i)) & 15)*sum(wanted) == 8*w
                                           for i, w in enumerate(wanted)), "port trajectory")
                stats["observations"] += 1
    print("Observer circuits verified", dict(stats))


if __name__ == "__main__":
    main()

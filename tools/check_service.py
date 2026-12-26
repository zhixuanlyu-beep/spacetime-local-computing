"""Independent M26 audit. Uses the standard library and archived words only."""
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
from random import Random

ROOT = Path(__file__).resolve().parents[1]


def same(actual, expected):
    if actual != expected:
        raise ValueError(f"independent reconstruction differs: {str(actual)[:90]} vs {str(expected)[:90]}")


def load_records():
    doc = json.loads((ROOT/"results/M26.json").read_bytes())
    data = (ROOT/"experiments/m26_prefix.json").read_bytes()
    same(sha256(data).hexdigest(), doc["result"]["seal"])
    name = "M26-service.json.gz"
    raw = gzip.decompress((ROOT/"results"/name).read_bytes())
    same(sha256(raw).hexdigest(), doc["raw_sha256"][name])
    return json.loads(data), json.loads(raw), doc["result"]


def word(recipe, inputs, target):
    same(len(inputs), recipe["inputs"])
    initial = inputs+[0]*recipe["scratch"]+[target]
    bits = initial.copy()
    for op, *w in recipe["word"]:
        same(len(w), {"X": 1, "CX": 2, "CCX": 3}[op])
        same(len(set(w)), len(w))
        if not all(0 <= i < len(bits) for i in w):
            raise ValueError("invalid local socket")
        if all(bits[i] for i in w[:-1]):
            bits[w[-1]] ^= 1
    same(bits[:-1], initial[:-1])
    return bits[-1]


def commands(plan):
    return plan+plan[-2::-1]


def all_rows(material, truth):
    same(len(material["tape"]), len(truth))
    for plan, table in zip(material["tape"], truth):
        for row in range(128):
            frame = list(map(int, f"{row >> 1:06b}"))+[0]*(len(plan)-1)+[row & 1]
            expected = frame.copy()
            expected[-1] ^= (table >> (row >> 1)) & 1
            for key, ports, _ in commands(plan):
                same(len(set(ports)), len(ports))
                data = [frame[j] for j in ports[:-1]]
                y = ports[-1]
                frame[y] = word(material["recipes"][key], data, frame[y])
            same(frame, expected)
    return 128*len(truth)


def tariff(r):
    gates = len(r["word"])
    width = r["inputs"]+r["scratch"]+1
    wires = sum(len(g)-1 for g in r["word"])
    same(gates, r["gates"])
    same(wires, r["contacts"])
    return (gates, 1+3*gates+2*wires+3*width, 1+2*(r["inputs"]+1)+gates+width)


def all_sets(prices, demand, banned=()):
    """Enumerate every subset of requested keys, with no pruning by profit."""
    keys = sorted(set(demand)-set(banned))
    if len(keys) > 20:
        raise ValueError("beyond the small diagnostic domain")
    calls = sum(demand.values())
    totals = {c: (0, 0, ()) for c in (31, 62, 124)}

    def visit(i, group, sites, extra):
        if i == len(keys):
            for cap, best in totals.items():
                if sites <= cap:
                    totals[cap] = min(best, (extra+(calls if group else 0), sites, group))
            return
        visit(i+1, group, sites, extra)
        k = keys[i]
        size, cost, _ = prices[k]
        visit(i+1, group+(k,), sites+size, extra+calls+cost*(1-demand[k]))

    visit(0, (), 0, 0)
    return totals


def bill(case, key_tape, parent, prices, outputs):
    keep = set(case["keep"])
    tags = [int(k in keep) for k in key_tape]
    installs = Counter(k for k in key_tape if k not in keep)
    installs.update(keep)
    checkouts = sum(n*prices[k][1] for k, n in installs.items())
    calls = sum(prices[k][2] for k in key_tape)
    lookup = (len(keep)+int(bool(keep)))*len(key_tape)
    expected = checkouts+calls+lookup
    same(case["measured"]["activations"], sum(installs.values()))
    same(case["measured"]["work"], expected)
    same(case["trace"]["hits"], tags)
    same(case["trace"]["outputs"], outputs)
    same(case["audit"]["parent"], parent)
    same(case["audit"]["billed"], expected+parent)
    return expected+parent


def validate(source, group):
    truth = [int(r["table"], 16) for r in source["rows"]+group["unseen"]]
    same(len(set(truth)), 16)
    trials = executions = jobs = 0
    hindsight = {}
    for name, material in group["materials"].items():
        trials += all_rows(material, truth)
        prices = [tariff(r) for r in material["recipes"]]
        choice = source["decisions"][name]
        for mode, start, count, seed in (("prefix", 0, 64, 26003), ("repeat", 0, 256, 26004),
                                        ("unseen", 8, 256, 26004)):
            rng = Random(seed)
            keys, outputs, parent = [], [], 0
            for j in range(count):
                pos = start+j % 8
                plan = material["tape"][pos]
                keys.extend(k for k, _, _ in commands(plan))
                parent += 2*(len(plan)-1)
                x = rng.getrandbits(7)
                outputs.append((x & 1) ^ ((truth[pos] >> (x >> 1)) & 1))
            if mode == "prefix":
                runs = [group["prefix"][name]]
                freq = Counter(keys)
                same(freq, dict(enumerate(choice["counts"])))
                for tag in choice["policies"]["31"]:
                    banned = choice["macro_keys"] if tag == "ban" else ()
                    optimal = all_sets(prices, {k: 4*v for k, v in freq.items()}, banned)
                    for cap, (extra, size, kept) in optimal.items():
                        item = choice["policies"][str(cap)][tag]
                        same((extra, size, kept), (-item["saving"], item["sites"], tuple(item["keep"])))
            else:
                suffix = group["sets"][mode][name]
                runs = suffix["runs"]
                for cap, selections in suffix["policies"].items():
                    for tag, ref in selections.items():
                        old = choice["policies"][cap].get(tag, {"keep": [], "selector": 0})
                        actual = runs[ref["run"]]["keep"]
                        same(actual, old["keep"])
                        same(ref["selector"], old["selector"])
                        if sum(prices[k][0] for k in actual) > int(cap):
                            raise ValueError("too many sites")
            charges = [bill(case, keys, parent, prices, outputs) for case in runs]
            executions += len(runs)
            jobs += len(runs)*count
            if mode == "unseen":
                optimal = all_sets(prices, Counter(keys))
                hindsight[name] = {cap: charges[0]+extra for cap, (extra, _, _) in optimal.items()}
    return trials, executions, jobs, hindsight


def main():
    source, raw, doc = load_records()
    for label, data in raw.items():
        trials, executions, jobs, best = validate(source["prefix"][label], data)
        stats = doc["cohorts"][label]["actual"]
        same((executions, jobs), (stats["executions"], stats["jobs"]))
        print(label, trials, "table rows,", executions, "deployments,", jobs, "jobs")
        for cap in (31, 62, 124):
            whole = min((p[cap], m) for m, p in best.items() if not m.startswith("parts/"))
            other = min((p[cap], m) for m, p in best.items()
                        if m.startswith("parts/") and m != "parts/learned")
            print("post-hoc unseen, free hindsight,", cap, "sites, learned parts",
                  best["parts/learned"][cap], "best whole", whole, "other parts", other)


if __name__ == "__main__":
    main()

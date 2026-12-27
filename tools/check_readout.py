"""Validate M47's promised and reachable inputs independently of its compiler."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
from check_active import fingerprint
from check_observer_graphs import equation, load, require
from check_predictive import circuit
from check_switches import check_values
from sector_model import combined


def read(tag, label):
    r = json.loads((ROOT/f"results/{tag}.json").read_bytes())
    raw = load("results/"+label, r["raw_sha256"][label])
    return raw, r["result"]


def projections(old, cells, table):
    basis = old["basis"]
    n, den = basis["bins"], old["output_den"]
    width = den.bit_length()
    fixed = {i: Fraction(*v) for i, v in enumerate(basis["initial"])
             if all(move[i] == [i, 1] for move in basis["moves"])}
    live = sorted({i for _, i, _ in basis["pieces"]}-fixed.keys())
    controls = [2*i+s for i in live for s in range(2)]
    units = {i: Fraction(*item["unit"]) for item in basis["blocks"] for i in item["indices"]}
    alphabet, simplex, reachable = {}, {}, {}
    for digits in product(range(3), repeat=len(live)):
        values = fixed.copy()
        key = 0
        for j, (i, d) in enumerate(zip(live, digits, strict=True)):
            values[i] = units[i]*(0, 1, -1)[d]
            key += d << (2*j)
        rows = [0]*n
        for k, i, sign in basis["pieces"]:
            rows[k] += sign*values[i]
        nums = []
        for bin_id in range(n):
            part = sum(v*(-1)**((bin_id & j).bit_count()) for j, v in enumerate(rows))*den/n
            require(int(part) == part, "fractional numerator")
            nums.append(int(part))
        bits = sum((v % (1 << width)) << (j*width) for j, v in enumerate(nums))
        alphabet[key] = bits
        if min(nums) >= 0 and sum(nums) == den:
            simplex[key] = bits
    for idx, (bins, _, _) in enumerate(table):
        key = sum(cells[j][idx] << i for i, j in enumerate(controls))
        bits = sum((v*den//sum(bins)) << (j*width) for j, v in enumerate(bins))
        require(simplex[key] == bits == reachable.setdefault(key, bits), "reference projection")
    return controls, {"alphabet": alphabet, "simplex": simplex, "reachable": reachable}


def drive(code, span):
    gates, temp = code["word"], code["scratch"]
    return [[op, *(j-temp if j else 0 for j in ports)] for op, *ports in gates[span:len(gates)-span]]


def deposit(controls, domain, original, code, cost, proof):
    table = sorted(domain.items())
    require(proof["table_hash"] == fingerprint(table) and len(table) == proof["patterns"]
            and controls == proof["variables"], "support identity")
    poly = proof["polynomial"]
    n = len(table)
    mask = (1 << n)-1
    sources = [sum(((x >> i) & 1) << j for j, (x, _) in enumerate(table)) for i in range(len(controls))]
    target = [sum(((y >> i) & 1) << j for j, (_, y) in enumerate(table))
              for i in range(cost["accumulator"])]
    used = set()
    expected = [0]*len(target)
    dense = writes = 0
    for sequence, bundle in poly["terms"]:
        require(len(sequence) == len(set(sequence)), "square-free")
        used.update(tuple(sequence[:i]) for i in range(2, len(sequence)))
        writes += bundle.bit_count()
        dense += bundle.bit_count()*(1+2*max(0, len(sequence)-2))
        active = mask
        for j in sequence:
            active &= sources[j]
        for k in range(len(expected)):
            if bundle >> k & 1:
                expected[k] ^= active
    span = cost["breakdown"]["old"]
    require(expected == target and dense == poly["unshared"] and writes == poly["writes"]
            and len(used) == poly["prefixes"] and writes+2*len(used) == span == poly["gates"]
            and cost["breakdown"]["new"] == span, "polynomial or prefix cost")
    isolated(controls, sources, target, original, code, span, mask)


def isolated(controls, sources, target, original, code, span, mask, recipe=None):
    gates = code["word"]
    require(gates[:span] == gates[len(gates)-span:] and drive(code, span) == original, "same update")
    old = [0]*code["width"]
    start = 1+code["scratch"]
    allowed = {start+j for j in controls} | set(range(1, start))
    for j, plane in zip(controls, sources, strict=True):
        old[start+j] = plane
    for i in range(len(target)):
        old[-len(target)+i] = (mask//3) << (i % 2)
    want = old.copy()
    for k, t in enumerate(target):
        want[-len(target)+k] ^= t
    current = old.copy()
    k = 0
    if recipe:
        pairs = [["CX", start+controls[i ^ 1], start+controls[i]] for i in recipe["targets"]]
        k = len(pairs)
        price = recipe["per_deposit"]
        require(pairs == gates[:k] and gates[span-k:span] == pairs[::-1], "paired rail CX")
        require(sum(price.values()) == span and price["recoding"] == 2*k, "two transforms")
        require(price["parity"] == sum(m.bit_count()+2*work for m, _, work in recipe["groups"]),
                "shared parity bill")
    for j, g in enumerate(gates[:span]):
        require(set(g[1:-1]) <= allowed and (j < k or j >= span-k
                or 0 < g[-1] < start or g[-1] >= len(old)-len(target)),
                "deposit footprint")
        equation(current, g, mask)
    require(current == want, "isolated deposit scratch or numerator")


def main():
    new, summary = read("M47", "M47-readout.json.gz")
    meta = json.loads((ROOT/"benchmarks/M47-recode.json").read_bytes())
    require(sha256((ROOT/"experiments/m47_recode.json").read_bytes()).hexdigest()
            == meta["protocol"], "recode protocol")
    extra = load("benchmarks/M47-recode.json.gz", meta["raw_sha256"])
    require(set(new["cases"]) == set(extra["cases"]), "supplement cases")
    more, checked = {}, set()
    base, _ = read("M42", "M42-switches.json.gz")
    prior = json.loads((ROOT/"results/M41.json").read_bytes())
    batch = load("experiments/m41_guesses.json.gz", prior["result"]["frozen"])
    require(set(new["cases"]) == set(base["cases"]) == set(batch), "missing case")
    total, used = {}, set()
    for key, record in new["cases"].items():
        name, view = key.rsplit("/", 1)
        old = base["cases"][key]
        model = batch[key]["repair128"]["trial"]["model"]
        _, table = combined(name, view, {"sector": 8192, "product": 65536})
        require(record["behavior"] == fingerprint([view, table]) == old["behavior"], "behavior")
        cells = check_values(old["basis"], table, model)
        variables, domains = projections(old, cells, table)
        previous = old["hardware"]
        normal = drive(base["programs"][previous["graph"]], previous["breakdown"]["readout"]//2)
        for style, domain in domains.items():
            proof, bill = record["proof"][style], record["hardware"][style]
            require(proof["states"] == (len(table) if style == "reachable" else 0), "rail orbit")
            code = new["programs"][bill["graph"]]
            used.add(bill["graph"])
            deposit(variables, domain, normal, code, bill, proof)
            circuit(model, bill, cells, table, code, old["output_den"], bits=1)
            total.setdefault(style, Counter()).update(wires=bill["wires"], gates=bill["gates"],
                                                     rows_per_order=2*len(table))
            if style == "alphabet":
                continue
            pairs = sorted(domain.items())
            inputs = [sum((x >> i & 1) << j for j, (x, _) in enumerate(pairs)) for i in range(len(variables))]
            desired = [sum((y >> i & 1) << j for j, (_, y) in enumerate(pairs))
                       for i in range(bill["accumulator"])]
            for j, cap in enumerate(("same", "plus_one")):
                opt = extra["cases"][key][style][cap]
                info = opt["hardware"]
                require(info["wires"] <= bill["wires"]+j and info["gates"] <= bill["gates"],
                        "supplement caps")
                program = extra["programs"][info["graph"]]
                checked.add(info["graph"])
                isolated(variables, inputs, desired, normal, program, info["breakdown"]["old"],
                         (1 << len(pairs))-1, opt["recipe"])
                circuit(model, info, cells, table, program, old["output_den"], bits=1)
                more.setdefault((style, cap), Counter()).update(wires=info["wires"], gates=info["gates"])
        print("checked", key, flush=True)
    require(used == set(new["programs"]), "unverified graph")
    for style, row in total.items():
        report = summary["groups"]["all"]["styles"][style]
        require(all(report["totals"][k] == v for k, v in row.items()), "prices")
    require(checked == set(extra["programs"]), "supplement graph coverage")
    for (style, cap), row in more.items():
        require(meta["groups"]["all"][style][cap]["vs_same"]["candidate"] == row,
                "recoded prices")
    print("M47 independent recheck", total, more)


if __name__ == "__main__":
    main()

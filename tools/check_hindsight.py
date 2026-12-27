"""Independent M36 certificate checker. No experimental code or optimizer imports."""
from collections import Counter
import gzip
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.check_groups import charges, chunks, require, signature


def domains(group, heads, label, cfg, kind):
    parts = "parts/"+label
    first = [signature(p) for p in group["prefix"][parts]["programs"]]
    tape = heads[parts]["tape"]
    if kind == "sealed":
        prefix = {signature(p) for p in group["prefix"]["groups/"+label]["programs"]}
    else:
        prefix = {chip for job in tape for _, _, chip in chunks(job, first, cfg)
                  if kind == "all" or chip[2] == 1}
    plans = group["sets"]["unseen"][parts]["runs"][0]
    keys = first+[signature(p) for p in plans["programs"]]
    relevant = {}
    minimum, parent = 0, 0
    uses = Counter()
    tasks = []
    for job in plans["tape"]:
        length = len(job["forward"])
        paths = [0]+[float("inf")]*length
        options = []
        scale = cfg["test"]//len(plans["tape"])
        parent += 2*scale*job["parent"]
        for i, j, chip in chunks(job, keys, cfg):
            repeats = scale*(1+(j < length))
            paths[j] = min(paths[j], paths[i]+repeats)
            k = relevant.setdefault(chip, len(relevant)) if chip in prefix else -1
            uses[k] += repeats
            load, base = charges(chip)
            options.append((i, j, repeats, k, base*repeats, load*repeats))
        tasks.append((length, options))
        minimum += paths[-1]
    sizes = [len(p[-1]) for p in relevant]
    fees = [charges(p)[0] for p in relevant]
    return len(prefix), (sizes, fees, parent, minimum, uses, tasks)


def evaluate(domain, keep, optional=(), slack=0, multiplier=0, relax=False, layouts=None, rate=(1, 1)):
    sizes, fees, parent, minimum, uses, tasks = domain
    u, d = rate
    count = len(keep)*u+d*int(bool(keep) or relax)
    total = d*(parent+sum(fees[i] for i in keep))-slack*multiplier
    share = {i: fees[i]*d+minimum*u+multiplier*sizes[i] for i in optional}
    if layouts is not None:
        require(len(layouts) == len(tasks), "missing layout")
    for task_id, (length, options) in enumerate(tasks):
        if layouts is not None:
            selection = {}
            offset = 0
            for size in layouts[task_id]:
                selection[offset] = offset+size
                offset += size
            require(offset == length, "partition")
        price = [0]+[float("inf")]*length
        for i, j, repeats, k, call, load in options:
            if layouts is not None and selection.get(i) != j:
                continue
            load *= d
            if k in keep:
                load = 0
            elif k in share:
                load = min(load, share[k]*repeats//uses[k])
            price[j] = min(price[j], price[i]+d*call+load+repeats*count)
        total += price[-1]
    return total


def certify(domain, cap, value, proof, rate=(1, 1)):
    sizes = domain[0]
    require(evaluate(domain, frozenset(), rate=rate) >= value, "better cold store")
    require(proof and all(type(i) is int for i in proof), "proof structure")
    stack = [(set(), set(range(len(sizes))), cap)]
    minimum = None
    for step in proof:
        require(stack, "extra branch")
        keep, possible, free = stack.pop()
        keys = {k for k in possible if sizes[k] <= free}
        if step > 0:
            index = step-1
            require(index in keys, "illegal split")
            pending = keys-{index}
            stack.append((keep, pending, free))
            stack.append((keep | {index}, pending, free-sizes[index]))
        else:
            lower = evaluate(domain, keep, keys, free, -step, True, rate=rate)
            require(lower >= value, "insufficient bound")
            minimum = lower if minimum is None else min(minimum, lower)
    require(not stack, "missing subproblem")
    return minimum


def brute_force(domain, cap):
    sizes = domain[0]
    return min(evaluate(domain, frozenset(subset)) for n in range(len(sizes)+1)
               for subset in combinations(range(len(sizes)), n)
               if sum(sizes[k] for k in subset) <= cap)


def inspect(group, heads, label, record, cfg, proofs, stem, stats):
    prefix = group["prefix"]
    whole = min((prefix[k]["service"]["base"]+r["service"]["base"], k)
                for k, v in group["sets"]["unseen"].items() if not k.startswith(("groups/", "parts/"))
                for r in v["runs"])
    require(whole[0] == record["whole"][0], "whole comparison")
    first = prefix["groups/"+label]["service"]["base"]
    require(first == record["prefix"], "prefix bill")
    for kind in ("sealed", "single", "all"):
        n, domain = domains(group, heads, label, cfg, kind)
        sizes = domain[0]
        for cap in cfg["capacity"]:
            data = record["scenarios"][kind][str(cap)]
            require(n == data["available"] and data["sizes"] == sizes, "wrong programs")
            proof = proofs.pop(f"{stem}/{kind}/{cap}")
            require(len(proof) == data["nodes"], "branch count")
            keep = frozenset(data["keep"])
            require(len(keep) == len(data["keep"]) and all(0 <= k < len(sizes) for k in keep),
                    "installed IDs")
            physical = data["physical"]
            used = sum(sizes[k] for k in keep)
            require(used == physical["sites"] <= cap and data["keep"] == physical["keep"], "store")
            value = evaluate(domain, keep, layouts=data["lengths"])
            require(value == data["optimum"] == physical["base"], "feasible witness")
            require(value == physical["parent"]+sum(physical["events"].values()), "invoice")
            require(first+value == data["total"] == whole[0]+data["gap"], "comparison")
            certify(domain, cap, value, proof)
            if kind == "sealed":
                require(value == brute_force(domain, cap), "exhaustive comparison")
                stats["complete_subsets"] += 1
            stats["certificates"] += 1
            stats["tree_nodes"] += len(proof)
            stats["deployed_tasks"] += physical["jobs"]


def main():
    doc = json.loads((ROOT/"benchmarks/M36-hindsight.json").read_bytes())
    reg = (ROOT/"experiments/m36_hindsight.json").read_bytes()
    require(sha256(reg).hexdigest() == doc["protocol"], "registration")
    cfg = json.loads((ROOT/"experiments/m36.json").read_bytes())["limits"]
    prefix = json.loads((ROOT/"experiments/m36_prefix.json").read_bytes())["prefix"]
    source = gzip.decompress((ROOT/"results/M36-groups.json.gz").read_bytes())
    require(sha256(source).hexdigest() == doc["main_raw"], "source archive")
    raw = gzip.decompress((ROOT/"benchmarks/M36-bounds.json.gz").read_bytes())
    require(sha256(raw).hexdigest() == doc["proofs"], "proof archive")
    proofs = json.loads(raw)
    stats = Counter()
    for name, group in json.loads(source).items():
        for book in ("learned", "no_book"):
            key = name+"/"+book
            inspect(group, prefix[name]["decisions"], book, doc["panels"][key], cfg, proofs, key, stats)
            print(key, "OK", flush=True)
    require(not proofs, "unaccounted certificate")
    print("M36 optimum checked", dict(stats))


if __name__ == "__main__":
    main()

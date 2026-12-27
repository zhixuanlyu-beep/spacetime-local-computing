"""Check exact break-even prices with independent prefix expansion and integer DP."""
from collections import Counter
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.check_hindsight import certify, domains, evaluate, require


def inspect(domain, budget, record, proof, stats):
    use = frozenset(record["keep"])
    require(len(use) == len(record["keep"]) and all(0 <= k < len(domain[0]) for k in use), "keys")
    size = sum(domain[0][k] for k in use)
    u, d = record["rate"]
    require(type(u) is int and type(d) is int and min(u, d) > 0, "unit ratio")
    service = record["physical"]
    require(size == service["sites"] <= budget and service["keep"] == record["keep"], "capacity")
    val = evaluate(domain, use, layouts=record["lengths"], rate=(u, d))
    require(val == record["scaled_suffix"], "physical partition")
    calls = sum(2*len(plan)-1 for plan in record["lengths"])*service["jobs"]//len(domain[-1])
    rent = service["events"]["retain"]
    require(service["calls"] == calls and rent == calls*len(use) > 0, "positive exposure")
    require(service["base"] == sum(service["events"].values())+domain[2], "service charges")
    require(val == service["base"]*d+(u-d)*rent, "scaled costs")
    certify(domain, budget, val, proof, rate=(u, d))
    stats["certificates"] += 1
    stats["nodes"] += len(proof)
    return Fraction(val, d)


def main():
    cfg = json.loads((ROOT/"experiments/m36.json").read_bytes())["limits"]
    heads = json.loads((ROOT/"experiments/m36_prefix.json").read_bytes())["prefix"]
    data = gzip.decompress((ROOT/"results/M36-groups.json.gz").read_bytes())
    price = json.loads((ROOT/"benchmarks/M36-rent.json").read_bytes())
    prior = json.loads((ROOT/"benchmarks/M36-hindsight.json").read_bytes())
    require(sha256(data).hexdigest() == prior["main_raw"], "raw")
    require(sha256(json.dumps(prior, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            == price["prior"], "unit-cost source")
    require(sha256((ROOT/"experiments/m36_rent.json").read_bytes()).hexdigest()
            == price["protocol"], "registered scope")
    evidence = gzip.decompress((ROOT/"benchmarks/M36-rent-bounds.json.gz").read_bytes())
    require(sha256(evidence).hexdigest() == price["proofs"], "bound records")
    proofs, stats = json.loads(evidence), Counter()
    for family, group in json.loads(data).items():
        for book in ("learned", "no_book"):
            label = family+"/"+book
            method = "groups/"+book
            _, domain = domains(group, heads[family]["decisions"], book, cfg, "all")
            target = prior["panels"][label]["whole"][0]-group["prefix"][method]["service"]["base"]
            cold = evaluate(domain, frozenset())
            last = 0
            for k in list(map(str, cfg["capacity"]))+["unlimited"]:
                sample = price["panels"][label][k]
                budget = sum(domain[0]) if k == "unlimited" else int(k)
                require(sample["capacity"] == budget, "store scope")
                require(sample["cold_gap"] == cold-target > 0, "no zero-slope exception")
                if k == "unlimited":
                    one = sample["unit"]
                    require(one["rate"] == [1, 1], "original price")
                    val = inspect(domain, budget, one, proofs.pop(label+"/unit"), stats)
                    require(val-target == sample["unit_gap"], "uncapped margin")
                else:
                    history = group["sets"]["unseen"][method]
                    choice = history["policies"][k]["adaptive"]
                    bill = history["runs"][choice["run"]]["service"]
                    require(sample["frozen_zero_gap"] == bill["base"]-bill["events"]["retain"]-target,
                            "repriced frozen layout")
                case = sample["threshold"]
                price_at = Fraction(*case["rate"])
                require(price_at >= last, "larger capacity harmed a threshold")
                last = price_at
                val = inspect(domain, budget, case, proofs.pop(label+"/"+k), stats)
                require(val == target, "nonzero breakpoint margin")
                stats["exact_thresholds"] += 1
            print(label, "OK", flush=True)
    require(not proofs, "extra proofs")
    print("M36 rent checked", dict(stats))


if __name__ == "__main__":
    main()

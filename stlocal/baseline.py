"""Rebuild the compact IC measurements from the three pinned public archives.

By default use local files. --fetch performs only pinned HTTPS reads.
"""
import argparse
from collections import Counter
import gzip
from hashlib import sha1, sha256
import json
from pathlib import Path
from urllib.request import urlopen

from .evidence import canonical, check, parse, _replace
from .logic import bit_rows
from .protocol import ROOT, protocol
from .search import contracts

SUMMARY = ROOT / "experiments" / "ic-summary.json"
HASHES = {
    "multitask_discovery.json.gz": "10b65298e08c366e4a5da7ba00a14caf03e7fd6115fc2e818d77c8e42b64b08e",
    "structure_reuse.json.gz": "8c7d797a5ec3109cf2d5d4af724963367fa9914f0ad6613f8932450bab953f1b",
    "localization.json.gz": "562a9c5d48847ab01a24663b3ac3eba845346d60246bd89620751068fe897874",
}


def load(name, directory):
    cfg = protocol()["ic"]
    if directory is None:
        rev = cfg["research" if name == "localization.json.gz" else "main"]
        url = f"https://raw.githubusercontent.com/{cfg['repository']}/{rev}/results/{name}"
        with urlopen(url, timeout=60) as f:
            raw = f.read(8_000_000)
    else:
        raw = (directory / name).read_bytes()
    header = b"blob " + str(len(raw)).encode() + b"\0"
    if sha256(raw).hexdigest() != HASHES[name] or sha1(header + raw).hexdigest() != cfg["blobs"][name]:
        raise ValueError("wrong IC artifact: " + name)
    return json.loads(gzip.decompress(raw))


def require(test, context):
    if not test:
        raise ValueError("invalid IC evidence: " + context)


def cost(row):
    r = row["resources"]
    w = r["primitive_interactions"]
    require(row["status"] == "passed" and sum(r["rule_census"].values()) == w
            and r["total_symbolic_cells_allocated"] == r["final_cells"] + 2 * w
            and r["peak_live_cells"] >= max(r["initial_cells"], r["final_cells"])
            and r["cyclic_wires"] == 0, "resources")
    return [r["initial_cells"], w, r["total_symbolic_cells_allocated"], r["peak_live_cells"]]


def decode_a(graph, label):
    adj = {}
    for a, b in graph["wires"]:
        for u, v in ((a, b), (b, a)):
            require(tuple(u) not in adj, "duplicate port")
            adj[tuple(u)] = tuple(v)
    i, p = adj["F", label]
    require(p == 0 and graph["cycles"] == 0, "not a principal value")
    kind = graph["kinds"][i]
    if kind == "e":
        return 0
    require(kind == "g" and adj[i, 1] == (i, 2), "not a true loop")
    return 1


def policy(row):
    s = row["schedule"]
    if s["policy"] == "seeded":
        require(s["seed"] == 17, "seed")
        return "seed17"
    require(s["policy"] in ("fifo", "lifo"), "policy")
    return s["policy"]


def discovery(d):
    counts = {}
    summaries = {row["task"]: row for row in d["discovery"]["task_summaries"]}
    for task, desc in zip(contracts(), d["bindings"]["tasks"], strict=True):
        require(desc["family"] == task.family and desc["mask"] == task.mask
                and desc["input_reprs"][0] == task.source
                and (desc["output_reprs"] or [""])[0] == task.target, "interface")
        r = summaries[desc["name"]]
        ok = len(r["verified_candidates"])
        require(ok == r["counts"].get("verified", 0), "verification tally")
        counts[task.name] = [ok, sum(r["counts"].values())]
    cases = []
    for row in d["program_runs"]:
        x = list(map(int, row["input_bits"]))
        y = decode_a(row["final_graph"], "OUT")
        require(row["terminal"] and y == int(all(x))
                and row["resources"]["final_cells"] == 1, "shared AND")
        cases.append([x, y, row["variant"], policy(row), cost(row)])
    require(len(cases) == 72 and len(counts) == 36, "M4 matrix")
    return {"by_task": counts, "shared_and": cases}


def reuse(d):
    cases = []
    for row in d["benchmarks"]:
        require(row["terminal"] and row["whole_graph_matches_reference"]
                and not row["protocol_violations"], "M5 terminal")
        vector = cost(row)
        work = row["workload"]
        if work not in ("and_A", "copy_A"):
            continue
        xs = [list(map(int, bits)) for bits in row["input_vectors"]]
        outputs = []
        for i, x in enumerate(xs):
            g = row["final_graph"]
            require(decode_a(g, f"STATUS_{i}") == 1, "status")
            labels = ["OUT"] if work == "and_A" else ["OUT1", "OUT2"]
            y = [decode_a(g, f"TASK_{i}_{label}") for label in labels]
            require(y == ([int(all(x))] if work == "and_A" else x * 2), "M5 payload")
            outputs.append(y)
        cases.append([work, policy(row), row["strategy"], row["disposition"], xs, outputs, vector])
    require(len(d["benchmarks"]) == 378 and len(cases) == 108, "M5 matrix")
    return {"audited": len(d["benchmarks"]), "selected": cases}


def ic_value_id(bit):
    graph = {"kinds": ["g" if bit else "e"], "boundaries": ["OUT"], "cycles": 0,
             "wires": [[["F", "OUT"], [0, 0]]] + ([[[0, 1], [0, 2]]] if bit else [])}
    return sha256(canonical(graph)).hexdigest()


def chain_oracle(bits, n):
    """Independent reachable-set dynamic program for the small chain."""
    reachable = {i for i in range(2) if bits[i]}
    for edge in range(n - 1):
        reachable = {j for i in reachable for j in (0, 1) if bits[2 + 4 * edge + 2 * i + j]}
    return int(bool(reachable))


def localization(d):
    total, tables = 0, {}
    ids = [ic_value_id(i) for i in (0, 1)]
    for domain, problem in zip(d["bindings"]["domains"], d["problems"], strict=True):
        n = problem["n"]
        inputs = list(bit_rows(2 + 4 * (n - 1)))
        require(n == domain["n"] and tuple(map(tuple, domain["inputs"])) == tuple(inputs), "domain")
        outputs = [chain_oracle(x, n) for x in inputs]
        rows = []
        for candidate in problem["candidates"]:
            histogram = Counter()
            for i, row in enumerate(candidate["records"]):
                y = outputs[i]
                require(row["input_index"] == i and row["reference"] is bool(y)
                        and row["whole_graph_matches_reference"] and row["final_graph_sha256"] == ids[y],
                        "chain terminal")
                histogram[tuple(cost(row))] += 1
                total += 1
            worst = max(v[1] for v in histogram)
            require(sum(histogram.values()) == len(inputs)
                    and candidate["status"] == "complete"
                    and candidate["worst_fifo_interactions"] == worst, "transform")
            t, ops = candidate["transform"], candidate["algebra_operations"]
            rows.append({"representation": t["representation"], "order": t["order"],
                         "flags": list(map(int, t["materialize"])),
                         "ops": [ops["AND"], ops["OR"]], "worst": worst,
                         "peak": max(v[3] for v in histogram)})
        optimum = min(row["worst"] for row in rows)
        require(problem["optimization"]["minimum_worst_fifo_interactions"] == optimum, "optimum")
        tables[str(n)] = {"outputs": "".join(map(str, outputs)), "transforms": rows}
    require(total == d["fifo_candidate_input_checks"] == 101504, "M7 matrix")
    return {"audited": total, "chains": tables}


def extract(directory):
    return {"source": protocol()["ic"], "sha256": HASHES, "cost_order": ["I", "W", "A", "P"],
            "m4": discovery(load("multitask_discovery.json.gz", directory)),
            "m5": reuse(load("structure_reuse.json.gz", directory)),
            "m7": localization(load("localization.json.gz", directory))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--fetch", action="store_true", help="read the three pinned GitHub files")
    src.add_argument("--directory", type=Path)
    parser.add_argument("--write", action="store_true", help="regenerate the compact summary")
    args = parser.parse_args()
    summary = extract(args.directory)
    if args.write:
        _replace(SUMMARY, (json.dumps(summary, sort_keys=True, indent=2) + "\n").encode())
    check(parse(SUMMARY.read_bytes()), summary)
    print("Verified archive identities and IC measurements", sha256(canonical(summary)).hexdigest())


if __name__ == "__main__":
    main()

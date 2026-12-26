"""Independent M36 bit-plane, preparation, layout, tariff and bound checks."""
from collections import Counter
import gzip
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path
from random import Random

ROOT = Path(__file__).resolve().parents[1]


def require(condition, name):
    if not condition:
        raise ValueError("group audit mismatch: "+name)


def signature(p):
    return (p["inputs"], p["private"], p["outputs"],
            tuple(map(tuple, p["witnesses"])), tuple(map(tuple, p["word"])))


def charges(key):
    n, work, m, _, word = key
    width, size = n+work+m, len(word)
    contacts = width+sum(len(g)-1 for g in word)
    return (1+3*size+2*contacts+width, 1+2*(n+m)+size+width)


def moves(plan):
    seq = plan["forward"]
    return [(c, False) for c in seq]+[(c, True) for c in seq[-2::-1]]


def bit_planes(n, plan, programs):
    rows = 1 << (n+1)
    inputs = [sum((j >> k & 1) << j for j in range(rows)) for k in range(n, 0, -1)]
    y = sum(1 << j for j in range(1, rows, 2))
    universe = (1 << rows)-1
    base = inputs+[0]*plan["parent"]+[y]
    work = list(base)
    for (i, sources, targets, role, macro), back in moves(plan):
        read, private, write, witnesses, gates = programs[i]
        require(len(witnesses) == len(gates), "gate certificates")
        require(read == len(sources) and write == len(targets), "port counts")
        require(len(set(sources+targets)) == read+write, "alias")
        local = [work[x] for x in sources]+[0]*private+[work[x] for x in targets]
        before = local[:read+private]
        for gate in (gates[::-1] if back else gates):
            require(gate[0] == ("X", "CX", "CCX")[len(gate)-2], "gate arity")
            enabled = universe
            for x in gate[1:-1]:
                enabled &= local[x]
            local[gate[-1]] ^= enabled
        require(local[:len(before)] == before, "source or temporary altered")
        for key, value in zip(targets, local[read+private:], strict=True):
            work[key] = value
    truth = int(plan["truth"], 16)
    base[-1] ^= sum(3 << (2*j) for j in range(rows//2) if truth >> j & 1)
    require(work == base, "table, dirty target or parent cleanup")
    return rows


def invoice(label, programs, tape, data, seed, width):
    keep = data["keep"]
    rng = Random(seed)
    counts, roles, hits = Counter(), Counter(), []
    parent, cold = 0, 0
    for j in range(data["jobs"]):
        plan = tape[j % len(tape)]
        bits, y = divmod(rng.getrandbits(width+1), 2)
        want = y ^ (int(plan["truth"], 16) >> bits & 1)
        require(want == data["outputs"][j], "stream output")
        parent += 2*plan["parent"]
        for (key, _, __, role, ___), back in moves(plan):
            counts[key] += 1
            present = key in keep
            hits.append(int(present))
            tag = role if label.startswith(("parts/", "groups/")) else "whole"
            field = tag+("_cleanup" if back else "_forward")
            roles[field+"_calls"] += 1
            if present:
                roles[field+"_hits"] += 1
            cold += sum(charges(programs[key]))
    work = cold
    if keep:
        work += len(hits)*(len(keep)+1)
        work += sum((1-counts[k])*charges(programs[k])[0] for k in keep)
    require(work == data["service"] == sum(data["events"].values()), "service price")
    require(data["parent"] == parent and data["base"] == parent+work, "parent charges")
    require(sum(len(programs[i][-1]) for i in keep) == data["sites"], "budget")
    require(data["loads"] == len(keep)+len(hits)-sum(hits), "installation and disposal")
    require(data["calls"] == len(hits) and data["hits"] == sum(hits), "invocations")
    require(data["events"]["gates"] == sum(len(programs[k][-1])*v for k, v in counts.items()), "gates")
    require(dict(roles) == data["roles"], "productive calls versus cleanup")
    require(data["hit_digest"] == sha256(json.dumps(hits, separators=(",", ":")).encode()).hexdigest(),
            "hit trace")
    return sum(bit_planes(width, t, programs) for t in tape)


def chunks(plan, programs, cfg):
    atoms = plan["forward"]
    # One candidate per possible interval. For a group, independently rebind
    # the external inputs and the separate parent-register destinations.
    for i, (key, sources, targets, role, _) in enumerate(atoms):
        yield i, i+1, programs[key]
        for j in range(i+2, min(len(atoms), i+cfg["bundle_nodes"]+1)):
            block = atoms[i:j]
            if any(item[3] != "node" for item in block):
                break
            if sum(len(programs[k][-1]) for k, *_ in block) > cfg["bundle_gates"]:
                break
            outputs = [row[2][0] for row in block]
            inputs = []
            for _, ports, *_ in block:
                for w in ports:
                    if w not in outputs and w not in inputs:
                        inputs.append(w)
            wires = inputs+outputs
            word, certificates = [], []
            for k, ports, target, *_ in block:
                order = ports+target
                certificates.extend(programs[k][-2])
                for op, *args in programs[k][-1]:
                    word.append((op, *(wires.index(order[w]) for w in args)))
            yield i, j, (len(inputs), 0, len(outputs), tuple(certificates), tuple(word))


def optimum(plan, programs, cfg, pool, free):
    # Forward shortest-path pass, as distinct from the generating recursion.
    end = len(plan["forward"])
    paths = {0: (0, 0, ())}
    for i, j, chip in chunks(plan, programs, cfg):
        install, call = charges(chip)
        if chip not in pool:
            call += install
        if pool and not free:
            call += len(pool)+1
        value, count, lengths = paths[i]
        score = value+call*(1 if j == end else 2), count+1, lengths+(i-j,)
        if j not in paths or score < paths[j]:
            paths[j] = score
    work, _, sequence = paths[end]
    return work, [-x for x in sequence]


def check_layouts(method, initial, prefix_tape, suffix, limits, stats):
    parts_name = method.replace("groups/", "parts/")
    head = [signature(p) for p in initial[parts_name]["programs"]]
    potential = {desc for plan in prefix_tape[parts_name]["tape"] for _, _, desc in chunks(plan, head, limits)}
    basic = suffix[parts_name]["runs"][0]
    tape = basic["tape"]
    keys = head+[signature(p) for p in basic["programs"]]
    optimistic = 0
    for plan in tape:
        cost, lengths = optimum(plan, keys, limits, potential, True)
        optimistic += cost+2*plan["parent"]
    target = suffix[method]
    require(optimistic*(limits["test"]//len(tape)) == target["relaxed"]["suffix"], "relaxation")
    stats["bounds"] += 1
    preinstalled = [signature(p) for p in initial[method]["programs"]]
    for cap, panel in target["policies"].items():
        for name, policy in panel.items():
            run = target["runs"][policy["run"]]
            hold = run["service"]["keep"]
            require(run["service"]["sites"] <= int(cap), "capacity")
            key = {"adaptive": "history"}.get(name, name)
            if name in ("cold", "adaptive_cold"):
                require(not hold, "cold store")
            else:
                require(hold == prefix_tape[method]["policies"][cap][key]["keep"], "unsealed change")
            if name not in ("cold", "history"):
                active = {preinstalled[i] for i in hold}
                for plan, actual, output in zip(tape, policy["layouts"], run["tape"], strict=True):
                    cost, lengths = optimum(plan, keys, limits, active, False)
                    require(cost == actual["estimated_calls_work"], "adaptive charge")
                    require(lengths == actual["lengths"] == [len(v[2]) for v in output["forward"]],
                            "adaptive choice")
                    stats["layouts"] += 1


def check_selection(head, programs, limits, stats):
    counts = Counter(k for plan in head["tape"] for (k, *_), _ in moves(plan))
    visits = [counts[k]*(limits["prefix"]//len(head["tape"])) for k in range(len(programs))]
    require(visits == head["counts"], "prefix usage")
    multiplier = limits["test"]//limits["prefix"]
    calls = multiplier*sum(visits)
    for cap, choices in head["policies"].items():
        for tag, selected in choices.items():
            skip = head["exclude"][tag]
            # Best possible saving for each amount of free space, excluding the
            # one-per-call search cost until the final installed set is known.
            best = [(0, 0, ()) for _ in range(int(cap)+1)]
            reachable, extensions = {0}, 0
            for i, key in enumerate(programs):
                if i in skip:
                    continue
                size = len(key[-1])
                extensions += len(reachable)
                reachable |= {n+size for n in reachable if n+size <= int(cap)}
                penalty = calls-(multiplier*visits[i]-1)*charges(key)[0]
                for j in range(int(cap), size-1, -1):
                    value, used, items = best[j-size]
                    best[j] = min(best[j], (value+penalty, used+size, items+(i,)))
            value, used, ids = best[-1]
            expected = min((0, 0, ()), (value+calls, used, ids))
            require(expected == (-selected["saving"], selected["sites"], tuple(selected["keep"])),
                    "packed set or forecast")
            effort = 2*len(programs)+2*sum(visits)+extensions+len(reachable)+len(selected["keep"])
            require(effort == selected["selector"], "selection work")
            stats["selections"] += 1


def canonical_table(truth, n):
    require(all(any((truth >> a ^ truth >> (a ^ (1 << k))) & 1 for a in range(1 << n))
                for k in range(n)), "unused source")
    ones = [a for a in range(1 << n) if truth >> a & 1]
    return min(sum(1 << sum(((a >> b) & 1) << j for j, b in enumerate(p))
                   for a in ones) for p in permutations(range(n)))


def planning(tape, programs, limits, adaptive):
    cost = 0
    for plan in tape:
        terms = list(chunks(plan, programs, limits))
        if not adaptive:
            chosen = []
            i = 0
            while i < len(plan["forward"]):
                item = max((x for x in terms if x[0] == i), key=lambda x: x[1])
                chosen.append(item)
                i = item[1]
            terms = chosen
        for i, j, chip in terms:
            cost += 1+len(chip[-1])+2*int(adaptive)
            cost += sum(len(line[1]) for line in plan["forward"][i:j])
    return cost


def check_bills(prefix, group, limits, summary, train, stats):
    for scene, methods in group["sets"].items():
        expected_scan = sum(row["scan"] for row in prefix["rows"]+(
            group["unseen"] if scene == "unseen" else []))
        require(expected_scan == summary[scene]["scan"], "variant scans")
        for method in ("groups/learned", "groups/no_book"):
            parts = method.replace("groups", "parts")
            head = prefix["decisions"][parts]
            before = list(map(signature, group["prefix"][parts]["programs"]))
            run = methods[parts]["runs"][0]
            after = before+list(map(signature, run["programs"]))
            fee = planning(head["tape"], before, limits, False)
            require(group["prefix"][method]["planner"] == fee, "prefix planning")
            simple = 0 if scene == "repeat" else planning(run["tape"], after, limits, False)
            adaptive = planning(run["tape"], after, limits, True)
            for panel in methods[method]["policies"].values():
                for name, policy in panel.items():
                    cost = simple if name in ("cold", "history") else adaptive
                    require(policy["planner"] == cost, "suffix planning")
        for cap, prices in summary[scene]["budget"].items():
            for price, queries in prices.items():
                for charged, extra in (("ready", 0), ("paid", train+expected_scan)):
                    bills = {}
                    for method, m in methods.items():
                        head = group["prefix"][method]
                        for name, p in m["policies"][cap].items():
                            first = head["service"]["base"]
                            second = m["runs"][p["run"]]["service"]["base"]
                            control = head["planner"]+p["selector"]+p["planner"]
                            paid = extra if method.endswith("/learned") or method == "shortest_plus" else 0
                            bills[method, name] = first+second+int(price)*control+paid
                    for label, record in queries.items():
                        tag = "groups/"+label
                        target = bills[tag, "adaptive"]
                        competitors = [(v, m, k) for (m, k), v in bills.items()
                                       if (not m.startswith("groups/") or
                                           (m == tag and k in ("cold", "adaptive_cold", "ban_bundle")) or
                                           (label == "learned" and m == "groups/no_book"))]
                        compare = min(competitors)
                        entry = record[charged]
                        require(target == entry["goal"] and compare == tuple(entry["cheapest"]), "bill")
                        require(entry["margin"] == compare[0]-target, "difference")
                        win = bool(record["forward"] and target < compare[0])
                        require(record[charged+"_passes"] == win, "pass decision")
                        if label == "learned" and charged == "paid":
                            macro = win and record["macro"] > 0 and target < bills[tag, "ban_macro"]
                            require(macro == record["macro_passes"], "learned decision")
                        stats["decisions"] += 1


def audit(data, history, limits, report):
    stats = Counter()
    seen = set()
    for name, group in data.items():
        first = history["prefix"][name]
        for entry in first["rows"]+group["unseen"]:
            value = canonical_table(int(entry["table"], 16), limits["width"])
            require(value == int(entry["canonical"], 16), "input orbit")
            require(entry["canonical"] not in seen, "duplicate table")
            seen.add(entry["canonical"])
        cached = first["decisions"]
        for method, prefix in group["prefix"].items():
            programs = [signature(p) for p in prefix["programs"]]
            check_selection(cached[method], programs, limits, stats)
            stats["rows"] += invoice(method, programs, cached[method]["tape"], prefix["service"],
                                     limits["prefix_bits_seed"], limits["width"])
            stats["runs"] += 1
            for suffix in group["sets"].values():
                for run in suffix[method]["runs"]:
                    keys = programs+[signature(p) for p in run["programs"]]
                    stats["rows"] += invoice(method, keys, run["tape"], run["service"],
                                             limits["test_bits_seed"], limits["width"])
                    stats["runs"] += 1
                if method.startswith("groups/"):
                    check_layouts(method, group["prefix"], cached, suffix, limits, stats)
        check_bills(first, group, limits, report["cohorts"][name], sum(history["training"].values()), stats)
    stats["distinct_tasks"] = len(seen)
    return dict(stats)


def main():
    limits = json.loads((ROOT/"experiments/m36.json").read_bytes())["limits"]
    history = (ROOT/"experiments/m36_prefix.json").read_bytes()
    report = json.loads((ROOT/"results/M36.json").read_bytes())
    data = gzip.decompress((ROOT/"results/M36-groups.json.gz").read_bytes())
    require(sha256(history).hexdigest() == report["result"]["seal"], "prefix")
    require(sha256(data).hexdigest() == report["raw_sha256"]["M36-groups.json.gz"], "archive")
    print("M36 independently checked", audit(json.loads(data), json.loads(history), limits, report["result"]))


if __name__ == "__main__":
    main()

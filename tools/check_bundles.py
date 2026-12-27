"""Recreate M39 from a different optical model and execute the exported gates.

This script imports neither the compiler nor any experiment package.
"""
from collections import Counter
from itertools import product
import json
from math import lcm
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from check_active import endpoint, fingerprint, replay
from check_observer_graphs import audit, equation, load, require
from sector_model import average, combined


def product_map(parts, table):
    """Lift each minimal mixed state along the lifted input graph from zero."""
    queue, ids, image, nxt = [(0,)*4], {(0,)*4: 0}, [0], [[], []]
    for i, source in enumerate(queue):
        local = tuple(t[j] for t, j in zip(parts, source, strict=True))
        expected = table[image[i]]
        require(average(tuple(x[0] for x in local)) == expected[0], "sector average")
        for u in range(2):
            after = tuple(x[u+1] for x in local)
            if after not in ids:
                ids[after] = len(queue)
                queue.append(after)
                image.append(expected[u+1])
            dest = ids[after]
            require(image[dest] == expected[u+1], "product arrows")
            nxt[u].append(dest)
    require(set(image) == set(range(len(table))), "unreached minimum states")
    return queue, image, nxt


def pack(bins, den):
    factor, residue = divmod(den, sum(bins))
    require(residue == 0, "nonrepresentable probability")
    return sum((factor*x) << (j*den.bit_length()) for j, x in enumerate(bins))


def packet_planes(packets, width):
    """Little-endian wire columns using only integer and byte operations."""
    arrays = [bytearray((len(packets)+7)//8) for _ in range(width)]
    for i, row in enumerate(packets):
        slot, bit = i >> 3, 1 << (i & 7)
        while row:
            last = row & -row
            arrays[last.bit_length()-1][slot] |= bit
            row -= last
    return [int.from_bytes(a, "little") for a in arrays]


def circuit(word, cost, mode, parts, table, states, image, nxt, scale):
    widths = [(len(p)-1).bit_length() for p in parts]
    count = len(table[0][0])
    readout = scale.bit_length()*count
    cache = (scale//4).bit_length()*count if mode == "cache" else 0
    private = cost["temporary"]
    total = 1+private+sum(widths)+4*cache+readout
    n = len(states)
    require(total == cost["wires"] and cost["state"] == sum(widths)
            and cost["cache"] == 4*cache and cost["accumulator"] == readout, "registers")
    depth, contacts = [0]*total, [0]*total
    for g in word:
        require(g[0] in ("X", "CX", "CCX") and len(g) == len(g[0])+1, "gate arity")
        require(g[-1] != 0 and len(set(g[1:])) == len(g)-1, "retained input or alias")
        require(all(0 <= p < total for p in g[1:]), "missing wire")
        require(all(p < total-readout for p in g[1:-1]), "public controlled an event")
        d = 1+max(depth[p] for p in g[1:])
        for p in g[1:]:
            depth[p] = d
            contacts[p] += 1
    require(cost["depth"] == max(depth) and cost["contacts"] == sum(contacts)+total, "layout")
    require(cost["cursor_bits"] == sum((x+1).bit_length() for x in contacts), "cursor cost")
    require(cost["gates"] == len(word) and dict(Counter(g[0] for g in word)) == cost["types"],
            "gate cost")
    require(len(word) == sum(sum(x) if type(x) is list else x for x in cost["breakdown"].values()),
            "component prices")
    packets = []
    for i, state in enumerate(states):
        x = pack(table[image[i]][0], scale)
        if cache:
            for j in reversed(range(4)):
                x = (x << cache) | pack(parts[j][state[j]][0], scale//4)
        for k, num in reversed(list(zip(widths, state, strict=True))):
            x = (x << k) | num
        packets.append(x << (private+1))
    require(packets[0].bit_count() == cost["preparation_x"], "preparation")
    # Input and output have the same external XOR mask for each row.
    masks = [(((i+1)*257) & ((1 << readout)-1)) << (total-readout) for i in range(n)]
    before = packet_planes([(x ^ masks[i]) | u for u in (0, 1)
                            for i, x in enumerate(packets)], total)
    goal = packet_planes([(packets[j] ^ masks[i]) | u for u in (0, 1)
                          for i, j in enumerate(nxt[u])], total)
    mask = (1 << (2*n))-1
    data = before.copy()
    for g in word:
        equation(data, g, mask)
    require(data == goal, "failed forward on dirty data")
    for g in reversed(word):
        equation(data, g, mask)
    require(data == before, "failed inverse on dirty data")
    require(cost["rows_per_order"] == 2*n, "row count")


def main():
    report = json.loads((ROOT / "results/M39.json").read_bytes())
    data = load("results/M39-bundles.json.gz", report["raw_sha256"]["M39-bundles.json.gz"])
    guesses = load("experiments/m39_guesses.json.gz", report["result"]["frozen"])
    cfg = json.loads((ROOT / "experiments/m39.json").read_bytes())
    require(report["result"]["failures"] == {}, "incomplete cohort")
    stats, seen, used, unique = Counter(), set(), set(), set()
    limits = {"sector": 8192, "product": 65536}
    for a, b, marker, view in product("01", "0123", ("off", "keep"), ("joint", "p", "g")):
        if a == b:
            continue
        suffix = f"/{a}{b}/{marker}/none"
        name = "z"+suffix
        key = name+"/"+view
        seen.add(key)
        item = data["cases"][key]
        parts = []
        queries = symbols = 0
        for k in range(4):
            mode = "k"+str(k)
            _, part = combined(mode+suffix, view, limits)
            parts.append(part)
            trial = guesses[name][mode][view]
            replay(lambda w: endpoint(part, w), trial, "adaptive3", None, cfg["limits"], {})
            require(fingerprint(part) == fingerprint(trial["machine"]), "single-mode reference")
            require(item["mode_grades"][k] == {"result": "exact", "mapping": list(range(len(part)))},
                    "mode certification")
            queries += trial["queries"]
            symbols += trial["symbols"]
        require((queries, symbols) == (item["acquisition"]["queries"], item["acquisition"]["symbols"]),
                "acquisition charges")
        stats.update(learners=4, queries=queries, symbols=symbols)
        meta, table = combined(name, view, limits)
        require(meta["states"] == item["minimal"] and meta["tuples"] == item["tuples"], "orbit sizes")
        behavior = fingerprint([view, table])
        require(behavior == item["behavior"], "mixed output and transitions")
        unique.add(behavior)
        states, image, arrows = product_map(parts, table)
        require(fingerprint([states, image]) == item["projection"], "projection")
        den = 4*lcm(*(sum(row[0]) for t in parts for row in t))
        require(den == item["denominator"], "denominator")
        require(set(item["costs"]) == ({"cache", "recompute", "direct"} if len(table) <= 256
                                       else {"cache", "recompute"}), "missing comparator")
        for style, cost in item["costs"].items():
            code = cost["graph"]
            used.add(code)
            body = data["programs"][code]
            require(fingerprint([cost["wires"], cost["temporary"], body["word"]]) == code
                    and body["width"] == cost["wires"] and body["scratch"] == cost["temporary"],
                    "graph binding")
            if style == "direct":
                raw = {"checks": cost, "word": body["word"], "numbering": list(range(len(table)))}
                stats["direct_rows"] += audit(raw, table, den)
            else:
                circuit(body["word"], cost, style, parts, table, states, image, arrows, den)
                stats["bundle_rows"] += 2*len(states)
            stats[style+"_gates"] += len(body["word"])
            stats[style+"_wires"] += cost["wires"]
        print("verified", key, len(table), flush=True)
    require(seen == set(data["cases"]) and used == set(data["programs"]), "cohort and gate words")
    panels = report["result"]["groups"]
    for k in ("cache", "direct", "recompute"):
        for m in ("gates", "wires"):
            require(stats[k+"_"+m] == panels["all"][k][m], "aggregate price")
    require(len(unique) == panels["all"]["distinct"], "distinct behaviors")
    print("M39 OK", dict(sorted(stats.items())))


if __name__ == "__main__":
    main()

"""Independent M50 audit. Uses only Python's standard library and published inputs."""
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
from random import Random
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def read(name):
    return json.loads((HERE / (name + ".json")).read_bytes())


CFG = read("protocol")


def check(ok, msg):
    if not ok:
        raise ValueError(str(msg))


def load():
    data = gzip.decompress((ROOT / CFG["input"]).read_bytes())
    pre = (ROOT / CFG["prefix"]).read_bytes()
    for raw, key in [(data, "uncompressed_sha256"), (pre, "prefix_sha256")]:
        check(hashlib.sha256(raw).hexdigest() == CFG[key], key)
    return json.loads(data), json.loads(pre)


class Block(NamedTuple):
    key: int
    pins: tuple
    targets: tuple
    role: str
    macro: int | None


class Stock:
    def __init__(self):
        self.ids = {}
        self.raw = {}
        self.size = {}
        self.width = {}
        self.service = {}
        self.build = {}
        self.teardown = {}

    def add(self, rec):
        key = json.dumps(rec, sort_keys=True, separators=(",", ":"))
        if key in self.ids:
            return self.ids[key]
        i = self.ids[key] = len(self.ids)
        self.raw[i] = rec
        n = self.size[i] = len(rec["word"])
        io = rec["inputs"] + rec["outputs"]
        width = self.width[i] = io + rec["private"]
        links = width + sum(len(g) - 1 for g in rec["word"])
        self.service[i] = 1 + io * 2 + n + width
        self.teardown[i] = n + links
        self.build[i] = 1 + 3*n + width + 2*links
        return i

    def options(self, source):
        graph = []
        for i, item in enumerate(source):
            lengths = []
            for count in range(1, min(4, len(source)-i) + 1):
                segment = source[i:i+count]
                n = sum(self.size[t.key] for t in segment)
                if count > 1 and (i+count == len(source) or n > 12 or any(
                        self.raw[t.key]["private"] or t.macro is not None for t in segment)):
                    break
                b = item
                if count > 1:
                    ys = tuple(t.targets[0] for t in segment)
                    xs = tuple(dict.fromkeys(x for t in segment for x in t.pins if x not in ys))
                    number = {w: j for j, w in enumerate(xs+ys)}
                    word, witnesses = [], []
                    for t in segment:
                        loc = t.pins + t.targets
                        raw = self.raw[t.key]
                        for op, *pins in raw["word"]:
                            word.append([op] + [number[loc[p]] for p in pins])
                        witnesses.extend(raw["witnesses"])
                    k = self.add(dict(inputs=len(xs), outputs=count, private=0,
                                      word=word, witnesses=witnesses))
                    b = Block(k, xs, ys, "bundle", None)
                lengths.append((b, n + 1 + sum(len(t.pins) for t in segment)))
            graph.append(lengths)
        return graph

    def choose(self, name, graph, held):
        fee = 0
        if name.startswith("arrival/"):
            end = len(graph)
            # Shortest path from the left, including the full length tie break.
            best = {0: (0, 0, (), ())}
            for j, options in enumerate(graph):
                for size, (b, effort) in enumerate(options, 1):
                    fee += effort + 2
                    price, calls, rank, path = best[j]
                    times = 1 if j + size == end else 2
                    lookup = len(held)+1 if held else 0
                    load = 0 if b.key in held else self.build[b.key]
                    value = (price + times * (self.service[b.key] + lookup + load),
                             calls + times, rank + (-size,), path + (b,))
                    if j + size not in best or value[:3] < best[j + size][:3]:
                        best[j + size] = value
            seq = best[end][3]
        elif name.startswith("groups/"):
            seq, i = [], 0
            while i < len(graph):
                b, charge = graph[i][-1]
                seq.append(b)
                i += len(b.targets)
                fee += charge
        else:
            seq = [row[0][0] for row in graph]
        return [(v, 0) for v in seq]+[(v, 1) for v in reversed(seq[:-1])], fee


def tasks(archive, prefix, name):
    base = "parts/" + name.split("/")[-1] if name.startswith(("arrival/", "groups/")) else name
    stock, tables = Stock(), []
    for phase in ("repeat", "unseen"):
        reference = archive["sets"][phase][base]
        row = reference["runs"][reference["policies"]["31"]["cold"]["run"]]
        entries = archive["prefix"][base]["programs"] + row["programs"]
        keys = list(map(stock.add, entries))
        notes = prefix["rows"] if phase == "repeat" else archive["unseen"]
        for task, note in zip(row["tape"], notes, strict=True):
            check(task["truth"] == note["table"], "table key")
            def item(k, x, y, role, macro):
                if not base.startswith("parts/"):
                    role = "whole"
                return Block(keys[k], tuple(x), tuple(y), role, macro)
            blocks = [item(*record) for record in task["forward"]]
            tables.append((task["parent"], note["scan"], stock.options(blocks)))
    return stock, tables


def stream(kind):
    a, b = list(range(8)), list(range(8, 16))
    if kind == "shuffled":
        x, order = 50201, a*8
        for _ in range(32):
            ids = b.copy()
            for j in range(7, 0, -1):
                x = (1664525*x+1013904223) & 0xffffffff
                k = x*(j+1) >> 32
                ids[j], ids[k] = ids[k], ids[j]
            order.extend(ids)
        return order
    if kind == "revisit":
        return a*8 + (b*8+a*8)*2
    if kind == "blocks":
        return a*8 + [v for v in b for _ in range(8)]*4
    return a*8 + (a if kind == "repeat" else b)*32


def exact_savings(stock, seq, cap):
    """Walk backward over retained intervals, keeping just one cut in memory.

    Any program that will never be used again can be cleared at its last use.
    At a demand only that key may enter or leave an optimal set. Between
    demands its other members can be carried without branching.
    """
    keys = tuple(dict.fromkeys(seq))
    bit = {k: 1 << i for i, k in enumerate(keys)}
    span = 1 << len(keys)
    size = [0] * span
    for mask in range(1, span):
        rest = mask & (mask-1)
        size[mask] = size[rest] + stock.size[keys[(mask ^ rest).bit_length()-1]]
    # A key is possible across a cut only when it occurs on both sides.
    past = [0]
    for k in seq:
        past.append(past[-1] | bit[k])
    future = 0
    after = {0: 0}
    absent = -10**18
    for i in range(len(seq)-1, -1, -1):
        k = seq[i]
        b = bit[k]
        mask = possible = past[i] & future & ~b
        before = {}
        setup = stock.build[k]
        while True:
            if size[mask] <= cap:
                # The two continuations differ by whether we retain this key.
                # On entry or removal of the key, charge a single tag update.
                drop = after[mask]
                keep = after.get(mask | b, absent)
                rent = mask.bit_count()
                before[mask] = max(drop, keep-1) - rent - bool(mask)
                if past[i] & b and size[mask | b] <= cap:
                    before[mask | b] = setup + max(drop-1, keep) - rent - 2
            if not mask:
                break
            mask = (mask-1) & possible
        after = before
        future |= b
    return after[0]


def offline(stock, seq, cap, whole):
    # Work with savings rather than the running invoice. Rigorous even if
    # intervals that overlap individually are incompatible when concatenated.
    last, offers = {}, [[] for _ in seq]
    cold = upper = 0
    for t, k in enumerate(seq):
        cold += stock.build[k] + stock.service[k]
        if k in last and stock.size[k] <= cap:
            gap = t - last[k]
            value = max(0, stock.build[k]-gap-1)
            upper += value
            q, r = divmod(value, gap)
            for i in range(gap if q else r):
                offers[last[k]+1+i].append((stock.size[k], q + (i < r)))
        last[k] = t
    per_slot = 0
    for bucket in offers:
        if not bucket:
            continue
        if sum(k for k, _ in bucket) <= cap:
            per_slot += sum(v for _, v in bucket)
            continue
        potential = {0: 0}
        for w, gain in bucket:
            for weight, price in list(potential.items()):
                if weight+w <= cap:
                    potential[weight+w] = max(price+gain, potential.get(weight+w, 0))
        per_slot += max(potential.values())
    result = dict(cold=cold, noPacking=cold-upper, lower=cold-per_slot)
    if whole:
        result["exact"] = cold - exact_savings(stock, seq, cap)
    return result


def replay(row, kind, stock, tables, memo):
    cap, name, policy, ban = (row[k] for k in ("cap", "name", "rule", "ban"))
    spent = high = peak = loads = admissions = rent = probes = parent = 0
    execution = returns = layout = scans = 0
    fees = dict(request=0, update=0, victim=0, history=0, expiry=0)
    suffix = {k: [0]*8 for k in ("macro", "node", "bundle", "whole")}
    held, past, planned, seq, deadline = {}, {}, {}, [], {}

    def used():
        return sum(stock.size[k] for k in held)

    for job, t in enumerate(stream(kind)):
        scratch, scan, graph = tables[t]
        if t not in planned:
            planned[t], fee = stock.choose(name, graph, held)
            layout += fee
            scans += scan
        parent += 2*scratch
        for b, inv in planned[t]:
            k = b.key
            seq.append(k)
            now = len(seq)
            if policy == "lease":
                fees["expiry"] += len(held)
                held = {j: use for j, use in held.items()
                        if 2*(now-use[0]) <= stock.build[j]-2}
            if policy == "gap":
                fees["expiry"] += len(held)
                held = {j: use for j, use in held.items() if now <= deadline[j]}
            rent += len(held)
            probes += bool(held)
            eligible = policy != "cold" and b.role != ban and stock.size[k] <= cap
            hit = k in held
            prior = past.get(k)
            fees["request"] += policy != "cold"
            fees["update"] += eligible
            take = eligible and not hit
            if policy == "lease" and eligible:
                fees["history"] += 1
                take = (take and prior is not None and prior[1] != job
                        and now-prior[0]+3 < stock.build[k])
            if policy == "gap" and eligible:
                fees["history"] += 1
                if prior is not None and prior[1] != job:
                    d = now-prior[0]
                    deadline[k] = now + min(stock.build[k]-3, 2*d)
                    take = take and d+3 < stock.build[k] and used()+stock.size[k] <= cap
                else:
                    take = False
            if policy == "first" and used()+stock.size[k] > cap:
                take = False
            if job >= 64:
                suffix[b.role][inv] += 1
                if hit:
                    _, j, old = held[k]
                    index = 2 if j == job else 4 if old == t else 6
                    suffix[b.role][index+inv] += 1
            if hit:
                check(eligible, "forbidden hit")
            else:
                if take:
                    while held and (policy == "one" or used()+stock.size[k] > cap):
                        del held[min(held, key=lambda j: held[j][0])]
                        fees["victim"] += 1
                    admissions += 1
                peak = max(peak, used()+stock.size[k])
                loads += 1
                spent += stock.build[k]
            past[k] = (now, job)
            if take or hit:
                held[k] = (now, job, t)
                high = max(high, used())
            execution += stock.size[k]
            returns += stock.width[k]
            spent += stock.service[k]
        if job == 63:
            pending = sum(stock.teardown[j]+1 for j in held)
            front = spent + 2*admissions + rent + probes + parent + layout + sum(fees.values()) - pending
    key = (cap, tuple(seq))
    if key not in memo:
        memo[key] = offline(stock, seq, cap, name.startswith(("whole/", "shortest")))
    bound = {k: v+parent for k, v in memo[key].items()}
    paid = name.endswith("/learned") or name == "shortest_plus"
    result = dict(name=name, cap=cap, rule=policy, ban=ban,
                  base=spent+2*admissions+rent+probes+parent, layout=layout,
                  policy=sum(fees.values()), learning=359978+scans if paid else 0,
                  front=front, loads=loads, hits=len(seq)-loads, calls=len(seq),
                  high=high, peak=peak, admissions=admissions, rent=rent, probes=probes,
                  parent=parent, execution=execution, returns=returns,
                  fees=fees, suffix=suffix, bound=bound)
    check(result == row, (name, kind, cap, policy, ban,
                          {k: (result[k], row.get(k)) for k in result if result[k] != row.get(k)}))
    return result

def check_inputs(raw):
    for seed, where in ((36004, "prefix"), (36005, "repeat"), (36005, "unseen")):
        rng = Random(seed)
        if where == "prefix":
            queries = raw["sets"]["repeat"]["shortest"]["runs"][0]["tape"]
            logs = raw["prefix"]["shortest"]["service"]
        else:
            case = raw["sets"][where]["shortest"]
            ref = case["runs"][case["policies"]["31"]["cold"]["run"]]
            queries, logs = ref["tape"], ref["service"]
        for i, y in enumerate(logs["outputs"]):
            x, dirty = divmod(rng.getrandbits(7), 2)
            truth = int(queries[i % 8]["truth"], 16)
            check((dirty ^ ((truth >> x) & 1)) == y, "Python input stream")


def main():
    archive, prefix = load()
    total, more = Counter(), Counter()
    for cohort in CFG["cohorts"]:
        raw = archive[cohort]
        check_inputs(raw)
        panels = {w: read(cohort + "-" + w) for w in CFG["workloads"]}
        extra = read("extra-"+cohort)
        for w, items in panels.items():
            items.extend(extra[w])
        for w in ("shuffled", "revisit"):
            panels[w] = extra[w]
        for name in CFG["layouts"]:
            stock, tables = tasks(raw, prefix["prefix"][cohort], name)
            memo = {}
            fronts = {}
            for w, group in panels.items():
                observed = set()
                for row in group:
                    if row["name"] != name:
                        continue
                    replay(row, w, stock, tables, memo)
                    key = (row["cap"], row["rule"], row["ban"])
                    check(key not in observed, "duplicate run")
                    observed.add(key)
                    check(fronts.setdefault(key, row["front"]) == row["front"], "prefix")
                    counts = more if row["rule"] == "gap" or w not in CFG["workloads"] else total
                    counts["runs"] += 1
                    counts["calls"] += row["calls"]
                    counts["hits"] += row["hits"]
                    counts["gates"] += row["execution"]
                check(len(observed) == len(fronts), "missing run")
        print("verified", cohort, flush=True)
    expected = read("results")["totals"]
    check(all(total[k] == expected[k] for k in total) and total["runs"] == 1998, total)
    expected2 = read("extra-results")["extra"]
    check(all(more[k] == expected2[k] for k in more) and more["runs"] == 2052, more)
    print(dict(total), dict(more))


if __name__ == "__main__":
    main()

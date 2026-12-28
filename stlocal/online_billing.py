"""M50. Reconstruct the invoices from the M36 gate languages without the JS runner."""
from functools import lru_cache
import json
from random import Random
from typing import NamedTuple


def check(ok, message):
    if not ok:
        raise ValueError(message)


class Block(NamedTuple):
    key: int
    pins: tuple
    targets: tuple
    role: str
    macro: int | None


class Stock:
    def __init__(self):
        self.ids = {}
        self.truths = []
        self.checked = set()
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
            stock.truths.append(int(task["truth"], 16))
            tables.append((task["parent"], note["scan"], stock.options(blocks)))
    return stock, tables


def stream(kind):
    check(kind in ("blocks", "shuffled", "revisit", "change", "repeat"), "invalid workload")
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
    @lru_cache(maxsize=96)
    def feasible(available):
        if available == 0:
            return (0,)
        rest = available & (available-1)
        low = available ^ rest
        previous = feasible(rest)
        return previous + tuple(m | low for m in previous if size[m | low] <= cap)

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
        possible = past[i] & future & ~b
        before = {}
        setup = stock.build[k]
        for mask in feasible(possible):
            # The two continuations differ by whether we retain this key.
            # On entry or removal of the key, charge a single tag update.
            drop = after[mask]
            keep = after.get(mask | b, absent)
            rent = mask.bit_count()
            before[mask] = max(drop, keep-1) - rent - bool(mask)
            if past[i] & b and size[mask | b] <= cap:
                before[mask | b] = setup + max(drop-1, keep) - rent - 2
        after = before
        future |= b
    feasible.cache_clear()
    return after[0]


@lru_cache(maxsize=32768)
def packed(cap, offers):
    if sum(k for k, _ in offers) <= cap:
        return sum(v for _, v in offers)
    choices = [0]*(cap+1)
    for size, gain in offers:
        for i in range(cap, size-1, -1):
            improvement = choices[i-size] + gain
            if improvement > choices[i]:
                choices[i] = improvement
    return choices[cap]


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
    per_slot = sum(packed(cap, tuple(sorted(bucket))) for bucket in offers if bucket)
    result = dict(cold=cold, noPacking=cold-upper, lower=cold-per_slot)
    if whole:
        result["exact"] = cold - exact_savings(stock, seq, cap)
    return result


def invoice(name, cap, policy, ban, kind, stock, tables, memo, *, trace=None):
    """Charge the entire stream. Future demand is used in offline() only."""
    spent = high = peak = loads = admissions = rent = probes = parent = 0
    execution = returns = layout = scans = 0
    fees = dict(request=0, update=0, victim=0, history=0, expiry=0)
    suffix = {k: [0]*8 for k in ("macro", "node", "bundle", "whole")}
    held, past, planned, seq, deadline = {}, {}, {}, [], {}
    ids = {}

    def used():
        return sum(stock.size[k] for k in held)

    for job, t in enumerate(stream(kind)):
        scratch, scan, graph = tables[t]
        if t not in planned:
            planned[t], fee = stock.choose(name, graph, held)
            proof = (t, tuple(planned[t]))
            if proof not in stock.checked:
                check_layout(stock, t, scratch, planned[t])
                stock.checked.add(proof)
            layout += fee
            scans += scan
        parent += 2*scratch
        for b, inv in planned[t]:
            k = b.key
            seq.append(k)
            now = len(seq)
            if trace is not None:
                ids.setdefault(k, len(ids))
                previous = tuple(held)
            if policy == "lease":
                fees["expiry"] += len(held)
                held = {j: use for j, use in held.items()
                        if 2*(now-use[0]) <= stock.build[j]-2}
            if policy == "gap":
                fees["expiry"] += len(held)
                held = {j: use for j, use in held.items() if now <= deadline[j]}
            if trace is not None:
                expired = [ids[j] for j in previous if j not in held]
                victims = []
                billed = len(held)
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
            origin = 0
            if hit:
                check(eligible, "forbidden hit")
                _, j, old = held[k]
                origin = 1 if j == job else 2 if old == t else 3
            else:
                if take:
                    while held and (policy == "one" or used()+stock.size[k] > cap):
                        victim = min(held, key=lambda j: held[j][0])
                        if trace is not None:
                            victims.append(ids[victim])
                        del held[victim]
                        fees["victim"] += 1
                    admissions += 1
                peak = max(peak, used()+stock.size[k])
                loads += 1
                spent += stock.build[k]
            if job >= 64:
                suffix[b.role][inv] += 1
                if hit:
                    suffix[b.role][2*origin+inv] += 1
            past[k] = (now, job)
            if take or hit:
                held[k] = (now, job, t)
                high = max(high, used())
            if trace is not None:
                trace.append(dict(t=now, job=job, table=t, id=ids[k], role=b.role, back=bool(inv),
                                  hit=hit, origin=origin, admit=take, expired=expired, victims=victims,
                                  rent=billed, sites=used(), size=stock.size[k],
                                  active=sorted(ids[j] for j in held),
                                  deadline=deadline.get(k) if k in held else None))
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
    if trace is not None:
        trace.append(dict(teardown=sorted(ids[j] for j in held), sites=0))
    check(high <= cap and bound["lower"] <= bound.get("exact", bound["lower"]) <=
          spent+2*admissions+rent+probes+parent, "resident capacity or bound")
    paid = name.endswith("/learned") or name == "shortest_plus"
    result = dict(name=name, cap=cap, rule=policy, ban=ban,
                  base=spent+2*admissions+rent+probes+parent, layout=layout,
                  policy=sum(fees.values()), learning=359978+scans if paid else 0,
                  front=front, loads=loads, hits=len(seq)-loads, calls=len(seq),
                  high=high, peak=peak, admissions=admissions, rent=rent, probes=probes,
                  parent=parent, execution=execution, returns=returns,
                  fees=fees, suffix=suffix, bound=bound)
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


def check_layout(stock, task, scratch, commands):
    """Use 128 bits as 128 parallel tests, one for each (address, dirty output).

    The binding for each external port is checked on every application. Gate
    operations act on ordered lanes, including temporary and cleanup lanes.
    """
    full = (1 << 128) - 1
    digits = [sum(((x >> place) & 1) << x for x in range(128))
              for place in range(6, -1, -1)]
    initial = digits[:6] + [0]*scratch + digits[-1:]
    truth = stock.truths[task]
    expected = initial.copy()
    expected[-1] ^= sum(((truth >> (x//2)) & 1) << x for x in range(128))

    def apply(frame, b, back):
        rec = stock.raw[b.key]
        pins = b.pins + b.targets
        check(len(pins) == len(set(pins)) and all(0 <= v < len(frame) for v in pins), "binding")
        check(len(b.pins) == rec["inputs"] and len(b.targets) == rec["outputs"], "arity")
        local = [frame[j] for j in b.pins] + [0]*rec["private"] + [frame[j] for j in b.targets]
        keep = local[:-len(b.targets)]
        for op, *ports in reversed(rec["word"]) if back else rec["word"]:
            check(len(ports) == {"X": 1, "CX": 2, "CCX": 3}[op], "gate type")
            check(len(set(ports)) == len(ports) and all(0 <= j < len(local) for j in ports), "gate")
            value = full
            for control in ports[:-1]:
                value &= local[control]
            local[ports[-1]] ^= value
        check(local[:len(keep)] == keep, "dirty private bits or modified source")
        for j, target in enumerate(b.targets, len(keep)):
            frame[target] = local[j]

    current = initial.copy()
    for b, back in commands:
        apply(current, b, back)
    check(current == expected, "incorrect public result")
    for b, back in reversed(commands):
        apply(current, b, not back)
    check(current == initial, "layout did not invert")

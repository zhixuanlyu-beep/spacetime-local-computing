"""M57. Stream the current job through a bounded controller; retain external invoices only."""
from typing import NamedTuple

from .evidence import canonical
from .finite_store import Store, label, pack
from .online_billing import Block, Stock, check_layout


class Call(NamedTuple):
    tag: int
    size: int
    load: int
    service: int
    width: int
    role: str
    reverse: int


class Request(NamedTuple):
    truth: int
    index: int
    ends: int
    macros: tuple
    planner: int
    scan: int
    parent: int
    calls: tuple


def policies(cfg):
    for name in cfg["methods"]:
        for rule in cfg["rules"]:
            yield name, rule, ""
            if rule != "cold" and name.startswith("groups/"):
                yield name, rule, "bundle"
                if name.endswith("/learned"):
                    yield name, rule, "macro"


def request(table, name, programs):
    # A fresh request includes only its own description. Tests do not depend on hit status.
    stock = Stock()
    truth = int(table["truth"], 16)
    stock.truths.append(truth)
    row = table["methods"][name]
    endmask = nodes = gates = 0
    blocks = []
    forward = []
    for key, sources, targets, role in row["forward"]:
        desc = programs[key]
        tag = label(canonical(desc))
        if tag != int(key, 16):
            raise ValueError("changed program label")
        i = stock.add(desc)
        if targets != list(range(6+nodes, 6+nodes+len(targets))):
            raise ValueError("wrong chunk boundary")
        nodes += len(targets)
        gates += stock.size[i]
        endmask |= 1 << (nodes-1)
        forward.append(Call(tag, stock.size[i], stock.build[i], stock.service[i],
                            stock.width[i], role, 0))
        blocks.append(Block(i, tuple(sources), tuple(targets), role, None))
    if (gates != row["primitive"] or nodes != row["parent"]+1 or len(blocks[-1].targets) != 1
            or not 1 <= nodes <= 63):
        raise ValueError("inconsistent parent frame")
    commands = [(b, False) for b in blocks]+[(b, True) for b in reversed(blocks[:-1])]
    check_layout(stock, 0, row["parent"], commands)
    calls = forward+[c._replace(reverse=1) for c in reversed(forward[:-1])]
    learned = name.endswith("/learned")
    macros = tuple(map(tuple, table["macros"])) if learned else ()
    if len(macros) != sum(c.role == "macro" for c in forward):
        raise ValueError("unreconstructible macro substitutions")
    return Request(truth, label(truth.to_bytes(8, "big")), endmask, macros, row["plan"],
                   table["scan"] if learned else 0, 2*row["parent"], tuple(calls))


def service(jobs, policy, cap, banks, trace=None):
    name, rule, ban = policy
    learned = name.endswith("/learned")
    planned = learned or name.startswith("groups/")
    store = Store(cap, rule, banks, planned)
    layout = store.layouts
    planner = scans = parent = visit = setup = executed = returned = paid = misses = 0
    # No observer data are passed to Store. Origin attribution is retrospective.
    suffix = {k: [0]*8 for k in ("whole", "node", "macro", "bundle")}
    sources = {}
    front = None

    def receipt(closed):
        costs = dict(build=setup, serve=paid, parent=parent, rent=store.rent, probe=store.probes,
                     tags=2*store.admit, planner=planner, scans=scans, training=359978*learned)
        fees = store.decisions()
        traffic = store.operations(closed)
        return dict(cost=costs, fees=fees, traffic=traffic, charge=sum(costs.values())+
                    sum(fees.values())+sum(traffic.values()), words=store.words,
                    hits=store.hits, calls=visit, admissions=store.admit, expired=store.expired,
                    history_replaced=store.collisions, layout_replaced=layout.replaced,
                    layout_hits=layout.hits, layout_misses=misses, layout_overflow=layout.overflow,
                    tag_block=store.full_tags, gate_block=store.full_sites,
                    live_gates=store.live, live_slots=store.occupancy, peak=store.peak,
                    gate_work=executed, lane_returns=returned)

    for job, item in enumerate(jobs):
        store.begin()
        hit_plan = False
        if planned:
            saved, occupied = layout.lookup(item.truth, item.index)
            if saved is None:
                planner += item.planner
                scans += item.scan
                misses += 1
                layout.insert(item.index, pack(item.truth, item.ends, item.macros), occupied)
            else:
                # The decoded record must select the exact substitution and every endpoint.
                if saved != (item.truth, item.ends, item.macros):
                    raise ValueError("layout cannot reconstruct current program")
                hit_plan = True
        parent += item.parent
        for call in item.calls:
            tag, size, load, serve, width, role, inv = call
            visit += 1
            event = None
            if trace is not None:
                event = dict(job=job, visit=visit, truth=f"{item.truth:016x}", layout=hit_plan,
                             role=role, backward=bool(inv), tag=tag, size=size)
            hit = store.visit(tag, size, load, role != ban, event)
            origin = 0
            if hit:
                j, t = sources[tag]
                origin = 1 if j == job else 2 if t == item.truth else 3
            else:
                setup += load
            if role != ban:
                sources[tag] = job, item.truth
            if job >= 64:
                row = suffix[role]
                row[inv] += 1
                if origin:
                    row[origin*2+inv] += 1
            paid += serve
            executed += size
            returned += width
            if event is not None:
                event.update(origin=origin, setup=0 if hit else load, serve=serve,
                             invoice=receipt(False)["charge"])
                trace.append(event)
        if job == 63:
            # Include accrued structural retirement, reserving final word clearance for close.
            front = receipt(False)
            front["state"] = [f"{w:032x}" for w in store.snapshot()]
            if len(front["state"]) != front["words"]:
                raise ValueError("unaccounted persistent state")
    if front is None:
        raise ValueError("prefix never completed")
    final_rows = store.close()
    if any(store.snapshot()):
        raise ValueError("uncleared decision state")
    result = receipt(True)
    result.update(suffix=suffix, retired=final_rows)
    if (sum(sum(v[:2]) for v in suffix.values()) != visit-front["calls"]
            or sum(sum(v[2:]) for v in suffix.values()) != store.hits-front["hits"]
            or store.live > cap or store.peak > cap+512
            or store.words > 1+banks[0]+banks[1]+4*banks[2]):
        raise ValueError("impossible bill")
    return front, result


def price(row, rate=1, trained=True):
    return (row["charge"]+(rate-1)*sum(row["traffic"].values())
            - (0 if trained else row["cost"]["training"]))


def productive(row, role):
    return sum(row["suffix"][role][4::2]) > 0


def compare(rows, rate=1, trained=True):
    """Paired results only, under the registered primary and sensitivity tariffs."""
    money = {k: price(v, rate, trained) for k, v in rows.items()}

    def best(labels):
        return min((money[k], k) for k in labels)

    def control(k):
        return (not k.startswith("groups/learned:") or k.endswith(":cold")
                or k.count(":") == 2)

    def nocontrol(k):
        return (k.startswith(("shortest:", "parts/")) or
                (k.startswith("groups/no_book:") and (k.endswith(":cold") or k.count(":") == 2)))

    whole = {r: money["shortest:"+r] for r in ("gap", "lru", "one", "cold")}
    group = best(k for k in money if k.startswith("groups/"))
    unrestricted = best(k for k in money if k.startswith("groups/") and k.count(":") == 1)
    ceiling = best(k for k in money if control(k))
    simple = best(k for k in money if nocontrol(k))
    attain, passes, ordinary = [], [], []
    for rule in ("gap", "lru", "one"):
        k = "groups/learned:"+rule
        if productive(rows[k], "macro") and productive(rows[k], "bundle"):
            attain.append(rule)
            if money[k] < ceiling[0]:
                passes.append(rule)
        other = "groups/no_book:"+rule
        if productive(rows[other], "bundle") and money[other] < simple[0]:
            ordinary.append(rule)
    return dict(whole=whole, group=group, unrestricted=unrestricted, best=best(money),
                limit=ceiling, no_book_limit=simple,
                eligible=attain, passes=passes, no_book=ordinary,
                gap_delta={k: whole["gap"]-v for k, v in {**whole, "group": group[0]}.items()
                           if k != "gap"})

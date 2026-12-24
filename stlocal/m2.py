"""Bounded discovery and selected all-schedule certificates."""
from hashlib import sha256

from .evidence import canonical
from .logic import Gate, bit_rows
from .net import Net, Cut
from .search import contracts, counterexample, encode, search, word_at


def certify(task, word):
    net = Net(task.width, word)
    rows = []
    for src, dst in task.cases():
        start, end = net.load(src), Cut(dst, net.ends)
        fw = net.explore(start, end)
        bw = net.explore(end, start, backward=True)
        if fw != bw:
            raise ValueError("unmatched forward and backward reachability")
        rows.append({"in": src, "out": dst, "reachability": fw})
    return rows


def selection(task, ops, col):
    rank = col.find(0)
    if rank < 0:
        return None
    word = word_at(ops, rank)
    selected = {"name": task.name, "rank": rank, "width": task.width,
                "word": [g.as_list() for g in word], "scope": "all-finite-elementary",
                "cases": certify(task, word)}
    selected["fingerprint"] = sha256(canonical(selected)).hexdigest()
    return selected


def environment_transfer(rep):
    """Controlled bit swap on each lane, including the B tag and arbitrary dirty targets."""
    width = len(encode(rep, 0))
    gates = [Gate("CX", ports) for i in range(width)
             for ports in [(i, i + width), (i + width, i), (i, i + width)]]
    net = Net(2 * width, gates)
    rows = []
    for bit in range(2):
        src = encode(rep, bit)
        for env in bit_rows(width):
            start = net.load(src + env)
            end = Cut(env + src, net.ends)
            rows.append({"before": start.bits, "after": end.bits,
                         "clean_environment_in": not any(env),
                         "proof": net.explore(start, end)})
            net.explore(end, start, backward=True)
    return {"environment_bits": width, "events": len(gates), "cases": rows}


def artifacts():
    tasks = contracts()
    catalog = {}
    probes = bytearray()
    inventory = {}
    for w in sorted({t.width for t in tasks}):
        group = [t for t in tasks if t.width == w]
        ops, columns = search(group)
        inventory[str(w)] = {"alphabet": [g.as_list() for g in ops],
                             "candidates": len(columns[0]), "contracts": len(group)}
        for task, col in zip(group, columns):
            example = next((i for i, code in enumerate(col) if code > 1), None)
            if example is None:
                example = next((i for i, code in enumerate(col) if code), None)
            catalog[task.name] = {
                "width": task.width, "offset": len(probes), "count": len(col),
                "compatible": col.count(0), "weak": len(col) - col.count(1),
                "selected": selection(task, ops, col),
                "rejection": (counterexample(task, ops, example, col[example])
                              if example is not None else None)}
            probes.extend(col)
    result = {"inventory": inventory, "catalog": catalog,
              "covered": sum(c["selected"] is not None for c in catalog.values()),
              "assignments": len(probes),
              "transfers": {r: environment_transfer(r) for r in "AB"}}
    return result, {"M2-probes.bin.gz": bytes(probes)}

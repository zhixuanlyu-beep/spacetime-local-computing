"""Capture M49 first programs without a continuation interface."""
from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
import gzip
from hashlib import sha256
from multiprocessing import get_context
import sys

from .delivery_domain import generate, groups, manifest, material, placement
from .edition import spec
from .evidence import canonical
from .logic import bit_rows
from .native_search import POLICIES, classify, probe
from .protocol import ROOT

FROZEN = ROOT/"experiments/m49_first.json.gz"


def gate_probe(n, program, samples, limits):
    net = program.net()
    if program.width > limits["per_probe_space"]:
        raise ValueError("probe width")
    readings, bills = [], []
    for policy in POLICIES:
        data = []
        for bits in samples:
            start = net.load(program.frame(bits[:n], bits[n:]))
            end = net.run(start, policy, limit=limits["per_probe_work"])
            if end.final.edges != net.ends or len(end.order) != len(program.gates):
                raise ArithmeticError("incomplete probe")
            x = end.final.bits
            data.append("W" if any(x[n:-1]) else "X" if x[:n] != bits[:n] else str(x[-1]))
        readings.append("".join(data))
        bills.append((len(net.gates)*len(samples), len(net.gates), net.width))
    return [*classify(n, readings), len(net.gates), *readings, *bills]


def measure(n, group, program, samples, limits):
    _, mode, engine = group.split("/")
    if engine == "reversible":
        return gate_probe(n, program, samples, limits)
    return probe(n, program, engine, mode, samples, limits)


def first(ids, rows):
    hits = {}
    for rank, ident in enumerate(ids, 1):
        truth = rows[str(ident)]["observation"][0]
        if truth is not None:
            hits.setdefault(str(truth), [rank, ident])
    return hits


def capture(group):
    cfg = spec("M49")
    n = cfg["n"]
    items = generate(n, group)
    panel, selected = manifest(n, group, items, cfg)
    engine = group.split("/")[-1]
    limits = spec("M27")["limits"]
    samples = tuple(bit_rows(n+1))
    rows = {}
    for i in selected:
        program = material(n, group, items[i-1])
        rows[str(i)] = {"core": placement(program, engine),
                        "observation": measure(n, group, program, samples, limits)}
    for order in panel["orders"].values():
        order["first"] = first(order["ids"], rows)
    print("M49 captured", group, len(rows), flush=True, file=sys.stderr)
    return {**panel, "rows": rows}


def blind(workers=1):
    if type(workers) is not int or workers < 1:
        raise ValueError("invalid worker count")
    names = groups(spec("M49"))
    if workers == 1:
        return {k: capture(k) for k in names}
    with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn")) as pool:
        return dict(zip(names, pool.map(capture, names), strict=True))


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--freeze", action="store_true")
    p.add_argument("--workers", type=int, default=1)
    args = p.parse_args()
    raw = canonical(blind(args.workers))
    if args.freeze:
        with FROZEN.open("xb") as out:
            out.write(gzip.compress(raw, mtime=0))
    elif gzip.decompress(FROZEN.read_bytes()) != raw:
        raise ArithmeticError("different capture")
    print("sha256", sha256(raw).hexdigest())


if __name__ == "__main__":
    main()

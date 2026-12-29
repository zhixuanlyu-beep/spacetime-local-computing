"""M53 retrospective check. Rank, decode and reconstruct the fresh-record archive."""
from collections import Counter
import gzip
from hashlib import sha256
from itertools import product
import json

from .chamber import Ring
from .evidence import canonical, parse
from .local_issuer import Issuer
from .protocol import ROOT
from .record_effects import ZERO
from .record_return import Codebook, Returns
from .record_service import issue, run

PROTOCOL = "2658e9bf77a8f3e6936149a392c2c9f88195a8f662ece7641bf306dc8641b475"


def protocol():
    data = (ROOT/"experiments/m53_return.json").read_bytes()
    cfg = parse(data)
    if (sha256(data).hexdigest() != PROTOCOL or
            sha256((ROOT/"results/M53.json").read_bytes()).hexdigest() != cfg["primary_sha256"]):
        raise ValueError("changed extension or primary")
    return cfg


def stored():
    keys = parse((ROOT/"results/M53.json").read_bytes())["raw_sha256"]
    name = "M53-histories.json.gz"
    data = gzip.decompress((ROOT/"results"/name).read_bytes())
    if sha256(data).hexdigest() != keys[name]:
        raise ValueError("changed histories")
    return parse(data)


def verify_rows(d, rows, clock, q):
    count = Counter()
    for n, entry in enumerate(rows, 1):
        book = Codebook(d, n)
        table = entry["histories"]
        if book.size != len(table):
            raise ArithmeticError(("support size", d, n))
        for j, value in enumerate(sorted(map(int, table))):
            if (book.unrank(j) != value or book.rank(value) != j
                    or book.encode(value, 0) != (0, j) or book.encode(0, j, True) != (value, 0)):
                raise ArithmeticError(("coding", d, n, value))
            want = d.matrix(value, n, clock, q)
            if want == ZERO or want != table[str(value)]:
                raise ArithmeticError(("wrong record effect", d, n, value, want, table[str(value)]))
            count["nonzero"] += 1
            count["phase_sensitive"] += bool(want[2] or want[3])
    return count


def stress():
    """Additional regression after the geometry scan. Exercise ten early reflections."""
    t, s, x, horizon = 13, 2, 16, 12
    ring = Ring(s, t)
    board = Issuer(ring, 0)
    rows = []
    for early in (0, 1):
        f = (1 << 11)-2+(early << 11)
        d = Returns.chain(t, f, x-s-3)
        plan = issue(board, f << 1, x, horizon, "high", horizon)
        for clock, q in product(("z", "k1"), (0, 1)):
            items = run(board, f << 1, x, plan, clock, q, "fresh")
            counts = verify_rows(d, items, clock, q)
            rows.append([f, clock, q, dict(counts), items[d.a-1]["histories"]["0"]])
    return rows


def study():
    cfg = protocol()
    lengths = cfg["extension"]["lengths"]
    total, widths, tables, tested = Counter(), Counter(), {}, set()
    for key, device in stored().items():
        s, t, seed, site = map(int, key.split("/"))
        d = Returns.chain(t, seed >> (s-1), site-s-3)
        for prep, case in device["effects"].items():
            clock, q = prep.split("/")
            total.update(verify_rows(d, case["fresh"], clock, int(q)))
        stats = []
        for n in lengths:
            book = Codebook(d, n)
            if d.a == d.b:
                h = [1]
                for j in range(1, n-d.a+2):
                    h.append(h[max(j-d.left, 0)] + h[max(j-d.right, 0)])
                if book.size != h[-1]:
                    raise ArithmeticError("renewal count mismatch")
            for r in {0, book.size//2, book.size-1}:
                w = book.unrank(r)
                if book.encode(w, 0) != (0, r) or book.encode(0, r, True) != (w, 0):
                    raise ArithmeticError("long record round trip")
            stats.append([n, str(book.size), book.width])
            if n == 8:
                widths[str(book.width)] += 1
                signature = tuple(book.unrank(i) for i in range(book.size))
                if signature not in tested:
                    tested.add(signature)
                    for value, r in product(range(1 << n), range(1 << book.width)):
                        image = book.encode(value, r)
                        if book.encode(*image, back=True) != (value, r):
                            raise ArithmeticError("extension not reversible")
                        total["basis_pairs"] += 1
        tables[key] = {"lengths": [d.left, d.right], "arrivals": [d.a, d.b],
                       "early_reflections": d.meeting(), "sizes": stats}
    return {"protocol": PROTOCOL, "devices": len(tables), "languages_at_8": len(tested),
            "counts": dict(total), "widths_at_8": dict(widths),
            "tables_sha256": sha256(canonical(tables)).hexdigest(), "tables": tables,
            "post_scan_regression": stress()}


def main():
    print(json.dumps(study(), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

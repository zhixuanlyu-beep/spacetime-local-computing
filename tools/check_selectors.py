"""Independent bit-plane reconstruction for the post-hoc IC prior."""
import gzip
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.check_native import columns, inputs, match, reference


def cases(n, mode):
    ones = (1 << (2 << n))-1
    lanes = columns(n)
    values = (lanes if mode == "direct" else lanes[:-1])+[0, ones]

    def select(a, b, c):
        return (a & b) | ((ones ^ a) & c)

    yield from values
    for x, y, z in product(values, repeat=3):
        yield select(x, y, z)
    for pos in range(3):
        for a, b, c, d, e in product(values, repeat=5):
            if pos == 0:
                yield select(select(a, b, c), d, e)
            if pos == 1:
                yield select(a, select(b, c, d), e)
            if pos == 2:
                yield select(a, b, select(c, d, e))


def verify():
    primary, native = inputs()
    doc = json.loads((ROOT/"benchmarks/M27-selectors.json").read_bytes())
    evidence = gzip.decompress((ROOT/"benchmarks/M27-selectors.json.gz").read_bytes())
    match(sha256(evidence).hexdigest(), doc["raw_sha256"])
    protocol = (ROOT/"experiments/m27_selectors.json").read_bytes()
    match(sha256(protocol).hexdigest(), doc["protocol"])
    raw = json.loads(evidence)
    results = {}
    for key, panel in doc["panels"].items():
        w, mode = key.split("/")
        n = int(w)
        quota = 1885 if n == 2 else 9155
        y = columns(n)[-1]
        first = {}
        for rank, mask in enumerate(cases(n, mode), 1):
            output = mask if mode == "direct" else mask ^ y
            f = output ^ y
            code = format(output, f"0{2 << n}b")[::-1]
            truth = None
            if all(((f >> i) & 3) in (0, 3) for i in range(0, 2 << n, 2)):
                truth = sum((f >> (2*j) & 1) << j for j in range(1 << n))
                first.setdefault(truth, rank)
            if rank <= quota:
                for engine in ("IC-P", "IC-S"):
                    cell = raw[key][engine]["rows"][rank-1]
                    match(cell[0], truth)
                    match(cell[3:5], [code, code])
        observed = sorted(t for t, r in first.items() if r <= quota)
        results[key] = quota, len(observed), len(first)
        for engine in ("IC-P", "IC-S"):
            counts = panel[engine]
            match(counts["executed"], quota)
            match(counts["semantic_full_count"], len(first))
            match(counts["observed"], observed)
            match(counts["service"]["served"], observed)
            match(counts["all_syntax"], rank)
            match(len(raw[key][engine]["rows"]), quota)
            for k, control in counts["controls"].items():
                tables = {t for t, r in first.items() if r <= int(k)}
                match(control["observed"], len(tables))
                rev = {t for t, r in enumerate(primary["panels"][key]["reversible"]["discovery"]["first"])
                       if r and r <= int(k)}
                match(control["ic_only"], sorted(tables-rev))
                match(control["reversible_only"], sorted(rev-tables))
            for truth in observed:
                for tag, case in raw[key][engine]["first"][str(truth)]["contexts"].items():
                    digest, count = reference(n, truth, tag)
                    for order in ("fifo", "lifo"):
                        match(case["orders"][order]["digest"], digest)
                    match(case["wrong_order"], count)
        if mode == "direct":
            for t, repaired in panel["repairs"].items():
                ranks = [i for i, row in enumerate(native[key]["IC-S"]["rows"], 1) if row[0] == int(t)]
                rows = raw[key]["repairs"][t]
                match(ranks, [row["rank"] for row in rows])
                ok = [row["rank"] for row in rows if row["served"]]
                match(repaired["served"], len(ok))
                match(repaired["first_served"], min(ok) if ok else None)
    return results


if __name__ == "__main__":
    for key, result in verify().items():
        print(key, result)

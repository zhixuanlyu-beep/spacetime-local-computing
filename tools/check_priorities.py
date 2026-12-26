"""M35 independent census, order, meter and continuation cross-checks."""
from collections import Counter
from hashlib import sha256
import gzip
from itertools import islice, product
import json
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.check_native import (canonical, columns, inputs, match, matchings,
                                reversible_signals, words)


def rebuild(trees, name, n, mode):
    if name.startswith("random_"):
        shuffled = list(range(1, len(trees)+1))
        Random(int(name[7:])).shuffle(shuffled)
        return shuffled
    if name in ("original", "reverse"):
        base = list(range(1, len(trees)+1))
        return base[::-1] if name == "reverse" else base
    # Generate the preferred band directly, before appending its complement.
    m = n+2+(mode == "direct")
    labels = {canonical(t): i for i, t in enumerate(trees, 1)}
    chosen = list(range(1, m+1))
    slots = list(product(range(m), repeat=3))
    if name == "ports":
        slots.sort(key=lambda row: (mode == "direct" and row[0] != n,
                                    3-len(set(row)), n-len(set(row) & set(range(n)))))
    elif name != "shape":
        raise ValueError("unknown ordering")
    chosen.extend(labels[canonical([1, 1, a, [1, 0, b, c]])] for a, b, c in slots)
    remaining = sorted(set(labels.values())-set(chosen))
    return chosen+remaining


def scalar_gates(n, mode, tree, context, bits, inverse=False):
    """Evaluate an unrolled word. Require clean scratch even on the return path."""
    values = list(bits)
    gates = [op[1:] for op in tree]
    if mode == "wrapped":
        values.insert(n, 0)
        gates += [[n, n+1]]+gates[::-1]
    y = n+int(mode == "wrapped")
    if context == "or_last":
        gates += [[n-1, y+1], [y, y+1], [n-1, y, y+1]]
    elif context == "and":
        gates.append([0, y, y+1])
    elif context == "xor":
        gates += [[0, y+1], [y, y+1]]
    for op in reversed(gates) if inverse else gates:
        if all(values[i] for i in op[:-1]):
            values[op[-1]] ^= 1
    if mode == "wrapped":
        match(values.pop(n), 0)
    return values


def check_service(n, mode, engine, tree, item):
    # Every row of all four boundaries, including initial decode failures.
    # The alternate reducer shares the wiring but no queue or splicing routine.
    from stlocal.native import NativeIC
    from tools.check_cells import alternative
    truth = item["truth"]
    match(item["program"], tree)
    seen = 0
    rejected = {"G": "garbage or wrong cell accounting", "A": "missing or aliased output",
                "B": "residual bare cycle", "U": "undecodable IC output"}
    failed = []
    for label in ("alone", "and", "xor", "or_last"):
        results = item["cases"][label]
        match(len(results), 2)
        context = None if label == "alone" else label
        if engine != "reversible":
            a, b = (NativeIC(n, tree, engine[-1], mode, context, inv) for inv in (False, True))
        actual, bad, errors, missing = [], [], [], []
        first = None
        for i, bits in enumerate(product(range(2), repeat=n+1+int(bool(context)))):
            seen += 1
            x = bits[:n]
            y = bits[n] ^ (truth >> int("".join(map(str, x)), 2) & 1)
            target = list(x)+[y]
            if context:
                extra = {"or_last": x[-1] | y, "and": x[0] & y, "xor": x[0] ^ y}[label]
                target.append(bits[-1] ^ extra)
            if engine == "reversible":
                out = scalar_gates(n, mode, tree, context, bits)
                back = scalar_gates(n, mode, tree, context, out, True)
            else:
                out = alternative(a, bits, 100000, 10000)
                if isinstance(out, str):
                    out, back = rejected[out], None
                else:
                    back = alternative(b, out, 100000, 10000)
                    if isinstance(back, str):
                        back = rejected[back]
            actual.append([out, back])
            if out != target:
                bad.append(i)
            if back is None:
                missing.append(i)
            elif back != list(bits):
                errors.append(i)
            if first is None and (out != target or back != list(bits)):
                first = [list(bits), target, out, back]
        if first is not None:
            failed.append(label)
        for result in results:
            match(len(actual), result["rows"])
            match(first, result["first_error"])
            match(sha256(canonical(actual)).hexdigest(), result["data"])
            match(bad, result["forward_wrong"])
            match(errors, result["inverse_wrong"])
            match(missing, result["no_inverse"])
    match(failed, item["failed"])
    return seen


def inspect(key, panel, rows, physical=True):
    width, mode, engine = key.split("/")
    n = int(width)
    rev = engine == "reversible"
    trees = list(islice(words(n), 1024)) if rev else list(matchings(n+2+int(mode == "direct")))
    match(len(rows), len(trees))
    match(len(trees), panel["size"])
    match(sha256(b"".join(canonical(t)+b"\n" for t in trees)).hexdigest(), panel["syntax"])
    match(sha256(canonical(rows)).hexdigest(), panel["outcomes"])
    truth, bill = {}, {}
    for i, (program, row) in enumerate(zip(trees, rows, strict=True), 1):
        value, status, _, x, y, a, b = row
        if rev:
            bits = reversible_signals(n, mode, program, columns(n))
            match([x, y], [bits, bits])
        match([len(x), len(y)], [2 << n]*2)
        valid = x == y and all(x[j:j+2] in ("01", "10") for j in range(0, len(x), 2))
        if valid:
            truth[i] = int(x[::2][::-1], 2)
        match(value, truth.get(i))
        match(status == "ok", valid)
        bill[i] = a[0]+b[0]
    totals, selected = Counter(), set()
    totals["probes"] += len(rows)*(4 << n)
    for title, plan in panel["orders"].items():
        order = rebuild(trees, title, n, mode)
        match(sha256(canonical(order)).hexdigest(), plan["permutation"])
        match(sorted(order), list(range(1, len(trees)+1)))
        totals["permutations"] += 1
        first = {}
        for j, i in enumerate(order, 1):
            if i in truth:
                first.setdefault(str(truth[i]), [j, i])
        match(first, plan["first"])
        selected.update(i for j, i in first.values())
        checks = [(int(j), sample) for j, sample in plan["fixed"].items()]
        checks.append((len(order), plan["end"]))
        for j, sample in plan["work"].items():
            cap = sum(bill[i] for i in range(1, int(j)+1))
            k, total = 0, 0
            while k < len(order) and total+bill[order[k]] <= cap:
                total += bill[order[k]]
                k += 1
            match([sample["limit"], sample["spent"]], [cap, total])
            checks.append((k, sample))
        for count, sample in checks:
            ids = {int(k): i for k, (j, i) in first.items() if j <= count}
            served = [t for t, i in ids.items() if not panel["services"][str(i)]["failed"]]
            match(sample["count"], count)
            match(sorted(ids), sample["found"])
            match(sorted(served), sample["served"])
            prefix = [rows[i-1] for i in order[:count]]
            for column, label in ((5, "fifo"), (6, "lifo")):
                match(sum(r[column][0] for r in prefix), sample["probe"].get(label, 0))
                match(max((r[column][2] for r in prefix), default=0), sample["probe"].get(label+"_peak", 0))
            totals["prefixes"] += 1
    match(set(map(int, panel["services"])), selected)
    totals["selected"] += len(selected)
    if physical:
        for i in sorted(selected):
            item = panel["services"][str(i)]
            match(item["truth"], truth[i])
            totals["service_rows"] += check_service(n, mode, engine, trees[i-1], item)
    return totals


def main():
    prior, archive = inputs()
    summary = json.loads((ROOT / "results/M35.json").read_bytes())
    raw = gzip.decompress((ROOT / "results/M35-orders.json.gz").read_bytes())
    match(sha256(raw).hexdigest(), summary["raw_sha256"]["M35-orders.json.gz"])
    data = json.loads(raw)
    stats = Counter()
    timing = json.loads((ROOT / "benchmarks/M35-host.json").read_bytes())["panels"]
    for key, panel in data.items():
        width, mode, engine = key.split("/")
        if width == "4":
            rows = panel["rows"]
            measured = timing[mode+"/"+engine]
            for label in ("size", "syntax", "outcomes"):
                match(panel[label], measured[label])
        else:
            rows = archive[width+"/"+mode][engine]["rows"][:panel["size"]]
        stats.update(inspect(key, panel, rows))
        print(key, "OK", flush=True)
    print("Checked", dict(stats))


if __name__ == "__main__":
    main()

"""Prepare the anonymous M15 truth-table challenges in a separate process."""
from itertools import product
import json
from pathlib import Path
from random import Random

ROOT = Path(__file__).resolve().parents[1] / "experiments"


def generate():
    m14 = json.loads((ROOT / "m14.json").read_text())
    groups = {}
    rng = Random(20261224)

    def put(n, name, f):
        target = sum(int(f(*xs)) << j for j, xs in enumerate(product((0, 1), repeat=n)))
        groups.setdefault((n, format(target, f"0{(1<<n)//4}x")), []).append(name)

    def add(n, name, f):
        put(n, name, f)
        perm = list(range(n))
        rng.shuffle(perm)
        put(n, "permuted/" + name + "/" + "".join(map(str, perm)), lambda *x: f(*(x[i] for i in perm)))

    # These direct Boolean definitions are confined to the challenge generator.
    ops = [lambda a,b,c: (a^b)&c, lambda a,b,c: (a&b)|c, lambda a,b,c: (a|b)^c,
           lambda a,b,c: (a^b)|c, lambda a,b,c: (a|b)&c, lambda a,b,c: (a&b)^c]
    pairs = sorted({tuple(row) for patterns in m14["training"]["streams"].values() for row in patterns})
    for i, j in pairs:
        add(5, f"pair/{i}{j}", lambda a,b,c,d,e: ops[j](ops[i](a,b,c), d, e))
    for family, case in m14["held"]["families"].items():
        for index, (i, j, k) in enumerate(case["keys"]):
            name = f"held/{family}/{index}"
            if case["shape"] == "fork":
                add(6, name, lambda a,b,c,d,e,f: ops[k](ops[i](a,b,c), ops[j](a,d,e), f))
            else:
                add(7, name, lambda a,b,c,d,e,f,g: ops[k](ops[j](ops[i](a,b,c), d, e), f, g))

    add(5, "new/right", lambda a,b,c,d,e: (a ^ b) | ((c | d) & e))
    add(5, "new/center", lambda a,b,c,d,e: (a & ((b & c) ^ d)) | e)
    add(6, "new/bridge", lambda a,b,c,d,e,f: (a ^ ((b ^ c) | d)) & ((c & e) ^ f))
    add(6, "new/repeated", lambda a,b,c,d,e,f: (a & b) | ((c | ((a ^ d) & e)) & f))
    add(7, "new/siblings", lambda a,b,c,d,e,f,g: (((a | b) & c) | d) ^ ((e ^ f) | g))
    add(7, "new/deep", lambda a,b,c,d,e,f,g: (a & ((b | c) & ((d & e) ^ f))) ^ g)
    for n in (5, 6, 7):
        put(n, f"predicate/{n}/parity", lambda *x: sum(x) % 2)
        put(n, f"predicate/{n}/exactly_two", lambda *x: sum(x) == 2)
        put(n, f"predicate/{n}/majority", lambda *x: 2*sum(x) > n)
        put(n, f"predicate/{n}/not_first", lambda *x: 1-x[0])
        put(n, f"predicate/{n}/nonzero", lambda *x: any(x))
    items = list(groups.items())
    rng.shuffle(items)
    observations, sources = {}, {}
    for j, ((n, table), examples) in enumerate(items):
        key = f"q{j:02d}"
        observations[key] = {"width": n, "hex": table}
        sources[key] = examples
    return observations, sources


if __name__ == "__main__":
    for name, obj in zip(("observations", "sources"), generate()):
        file = ROOT / f"m15_{name}.json"
        file.write_text(json.dumps(obj, sort_keys=True, indent=2) + "\n", encoding="utf-8")

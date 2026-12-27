"""M38. Freeze guesses using optical endpoint observations only."""
from functools import lru_cache
from hashlib import sha256
from itertools import product
import sys

from .active import learn
from .edition import spec
from .evidence import canonical
from .learn_terminal import normalized
from .m34 import settings
from .packet import Device, prepare, step


def conditions():
    for d in settings(spec("M34")["device"]):
        yield "known", d.key, (d, d)
    for q, r, k, mark in product((0, 1), range(4), ("k1", "z"), ("off", "keep")):
        if q != r:
            yield "held", f"{k}/{q}{r}/{mark}/none", (Device(k, q, mark), Device(k, r, mark))


def sensor(pair):
    """Hold u unchanged through the four subevents and select q[u] locally."""
    @lru_cache(maxsize=65536)
    def prefix(word):
        if not word:
            return prepare(pair[0].clock)
        u = int(word[-1])
        state = prefix(word[:-1])
        for op in range(4):
            state, _ = step(state, pair[u], (op, u if op == 0 else 0))
        return state

    @lru_cache(maxsize=65536)
    def weights(word):
        return prefix(word).read(len(word))

    def clear():
        weights.cache_clear()
        prefix.cache_clear()
    return weights, clear


def run_sensor(pair, cfg):
    meter, clear = sensor(pair)
    data = {}
    for view in cfg["views"]:
        rows = {}
        for policy in cfg["policies"]:
            size = len(rows["adaptive3"]["suffixes"]) if policy == "matched" else None
            rows[policy] = learn(lambda w: normalized(meter(w), view), cfg["limits"], policy, size)
        data[view] = rows
    clear()
    return data


def blind():
    cfg = spec("M38")
    records = {"known": {}, "held": {}}
    for i, (cohort, name, pair) in enumerate(conditions(), 1):
        records[cohort][name] = run_sensor(pair, cfg)
        if i % 12 == 0:
            print("M38 observations", i, file=sys.stderr, flush=True)
    return records


if __name__ == "__main__":
    raw = canonical(blind())+b"\n"
    sys.stdout.buffer.write(raw)
    print(sha256(raw).hexdigest(), file=sys.stderr)

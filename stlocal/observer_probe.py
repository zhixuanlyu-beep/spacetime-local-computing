"""Compare terminal M34 predictions with a finite classical readout table."""
import argparse
from fractions import Fraction
import gzip
from hashlib import sha256
import json

from .evidence import parse
from .protocol import ROOT
from .readout_machine import PROTOCOL, distinguish, read


def tables():
    path = ROOT / "benchmarks/M34-observers.json"
    raw = gzip.decompress(path.with_suffix(".json.gz").read_bytes())
    if sha256(raw).hexdigest() != parse(path.read_bytes())["sha256"]:
        raise ValueError("observer archive checksum mismatch")
    record = parse(raw)
    if record["protocol"] != PROTOCOL:
        raise ValueError("observer protocol mismatch")
    return record["devices"]


def normalized(values):
    return [str(Fraction(v, sum(values))) for v in values]


def inverse_columns(table):
    inv = []
    for i in (1, 2):
        col = [row[i] for row in table]
        if sorted(col) != list(range(len(table))):
            raise ValueError("non-permutation transition")
        r = [None]*len(table)
        for j, value in enumerate(col):
            r[value] = j
        inv.append(r)
    return inv


def probe(word, setting="k1/0/off/none", view="joint", compare=None):
    items = tables()
    if setting not in items or compare is not None and compare not in items:
        raise ValueError("unknown setting, use e.g. k1/0/off/none")
    if view not in ("joint", "p", "g") or set(word)-set("01"):
        raise ValueError("invalid readout view or binary drive")
    machine = items[setting][view]
    inv = inverse_columns(machine)
    j = 0
    for ch in word:
        j = machine[j][1+int(ch)]
    result = {"setting": setting, "view": view, "drive_length": len(word), "states": len(machine),
              "bits": (len(machine)-1).bit_length(), "index": j,
              "probabilities": normalized(machine[j][0])}
    for ch in word[::-1]:
        j = inv[int(ch)][j]
    result["restored_given_drive"] = j == 0
    if compare is not None:
        second = items[compare][view]
        shortest = distinguish(machine, second)
        result.update(compare=compare, other=normalized(read(second, word)),
                      equivalent_for_all_drives=shortest is None, shortest=shortest)
        if shortest is not None:
            result["at_shortest"] = [normalized(read(t, shortest)) for t in (machine, second)]
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("word", help="binary drive in chronological order")
    ap.add_argument("--setting", default="k1/0/off/none", help="clock/q/marker/cut")
    ap.add_argument("--view", choices=("joint", "p", "g"), default="joint")
    ap.add_argument("--compare", help="a second clock/q/marker/cut setting")
    try:
        item = probe(**vars(ap.parse_args(argv)))
    except ValueError as error:
        ap.error(str(error))
    print(json.dumps(item, indent=2))


if __name__ == "__main__":
    main()

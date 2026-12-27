"""Drive an M39 mode bundle through actual port graphs and undo the word."""
from argparse import ArgumentParser
import json

from .active_batch import sensor
from .boolean import checked_roles
from .components import load_library
from .edition import spec
from .learn_terminal import normalized
from .m39 import archive, tables_for
from .mode_batch import targets
from .mode_circuit import chunks, compile_bundle
from .net import Cut
from .observer_circuit import encode, pack


def probe(name, view, word, style="cache"):
    devices = dict(targets())
    cfg = spec("M39")
    if name not in devices or view not in cfg["views"] or style not in cfg["implementations"]:
        raise ValueError("unknown device, view or layout")
    if len(word) > 256 or set(word)-set("01"):
        raise ValueError("use up to 256 binary digits")
    tables = tables_for(archive(), name, view, cfg["modes"])
    device = compile_bundle(tables, style, checked_roles(load_library()))
    lanes, p = device.lanes, device.program
    net = p.net()
    meter, clear = sensor(devices[name])
    start = device.frame((0,)*4, 0, device.public_word((0,)*4))[1:]
    data = start
    cuts = []
    for j, u in enumerate(word, 1):
        initial = net.load((int(u), *data))
        result = net.run(initial, "fifo", outputs=p.outputs).final.bits
        if result[0] != int(u) or any(result[1:1+p.scratch]):
            raise ArithmeticError("drive or scratch")
        data = result[1:]
        out = result[lanes.public[0]:]
        if pack(out) != encode(normalized(meter(word[:j]), view), lanes.den):
            raise ArithmeticError("different from z preparation")
        cuts.append({"input": int(u), "modes": [pack(tuple(result[i] for i in q)) for q in lanes.states],
                     "numerators": [pack(x) for x in chunks(out, lanes.den.bit_length())]})
    clear()
    for digit in reversed(word):
        # Use the current packet, fully advanced cursors and this external
        # drive. No saved forward cut, event trace or measured value is used.
        before = Cut((int(digit), *data), net.ends)
        result = net.run(before, "lifo", backward=True).final
        if result.bits[0] != int(digit) or any(result.bits[1:1+p.scratch]) or any(result.edges):
            raise ArithmeticError("inverse drive, scratch or cursor")
        data = result.bits[1:]
    if data != start:
        raise ArithmeticError("incorrect return")
    return {"device": name, "view": view, "layout": style, "word": word,
            "states": list(map(len, tables)), "denominator": lanes.den, "cuts": cuts,
            "gates_per_drive": len(p.gates), "wires": p.width, "cached_bits": sum(map(len, lanes.caches)),
            "preparation_x": sum(start), "inverse_gates": len(p.gates)*len(word), "restored": True}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=tuple(dict(targets())))
    parser.add_argument("view", choices=spec("M39")["views"])
    parser.add_argument("--word", default="1000")
    parser.add_argument("--style", choices=spec("M39")["implementations"], default="cache")
    args = parser.parse_args()
    try:
        print(json.dumps(probe(args.name, args.view, args.word, args.style), indent=2))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

"""M40. Drive rational coordinates and optionally the matching reversible graph."""
from argparse import ArgumentParser
import json

from .active_batch import sensor
from .boolean import checked_roles
from .components import load_library
from .learn_terminal import normalized
from .m40 import PUBLIC, archive, exported
from .mode_batch import targets
from .net import Cut
from .observer_circuit import encode
from .predictive import apply, on_grid
from .predictive_circuit import compile_predictor


def run(model, name, view, word, gates=False):
    if len(word) > 256 or set(word)-set("01"):
        raise ValueError("up to 256 binary digits")
    meter, clear = sensor(dict(targets())[name])
    scale, den = model["scale"], PUBLIC[view]
    coordinate = tuple(model["initial"])
    seen = {"rank": len(coordinate), "probe_scale": scale, "public_scale": den, "cuts": []}
    if gates:
        circuit = compile_predictor(model, den, checked_roles(load_library()))
        net = circuit.program.net()
        initial = circuit.frame(0, coordinate, encode(normalized(meter(""), view), den))[1:]
        packet = initial
        seen.update(gates=len(net.gates), wires=net.width)
    for step, bit in enumerate(word, 1):
        u = int(bit)
        coordinate = apply(model["moves"][u], coordinate)
        readout = apply(model["output"], coordinate)
        bins = normalized(meter(word[:step]), view)
        if readout != on_grid(bins, scale):
            raise ArithmeticError("predictive output")
        if gates:
            end = net.run(net.load((u, *packet)), "fifo").final
            if end.bits != circuit.frame(u, coordinate, encode(bins, den)):
                raise ArithmeticError("predictive graph")
            packet = end.bits[1:]
        seen["cuts"].append({"u": u, "numerators": on_grid(bins, den),
                             "coordinates": coordinate})
    clear()
    for bit in reversed(word):
        u = int(bit)
        coordinate = apply(model["inverse"][u], coordinate)
        if gates:
            end = net.run(Cut((u, *packet), net.ends), "lifo", backward=True).final
            if end.bits[0] != u or any(end.edges):
                raise ArithmeticError("drive or cursor")
            packet = end.bits[1:]
    if coordinate != tuple(model["initial"]) or gates and packet != initial:
        raise ArithmeticError("return")
    return {**seen, "restored": True}


def probe(name, view, word, depth=5, gates=False):
    if view not in PUBLIC or name not in dict(targets()) or depth not in (3, 5):
        raise ValueError("unknown input or observation depth")
    key = name+"/"+view
    trial = archive()[key][str(depth)]
    proof = exported("M40", "M40-predictors.json.gz")["cases"][key]["grades"][str(depth)]
    info = {"device": name, "view": view, "depth": depth, "history": trial["history"],
            "queries": trial["queries"], "result": proof["result"]}
    if proof["result"] != "exact":
        return {**info, "reason": proof.get("reason", "check failed")}
    info["minor"] = proof["minor"]
    return {**info, **run(trial["model"], name, view, word, gates)}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=tuple(dict(targets())))
    parser.add_argument("view", choices=PUBLIC)
    parser.add_argument("--depth", type=int, choices=(3, 5), default=5)
    parser.add_argument("--word", default="1000")
    parser.add_argument("--gates", action="store_true")
    try:
        print(json.dumps(probe(**vars(parser.parse_args())), ensure_ascii=False))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

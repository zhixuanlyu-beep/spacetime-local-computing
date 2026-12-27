"""Drive a compiled M42 signed-permutation graph and check the actual cuts."""
from argparse import ArgumentParser
from fractions import Fraction
import json

from .active_batch import sensor
from .boolean import checked_roles
from .components import load_library
from .edition import spec
from .learn_terminal import normalized
from .m40 import PUBLIC
from .m41 import archive
from .mode_batch import targets
from .mode_circuit import chunks
from .net import Cut
from .observer_circuit import encode, pack
from .signed_basis import discover
from .signed_checks import validate
from .signed_circuit import compile_graph, rails, units


def probe(name, view, word, track=0):
    if name not in dict(targets()) or view not in PUBLIC:
        raise ValueError("unknown input or view")
    if len(word) > 256 or set(word)-set("01"):
        raise ValueError("up to 256 binary digits")
    model = archive()[name+"/"+view]["repair128"]["trial"]["model"]
    basis = discover(model, spec("M42")["limits"])
    validate(model, basis)
    if type(track) is not int or not 0 <= track < len(basis["rows"]):
        raise ValueError("track must point to one signed coordinate")
    den = PUBLIC[view]
    graph = compile_graph(basis, model["scale"], den, checked_roles(load_library()))
    net = graph.program.net()
    observed, clear = sensor(dict(targets())[name])
    packet = graph.frame(0, graph.initial, encode(normalized(observed(""), view), den))[1:]
    start = packet
    values = tuple(Fraction(*v) for v in basis["initial"])
    weights, widths = units(basis)
    cuts = []
    for i, bit in enumerate(word, 1):
        u = int(bit)
        result = net.run(net.load((u, *packet)), "fifo").final.bits
        update = basis["moves"][u]
        j, sign = update[track]
        incoming = values[j]
        values = tuple(s*values[k] for k, s in update)
        expected = encode(normalized(observed(word[:i]), view), den)
        if result != graph.frame(u, rails(values, weights, widths), expected):
            raise ArithmeticError("mismatched rail or numerator")
        cuts.append({"u": u, "source": j, "sign": sign, "incoming": str(incoming),
                     "value": str(values[track]),
                     "numerators": [pack(x) for x in chunks(result[graph.public[0]:], den.bit_length())]})
        packet = result[1:]
    clear()
    for bit in reversed(word):
        u = int(bit)
        end = net.run(Cut((u, *packet), net.ends), "lifo", backward=True).final
        if any(end.edges) or u != end.bits[0] or any(end.bits[1:1+graph.program.scratch]):
            raise ArithmeticError("dirty return")
        packet = end.bits[1:]
    if packet != start:
        raise ArithmeticError("initial packet not recovered")
    return {"name": name, "view": view, "rank": basis["rank"], "signed": len(basis["rows"]),
            "orbit_sizes": [len(block["indices"]) for block in basis["blocks"]],
            "wires": net.width, "gates": len(net.gates), "parts": graph.bill, "track": track,
            "denominator": den, "cuts": cuts, "restored": True}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=tuple(dict(targets())))
    parser.add_argument("view", choices=PUBLIC)
    parser.add_argument("--word", default="1000")
    parser.add_argument("--track", default=0, type=int)
    try:
        print(json.dumps(probe(**vars(parser.parse_args())), indent=2))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

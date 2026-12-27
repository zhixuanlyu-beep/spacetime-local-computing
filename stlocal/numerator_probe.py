"""M47 replay from a frozen predictor. The public register may be masked."""
from argparse import ArgumentParser
import json

from .active_batch import sensor
from .boolean import checked_roles
from .components import load_library
from .edition import spec
from .learn_terminal import normalized
from .m40 import PUBLIC, exported
from .mode_batch import targets
from .mode_circuit import chunks
from .net import Cut
from .observer_circuit import encode, pack
from .rail_compile import check_deposit, compile_readout
from .rail_recode import CAPS, variants
from .signed_support import STYLES


def probe(name, view, word, mask=0, style="reachable", version="same"):
    if name not in dict(targets()) or view not in PUBLIC:
        raise ValueError("unknown input or view")
    if len(word) > 256 or set(word)-set("01"):
        raise ValueError("up to 256 binary digits")
    old = exported("M42", "M42-switches.json.gz")["cases"][name+"/"+view]
    den = PUBLIC[view]
    limits = spec("M47")["limits"]
    roles = checked_roles(load_library())
    if version == "plain":
        built = compile_readout(old["basis"], den, style, limits, roles)
        recode = None
        check_deposit(built)
    elif version in CAPS and style != "alphabet":
        built = variants(old["basis"], den, style, limits, roles)[version]
        recode = built.recipe.report()
        check_deposit(built, built.outer())
    else:
        raise ValueError("alphabet is available only with --version plain")
    graph = built.graph
    if type(mask) is not int or not 0 <= mask < 1 << len(graph.public):
        raise ValueError("mask does not fit")
    net = graph.program.net()
    observe, clear = sensor(dict(targets())[name])
    start = graph.frame(0, graph.initial, mask ^ encode(normalized(observe(""), view), den))[1:]
    packet = start
    numerators = []
    for end, symbol in enumerate(word, 1):
        drive = int(symbol)
        state = net.run(net.load((drive, *packet)), "fifo").final.bits
        public = pack(state[graph.public[0]:]) ^ mask
        if (public != encode(normalized(observe(word[:end]), view), den)
                or any(state[1:1+graph.program.scratch]) or state[0] != drive):
            raise ArithmeticError("dirty readout or changed drive")
        values = tuple(public >> j & 1 for j in range(len(graph.public)))
        numerators.append([pack(v) for v in chunks(values, den.bit_length())])
        packet = state[1:]
    clear()
    for symbol in reversed(word):
        result = net.run(Cut((int(symbol), *packet), net.ends), "lifo", backward=True).final
        if any(result.edges) or result.bits[0] != int(symbol):
            raise ArithmeticError("unrecovered input or cursor")
        packet = result.bits[1:]
    if packet != start:
        raise ArithmeticError("dirty initial state")
    return {"device": name, "view": view, "word": word, "mask": mask, "domain": style,
            "version": version, "patterns": len(built.table), "original": old["hardware"]["gates"],
            "gates": len(net.gates), "wires": net.width, "temporary": graph.program.scratch,
            "bill": graph.bill, "recipe": recode, "denominator": den, "numerators": numerators,
            "restored": True}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=tuple(dict(targets())))
    parser.add_argument("view", choices=PUBLIC)
    parser.add_argument("--word", default="1000")
    parser.add_argument("--mask", type=lambda s: int(s, 0), default=0)
    parser.add_argument("--style", choices=STYLES, default="reachable")
    parser.add_argument("--version", choices=("plain", *CAPS), default="same")
    try:
        print(json.dumps(probe(**vars(parser.parse_args())), indent=2))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

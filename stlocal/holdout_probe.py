"""Replay a sealed M48 learner against fresh physical observations and its actual gates."""
from argparse import ArgumentParser
from functools import lru_cache
import gzip
from hashlib import sha256
import json

from .boolean import checked_roles
from .components import load_library
from .edition import spec
from .evidence import check, parse
from .holdout_compile import METHODS, digest, lower
from .holdout_sensor import CHALLENGE, apparatus, challenge
from .m48 import archive
from .magnitude import METHODS as ENCODINGS, build
from .magnitude_study import RAW, REPORT, binding
from .net import Cut
from .observer_circuit import encode, pack
from .predictive import apply

CHOICES = ("auto", "model", *METHODS, *ENCODINGS)


@lru_cache(maxsize=1)
def sealed():
    return archive()["cases"]


def device(case, key, method, trial, cfg):
    roles = checked_roles(load_library())
    params = spec("M47")["limits"]
    planned, options = lower(trial, case["denominator"], cfg["limits"], params, roles)
    check(planned, case["plans"])
    if method in METHODS:
        if method not in options:
            raise ValueError(f"{method} stopped at {planned[method]['status']}")
        return options[method][0]
    config, _ = binding()
    if planned["recoded"]["status"] != "not ternary":
        raise ValueError("magnitude supplement only covers the nonternary cases")
    limit = max(config["limits"])
    graph = build(options["split"][1], method, case["denominator"],
                  dict(params, variables=limit), roles).graph
    data = gzip.decompress(RAW.read_bytes())
    check(sha256(data).hexdigest(), parse(REPORT.read_bytes())["raw_sha256"])
    bill = parse(data)["cases"][key][method+str(limit)]["hardware"]
    check(digest(graph), bill["graph"])
    return graph


def probe(key, word, method="auto", mask=0):
    if len(word) > 256 or set(word)-set("01"):
        raise ValueError("up to 256 binary inputs")
    if key not in sealed() or method not in CHOICES:
        raise ValueError("invalid task or method")
    case, cfg = sealed()[key], spec("M48")
    trial = case["learners"][cfg["primary"]]["trial"]
    model = trial["model"]
    if method == "auto":
        if key == CHALLENGE:
            method = "model"
        else:
            method = "recoded" if case["plans"]["recoded"]["status"] == "lowered" else "binary"
    graph = None if method == "model" else device(case, key, method, trial, cfg)
    if type(mask) is not int or not 0 <= mask < (1 << (len(graph.public) if graph else 0)):
        raise ValueError("mask outside public register")
    name, view = key.rsplit("/", 1)
    ask, clear = challenge() if key == CHALLENGE else apparatus(name, cfg)
    numerators, state = [], tuple(model["initial"])
    for end in range(len(word)+1):
        if end:
            state = apply(model["moves"][int(word[end-1])], state)
        observed = ask(word[:end], view)
        predicted = apply(model["output"], state)
        if any(x*sum(observed) != y*model["scale"] for x, y in zip(predicted, observed, strict=True)):
            raise ArithmeticError("prediction error")
        numerators.append(observed)
    clear()
    for u in reversed(word):
        state = apply(model["inverse"][int(u)], state)
    if tuple(model["initial"]) != state:
        raise ArithmeticError("failed to restore predictive coordinates")
    out = {"task": key, "word": word, "method": method, "rank": len(state),
           "queries": trial["queries"], "repairs": len(case["learners"][cfg["primary"]]["repairs"]),
           "probability_ratios": numerators, "denominators": list(map(sum, numerators)),
           "model_restored": True, "blind_decisions": {k: t["status"] for k, t in case["plans"].items()},
           "circuit": None}
    if graph is None:
        return out
    net = graph.program.net()
    first = graph.frame(0, graph.initial, mask ^ encode(numerators[0], graph.denominator))[1:]
    packet = first
    for i, u in enumerate(word, 1):
        result = net.run(net.load((int(u), *packet)), "fifo").final
        after = pack(result.bits[graph.public[0]:]) ^ mask
        if (result.edges != net.ends or result.bits[0] != int(u)
                or after != encode(numerators[i], graph.denominator)
                or any(result.bits[1:graph.program.scratch+1])):
            raise ArithmeticError("incorrect masked output or cleanup")
        packet = result.bits[1:]
    for u in reversed(word):
        start = net.run(Cut((int(u), *packet), net.ends), "lifo", backward=True).final
        if any(start.edges) or start.bits[0] != int(u) or any(start.bits[1:graph.program.scratch+1]):
            raise ArithmeticError("reverse cursor, control or workspace")
        packet = start.bits[1:]
    if packet != first:
        raise ArithmeticError("reverse state or public mask")
    out["circuit"] = {"gates": len(net.gates), "wires": net.width, "mask": mask,
                      "denominator": graph.denominator, "restored": True,
                      "post_grade": method in ENCODINGS}
    return out


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("key", help="e.g. tilted/20/off/joint or rational/p")
    p.add_argument("--word", default="0000")
    p.add_argument("--method", choices=CHOICES, default="auto")
    p.add_argument("--mask", type=lambda x: int(x, 0), default=0)
    try:
        print(json.dumps(probe(**vars(p.parse_args())), indent=2))
    except ValueError as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()

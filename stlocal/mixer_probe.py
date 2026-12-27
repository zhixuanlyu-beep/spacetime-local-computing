"""Run an aligned local material interference test on a user-selected ring."""
from argparse import ArgumentParser
from fractions import Fraction
import json

from .chamber import Ring
from .chamber_field import Setting, operator
from .edition import spec
from .m45 import pair_trace, physical, visibility


def probe(s=5, t=6, word=0, pair=4, clock="z", q=0, marker="off", cut="none"):
    cfg = spec("M45")
    if not (2 <= s <= 64 and 3 <= t <= 64 and 0 <= word < 1 << (s+t-2) and 1 <= pair <= 128
            and clock in cfg["clock"] and q in cfg["q"] and marker in cfg["marks"] and cut in cfg["cuts"]):
        raise ValueError("check ring size, direction word, pair (1..128), clock or field settings")
    ring = Ring(s, t)
    geo, words = physical(ring, word, 1)
    if pair > geo["period"]:
        geo, words = physical(ring, word, (pair+geo["period"]-1)//geo["period"])
    geo["frames"] = geo["frames"][:pair]
    mode = Setting(q, marker, cut)
    ops = [[operator(words, mode, u, back) for back in (False, True)] for u in (0, 1)]
    readings = []

    def keep(observed):
        readings.append(observed)
        return len(readings)-1

    result = pair_trace(geo, ops, clock, keep, [])
    a, b = geo["initial"]
    x, y, d, code = result["samples"][-1]
    frame = geo["frames"][-1]
    report = {"device": clock+"/"+mode.key, "pair": pair, "material_period": geo["period"],
              "origin": [a, b], "arrivals": [frame["a"], frame["b"]],
              "sample_words": ["".join(str(int(c["sample"] == i)) for c in geo["frames"]) for i in (a, b)],
              "field_overlap": {"real": str(Fraction(x, d)), "imaginary": str(Fraction(y, d))},
              "aligned_inverse": True, "memory_wires_if_used": t-1,
              "adjacent_pairs": [j for j, f in enumerate(geo["frames"], 1) if f["sign"]]}
    if code is None:
        return {**report, "status": "not adjacent", "mixer": None}
    plan = frame["memory"]
    return {**report, "status": "visible" if x or y else "orthogonal fields",
            "mixer": {"left_edge": min(frame["a"], frame["b"]), "right_edge": max(frame["a"], frame["b"]),
                      "unmixed_left": "1/2", "mixture_left": ["1/2"]*4,
                      "left": {k: [str(Fraction(*p)) for p in v] for k, v in readings[code].items()},
                      "visibility_untagged": {k: str(Fraction(*p)) for k, p in visibility((x, y, d)).items()},
                      "after_record_write": plan}}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("s", type=int, nargs="?", default=5)
    parser.add_argument("t", type=int, nargs="?", default=6)
    parser.add_argument("--word", type=lambda s: int(s, 0), default=0)
    parser.add_argument("--pair", type=int, default=4)
    parser.add_argument("--clock", choices=("k1", "z"), default="z")
    parser.add_argument("--q", type=int, default=0)
    parser.add_argument("--marker", choices=spec("M45")["marks"], default="off")
    parser.add_argument("--cut", choices=spec("M45")["cuts"], default="none")
    try:
        print(json.dumps(probe(**vars(parser.parse_args())), indent=2))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

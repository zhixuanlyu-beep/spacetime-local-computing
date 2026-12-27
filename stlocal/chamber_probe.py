"""Reproduce a free chord-feedback experiment or a coherent aligned one."""
import argparse
import json
from fractions import Fraction

from .chamber import Ring
from .chamber_checks import priority_check
from .chamber_field import Setting, operator, prepare
from .chamber_law import material_law
from .chamber_stream import setting
from .m43 import coherent, particle, trajectory


def unbalanced(ring, start, high):
    """Negative control: A permanently attached, B permanently plain."""
    sites = tuple(reversed(range(ring.n))) if high else tuple(range(ring.n))
    state = start
    events = []
    for _ in range(24*ring.n**2):
        controls = (1-(state.half & 1), state.half >> 1)
        for x in sites:
            after = ring.move(state, x, controls)
            if after is not None:
                if ring.move(after, x, controls, back=True) != state:
                    raise ArithmeticError("inverse in permanent control")
                state = ring.audit(after)
                events.append(x)
                break
        else:
            return {"events": len(events), "stop": "no local move", "chords": state.chords,
                    "centers": [events.count(r.center) for r in ring.regions],
                    "fast": [events.count(r.fast) for r in ring.regions]}
    return {"events": len(events), "stop": "budget"}


def probe(s=5, t=6, word=0, pairs=12, load="first", q=1, b=0, high=False,
          clock="k1", marker="off", cut="none", permanent=False):
    if not (2 <= s <= 64 and 3 <= t <= 64 and 1 <= pairs <= 64 and q in range(4) and b in (0, 1)):
        raise ValueError("use 2..64 slow sites, 3..64 fast sites and 1..64 pairs")
    ring = Ring(s, t)
    start = ring.audit(ring.entrance(word))
    if permanent:
        return unbalanced(ring, start, high)
    mode = Setting(q, marker, cut)
    law = material_law(ring, start)
    words = [priority_check(ring, start, (h, b))["word"] for h in (0, 1)]
    ops = [[operator(words, mode, u), operator(words, mode, u, True)] for u in (0, 1)]
    if load == "coherent":
        if clock != "k1":
            raise ValueError("the two-material-state probe uses k1")
        data = coherent(law, mode, ops, pairs)
    else:
        data = trajectory(law, mode, ops, pairs, {particle(law, load): prepare(clock)})
    steps = []
    for pulse, link, joint in data["values"]:
        weights = [Fraction(*v) for v in joint]
        steps.append({"material": str(Fraction(*pulse)), "first_chord": str(Fraction(*link)),
                      "path_1": str(weights[1]+weights[3]), "switch_1": str(sum(weights[2:]))})
    result = {"selection": mode.key, "load": load, "clock": clock, "label_law": law, "pairs": steps,
              "itineraries": ["".join(x for _, x in row) for row in words], "aligned_return": True}
    if clock == "k1" and load in ("first", "other") and cut == "none" and marker == "off" and q in (1, 3):
        entry = setting(ring, word, load, mode, b, pairs, high, ops)
        result["live"] = {k: v for k, v in entry.items() if k not in ("orders", "returns")}
        result["live"]["restored"] = True
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("s", type=int, nargs="?", default=5)
    parser.add_argument("t", type=int, nargs="?", default=6)
    parser.add_argument("--word", type=lambda x: int(x, 0), default=0)
    parser.add_argument("--pairs", type=int, default=12)
    parser.add_argument("--load", choices=("first", "other", "empty", "full", "coherent"), default="first")
    parser.add_argument("--q", type=int, choices=range(4), default=1)
    parser.add_argument("--b", type=int, choices=(0, 1), default=0)
    parser.add_argument("--high", action="store_true")
    parser.add_argument("--clock", choices=("k1", "z"), default="k1")
    parser.add_argument("--marker", choices=("off", "keep", "erase"), default="off")
    parser.add_argument("--cut", choices=("none", "matter", "shape", "clock", "feedback", "straight"),
                        default="none")
    parser.add_argument("--permanent", action="store_true")
    try:
        print(json.dumps(probe(**vars(parser.parse_args())), indent=2))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

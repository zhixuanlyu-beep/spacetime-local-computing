"""Run a coherent M46 stream with local permits or inspect a progress-record fringe."""
from argparse import ArgumentParser
from fractions import Fraction
import json

from .chamber import Ring
from .chamber_field import joint
from .coherent_pulse import weight
from .issuer_checks import POLICIES, front, issue
from .local_issuer import Issuer
from .pulse_checks import collision
from .pulse_runs import run, small_run


def probe(s, t, word, b, clock, q, pairs, policy, index):
    if t < 3 or pairs < 1:
        raise ValueError("two positions need t >= 3 and pairs must be positive")
    ring = Ring(s, t)
    issuer = Issuer(ring, b)
    path, reverse, frames = issue(issuer, ring.entrance(word), pairs, policy)
    unequal = [j for j, f in enumerate(frames) if f.positions[0] != f.positions[1]]
    if index is None:
        index = unequal[0]+1
    if not 1 <= index <= len(path):
        raise ValueError(f"choose a step between 1 and {len(path)}")
    sample, readings = {}, []

    def readout(j, packet):
        front(issuer, b, frames[j], packet)
        x, _, sel = path[j]
        if j+1 != index and (x, sel) != (ring.a.center, -1):
            return
        values = [sum(parts) for parts in zip(*(joint(f) for f in packet.values()), strict=True)]
        total = weight(packet)
        if j+1 == index:
            sample.update(step=index, site=x, selector=sel, cursors=frames[j].positions,
                          components=len(packet),
                          joint_p_plus_2g=[str(Fraction(n, total)) for n in values])
        if (x, sel) == (ring.a.center, -1):
            readings.append(str(Fraction(values[1]+values[3], total)))

    result = run(ring, word, b, clock, q, pairs, (path, reverse, {}), readout)
    include = ("work", "conditional", "actual_waits", "different_halves", "other_inverse",
               "outside", "arrivals", "end")
    return {"order": policy, "issuer_bits": issuer.width, "sample": sample,
            "path1_probabilities": readings, "restored": True, **{k: result[k] for k in include}}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("s", type=int, nargs="?", default=5)
    parser.add_argument("t", type=int, nargs="?", default=6)
    parser.add_argument("--word", type=int, default=0)
    parser.add_argument("--b", type=int, choices=(0, 1), default=1)
    parser.add_argument("--clock", choices=("z", "k1"), default="z")
    parser.add_argument("--q", type=int, choices=range(4))
    parser.add_argument("--pairs", type=int, default=12)
    parser.add_argument("--order", choices=POLICIES, default="first")
    parser.add_argument("--step", type=int, help="1-based pulse index, default first unequal cut")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--collision", action="store_true")
    action.add_argument("--fringe", action="store_true")
    args = parser.parse_args()
    try:
        if args.collision:
            data = collision()
        elif args.fringe:
            q = args.q or 0
            data = {"q": q, "joint_p0_g0": {
                p: [str(Fraction(small_run(q, a, p)[1][0], 64)) for a in range(4)]
                for p in ("off", "keep", "erase")}}
        else:
            q = int(args.clock == "z") if args.q is None else args.q
            data = probe(args.s, args.t, args.word, args.b, args.clock, q, args.pairs,
                         args.order, args.step)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()

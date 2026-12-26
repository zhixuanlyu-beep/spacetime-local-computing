"""Replay one bounded M28 observer with optional disconnection or record swap."""
import argparse
from dataclasses import replace
import json

from .ballot import Ballot
from .dilation import Boundary
from .m23 import prelim
from .rail import L, R, MODES, PAIRED, Machine, Trace, compile_route, seed, start, terminal


def prepare(mode, index):
    if mode not in MODES or type(index) is not int:
        raise ValueError("expected a mode and a numeric origin")
    world = seed()
    if mode == "fixed":
        if index:
            raise ValueError("there is only origin 0 in fixed mode")
    elif mode == "paired":
        world = prelim(world, PAIRED, index)
    else:
        for x in Ballot.prepare(world, index):
            world = world.fire(x)
    return start(world)


def query(mode, origin, *, swap=None, blocked=None):
    if swap is not None and blocked is not None:
        raise ValueError("choose one intervention")
    if blocked is not None and (type(blocked) is not int or not L <= blocked < R):
        raise ValueError("edge is outside the rail")
    entry = prepare(mode, origin)
    a, b = compile_route(mode), compile_route(mode, True)
    observer, trace = Machine(a, entry), Trace()
    result = {"mode": mode, "origin": origin, "record_width": a.width,
              "layout": a.costs()["mutable_layout"]}
    try:
        observation = observer.run(blocked=blocked, audit=trace)
    except Boundary:
        result.update({"blocked": blocked, "pc": observer.token.pc, "site": observer.token.site,
                       "hops": trace.hops, "rolled_back": observer.run(True, blocked=blocked) == entry})
        return result
    result.update({"hops": trace.hops, "sensors": len(trace.sensed),
                   "record_ready": a.capture, "firings": len(trace.fired),
                   "record": observation.register, "common_end": replace(observation, register=0) == terminal()})
    expected = entry
    if swap is not None:
        expected = prepare(mode, swap)
        replacement = Machine(a, expected).run()
        observation = replace(observation, register=replacement.register)
    inverse = Machine(b, observation, undo=True)
    restored = inverse.run(True)
    result.update({"received": observation.register, "destination": origin if swap is None else swap,
                   "same_origin": restored == entry, "expected_origin": restored == expected,
                   "cleared": restored.register == 0})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=MODES, default="ranked")
    parser.add_argument("--origin", type=int, default=0)
    controls = parser.add_mutually_exclusive_group()
    controls.add_argument("--swap", type=int, help="send a different origin's valid record")
    controls.add_argument("--blocked", type=int, help="remove link from x to x+1")
    try:
        print(json.dumps(query(**vars(parser.parse_args())), indent=2))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

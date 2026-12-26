"""Inspect a named mirror pair, its finite payload, and its growing labels."""
import argparse
import json

from .m33 import Trial, schedules
from .mirror_grid import Grid, period
from .mirror_material import measure, signature
from .period_law import lengths, order, predict


def probe(s, t, word=0, d=1, profile="mixed", lane=None, hidden=False, high=False,
          free=False, cycles=1, limit=None):
    if type(cycles) is not int or cycles < 1:
        raise ValueError("expected a positive cycle count")
    if limit is None:
        limit = 2*d
    if type(limit) is not int or limit < 1 or limit & (limit-1):
        raise ValueError("expected a positive power-of-two capacity")
    grid = Grid(s, t, d)
    closed, unconstrained = schedules(grid, word)
    mapping = grid.permutation(closed[int(high)])
    predicted = predict(grid, word)
    if hidden:
        if free:
            raise ValueError("hidden input uses a closed route at the original cut")
        lane = next((src for pos, src in enumerate(mapping)
                     if pos >= 2*grid.n and src < 2*grid.n), None)
        if lane is None:
            raise ValueError("no black-to-gray witness for this geometry")
    if lane is not None and (type(lane) is not int or not 0 <= lane < grid.lanes):
        raise ValueError("channel outside the carrier")
    data = grid.profile(profile, word) if lane is None else 1 << lane
    prefix, circuit = unconstrained[int(high)] if free else ((), closed[int(high)])
    width = (len(prefix)+cycles*len(circuit)).bit_length()
    trial = Trial(grid, word, data, limit, width)
    output = {"slots": grid.slots, "input_lane": lane, "initial_payload": hex(data),
              "direction_period": len(circuit), "transient_events": len(prefix),
              "tracks": lengths(s, t, word), "predicted_order": order(s, t, word),
              "measured_order": period(mapping), "all_images_match": predicted == mapping}
    if trial.run(prefix):
        cut = trial.world
        count = 0
        for _ in range(cycles):
            if not trial.run(circuit):
                break
            count += 1
        output.update(completed_periods=count, period_entry_payload=hex(cut.payload(grid)),
                      same_directions=trial.world.state == cut.state,
                      same_payload=trial.payload == cut.payload(grid), same_tagged=trial.world == cut,
                      same_tag_erased=signature(trial.world, False) == signature(cut, False),
                      origin_sizes=measure(grid, cut), end_sizes=measure(grid, trial.world))
    final = trial.finish(not high)
    output.update(status=final["status"], rejected=final["rejected"], payload=hex(final["payload"]),
                  black_particles=(trial.payload & ((1 << (grid.n*2))-1)).bit_count(),
                  gray_particles=(trial.payload >> (grid.n*2)).bit_count(),
                  peak=trial.peak, counter_bits=final["counter_bits"], restored=final["restored"])
    return output


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("s", type=int)
    parser.add_argument("t", type=int)
    parser.add_argument("--word", type=lambda n: int(n, 0), default=0)
    parser.add_argument("--d", type=int, default=1, help="fast resolution bound D (slow bound 2D)")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--lane", type=int, help="set just one incoming bit")
    group.add_argument("--hidden", action="store_true", help="one black bit ending in a gray slot")
    group.add_argument("--profile", choices=("fast", "full", "empty", "mixed"), default="mixed")
    parser.add_argument("--high", action="store_true", help="prefer higher indices")
    parser.add_argument("--free", action="store_true", help="start periods after any free transient")
    parser.add_argument("--cycles", type=int, default=1, help="number of direction periods to run")
    parser.add_argument("--limit", type=int, help="uniform ceiling, including incoming chains")
    args = parser.parse_args(argv)
    try:
        row = probe(**vars(args))
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(row, indent=2))


if __name__ == "__main__":
    main()

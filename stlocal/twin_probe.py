"""Run an opposed-bar direction witness or inspect the next local choices."""
import argparse
from itertools import combinations
import json

from .twin import Board, follow, prediction


def inspect(board, word, prefix, ask, high=False, detail=False):
    seed = state = board.seed(word)
    request, minimum = prediction(board, seed, *ask)
    for x in prefix:
        state = board.apply(state, x)
    choices, veto = board.choices(state)
    conflicts = []
    for x, y in combinations(choices, 2):
        left, right = (board.choices(choices[z])[0] for z in (x, y))
        if y not in left or x not in right or left[y] != right[x]:
            conflicts.append([x, y])
    outcome = follow(board, state, high=high)
    trace = outcome.pop("events")
    if outcome["status"] == "repeat":
        outcome["period"] = len(trace)-outcome["start"]
        outcome["period_sites"] = trace[outcome["start"]:]
    if detail:
        outcome["events"] = trace
    result = {"N": board.n, "centers": list(board.centers), "entry_state": seed,
              "request_from_entry": list(ask), "predicted_arc_reverse": request,
              "predicted_min_visits": minimum, "prefix": list(prefix), "current_state": state,
              "joint_cut": board.joint(state), "choices": choices, "vetoes": veto,
              "noncommuting_pairs": conflicts, "priority": "max" if high else "min",
              "free_from_current": outcome}
    if board.mask == 3 and board.layout == "mirror":
        witness = board.construction(seed, high)
        end = seed
        for x in witness:
            end = board.apply(end, x)
        result["closed_order_from_entry"] = witness
        result["entry_recovered"] = end == seed
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("s", type=int, help="vertices on first arc including endpoints")
    parser.add_argument("t", type=int, help="vertices on second arc including endpoints")
    parser.add_argument("--layout", choices=("same", "mirror"), default="mirror")
    parser.add_argument("--active", type=int, choices=range(4), default=3, help="1=A, 2=B, 3=both")
    parser.add_argument("--word", type=lambda x: int(x, 0), default=0, help="initial exterior bits")
    parser.add_argument("--prefix", type=int, nargs="*", default=[], help="perform sites before probing")
    parser.add_argument("--ask", nargs=2, metavar=("A", "B"), type=int, default=(1, 1),
                        help="independent joint request from the entry")
    parser.add_argument("--high", action="store_true", help="prefer larger indices")
    parser.add_argument("--detail", action="store_true", help="include all transient events")
    args = parser.parse_args(argv)
    try:
        board = Board(args.s, args.t, args.layout, args.active)
        result = inspect(board, args.word, args.prefix, args.ask, args.high, args.detail)
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

"""Transport real particle lanes through the M32 mirror pair."""
from collections import Counter
from math import lcm

from .dyadic import Capacity
from .edition import spec
from .evidence import canonical, check
from .mirror_grid import Grid, compose, cycle_lengths, permute, restricted
from .mirror_material import measure, signature, start, undo
from .twin import follow


def schedules(grid, word):
    board = grid.board
    seed = board.seed(word)
    closed, free = [], []
    for high in (False, True):
        closed.append(board.construction(seed, high))
        run = follow(board, seed, high)
        if run["status"] != "repeat" or run["refused"]:
            raise ValueError("missing unconstrained direction period")
        split = run["start"]
        free.append((run["events"][:split], run["events"][split:]))
    return closed, free


def projected(grid, closed, free):
    initial, alternate = map(grid.permutation, closed)
    check(initial, alternate)
    lengths = cycle_lengths(initial)
    if any(k % 2 != src % 2 for k, src in enumerate(initial)):
        raise ArithmeticError("particle changed lanes")
    loops = []
    for prefix, cycle in free:
        first, loop = grid.permutation(prefix), grid.permutation(cycle)
        check(sorted(first), list(range(grid.lanes)))
        check(compose(first, loop), compose(initial, first))
        check(cycle_lengths(loop), lengths)
        loops.append({"prefix": prefix, "events": cycle, "entry": first, "loop": loop})
    return {"closed": closed, "map": initial, "cycles": lengths, "order": lcm(*lengths),
            "free": loops, "slots": grid.slots}


class Trial:
    def __init__(self, grid, word, payload, limit, counter_bits):
        self.grid, self.limit, self.counter_bits = grid, limit, counter_bits
        self.initial = self.world = start(grid, word, payload, limit)
        self.first = self.world.occupation()
        self.moves = [grid.permutation([x]) for x in range(grid.n)]
        self.counts = [0]*grid.n
        self.events = []
        self.peak = measure(grid, self.initial)
        self.status, self.rejected = "ok", None
        self.payload = payload

    def run(self, order, limits=None):
        for x in order:
            if limits and len(self.events) >= limits["max_events"]:
                self.status = "event_limit"
                return False
            if self.counts[x]+1 >= 1 << self.counter_bits:
                raise Capacity("rollback counter")
            try:
                other = self.world.fire(self.grid, x, self.limit)
            except Capacity:
                self.status, self.rejected = "capacity", x
                return False
            other.validate(self.grid, self.limit)
            if other.fire(self.grid, x, self.limit, back=True) != self.world:
                raise ValueError("named local inverse")
            self.payload = permute(self.payload, self.moves[x])
            if other.occupation() != self.first or other.payload(self.grid) != self.payload:
                raise ValueError("material differs from lane permutation")
            self.world = other
            self.counts[x] += 1
            self.events.append(x)
            sizes = measure(self.grid, other)
            for key in sizes:
                self.peak[key] = max(self.peak[key], sizes[key])
            if limits and (sizes["tree_depth"] > limits["max_name_depth"] or
                           sizes["leaves"] > limits["max_atom_leaves"]):
                self.status = "name_limit"
                return False
        return True

    def finish(self, high):
        recovered, backward = undo(self.grid, self.world, self.counts, self.limit, high)
        if recovered != self.initial:
            raise ArithmeticError("named reverse missed entry")
        return {"status": self.status, "rejected": self.rejected,
                "events": len(self.events), "peak": self.peak, "counts": self.counts,
                "counter_bits": self.grid.n*self.counter_bits,
                "different_inverse": backward != self.events[::-1], "restored": True,
                "tagged": signature(self.world), "state": self.world.state, "payload": self.payload}


def named(grid, word, projected_row, profiles):
    rows = {}
    for profile in profiles:
        payload = grid.profile(profile, word)
        output = permute(payload, projected_row["map"])
        pair = []
        for high, route in zip((True, False), projected_row["closed"], strict=True):
            trial = Trial(grid, word, payload, 2*grid.d, 2)
            if not trial.run(route) or trial.payload != output or trial.world.state != trial.initial.state:
                raise ArithmeticError("closed material replay")
            pair.append(trial.finish(high))
        check(pair[0]["tagged"], pair[1]["tagged"])
        record = {"input": payload, "output": output, "runs": pair}
        if profile == "fast":
            control = Trial(grid, word, payload, grid.d, 2)
            control.run(projected_row["closed"][0])
            record["narrow"] = control.finish(True)
        rows[profile] = record
    return rows


def singles(grid, word, projected_row):
    dest, changed, total = [], 0, 0
    for k in range(grid.lanes):
        trial = Trial(grid, word, 1 << k, 2*grid.d, 2)
        if not trial.run(projected_row["closed"][0]):
            raise ArithmeticError("single particle refused")
        result = trial.finish(True)
        j = result["payload"].bit_length()-1
        if result["payload"] != 1 << j or projected_row["map"][j] != k:
            raise ArithmeticError("single particle disagrees with basis map")
        dest.append(j)
        changed += int(result["different_inverse"])
        total += len(trial.events)
    return {"outputs": dest, "different_inverse": changed, "events": total,
            "counter_bits_per_trial": grid.n*2, "restored": len(dest)}


def repeated(grid, word, sample, horizon, config, high):
    """Free schedulers do not reset when the direction state repeats."""
    data = grid.profile(config["profile"], word)
    trial = Trial(grid, word, data, 2*grid.d, config["max_events"].bit_length())
    samples, entry = [], None
    if trial.run(sample["prefix"], config):
        origin = trial.world
        entry = {"payload": trial.payload, "state": origin.state, "sizes": measure(grid, origin)}
        shape = signature(origin, False)
        for k in range(1, min(horizon, config["max_periods"])+1):
            if not trial.run(sample["events"], config):
                break
            if trial.world.state != origin.state:
                raise ArithmeticError("directions did not repeat")
            tags = [trial.world.cells[x].name.tag-origin.cells[x].name.tag
                    for x in grid.board.centers]
            check(tags, [k, k])
            samples.append({"payload": trial.payload, "tag_advance": tags,
                            "same_material": trial.payload == entry["payload"],
                            "same_tagged": trial.world == origin,
                            "same_erased": signature(trial.world, False) == shape,
                            "sizes": measure(grid, trial.world)})
        if trial.status == "ok" and len(samples) < horizon:
            trial.status = "period_limit"
        if trial.status == "ok" and not samples[-1]["same_material"]:
            raise ArithmeticError("predicted material period failed")
    return {"order": horizon, "entry": entry, "periods": samples, "trial": trial.finish(not high)}


def entry(grid, word, config):
    closed, free = schedules(grid, word)
    row = projected(grid, closed, free)
    row["named"] = named(grid, word, row, config["profiles"])
    if grid.d == 1 or grid.n == 8:
        row["basis"] = singles(grid, word, row)
    visible = 2*grid.n
    # Store input and output channel of an occupied black slot that becomes gray.
    targets = {src: dest for dest, src in enumerate(row["map"])}
    row["hidden"] = next(([j, targets[j]] for j in range(visible) if targets[j] >= visible), None)
    long = config["long"]
    if ([grid.s, grid.t] in long["arcs"] and grid.d in long["D"]
            and word in (0, (1 << len(grid.board.exterior))-1)):
        row["long"] = [repeated(grid, word, sample, row["order"], long, high)
                       for high, sample in zip((False, True), row["free"], strict=True)]
    return row


def summary(rows):
    totals, periods, statuses, peak = Counter(), Counter(), Counter(), Counter()
    for row in rows.values():
        totals["entries"] += 1
        totals["projected_lanes"] += 2*row["slots"]
        totals["hidden"] += int(row["hidden"] is not None)
        periods[str(row["order"])] += 1
        if "basis" in row:
            totals["basis_inputs"] += len(row["basis"]["outputs"])
            totals["basis_events"] += row["basis"]["events"]
            totals["basis_restored"] += row["basis"]["restored"]
        for record in row["named"].values():
            for run in record["runs"]:
                totals["profile_runs"] += 1
                totals["profile_events"] += run["events"]
                totals["profile_inverse_changed"] += int(run["different_inverse"])
                totals["profile_restored"] += int(run["restored"])
            if "narrow" in record:
                narrow = record["narrow"]
                totals["narrow"] += 1
                totals["narrow_refused"] += int(narrow["status"] == "capacity")
                totals["narrow_restored"] += int(narrow["restored"])
        for sample in row.get("long", ()):
            trial = sample["trial"]
            statuses[trial["status"]] += 1
            totals["long_runs"] += 1
            totals["long_events"] += trial["events"]
            totals["long_restored"] += int(trial["restored"])
            for key in trial["peak"]:
                peak[key] = max(peak[key], trial["peak"][key])
            if trial["status"] == "ok":
                for key in ("same_material", "same_tagged", "same_erased"):
                    totals[key] += int(sample["periods"][-1][key])
    return {"counts": dict(totals), "permutation_orders": dict(periods),
            "long_statuses": dict(statuses), "long_peak": dict(peak)}


def artifacts():
    cfg = spec("M33")
    geometry = cfg["geometry"]
    rows = {}
    for s, t in geometry["arcs"]:
        for word in range(1 << (s+t-2)):
            main = passive = order = None
            for d in geometry["D"]:
                grid = Grid(s, t, d)
                row = entry(grid, word, cfg["named"])
                if d == 1:
                    main = row["map"]
                if d == 2:
                    passive = restricted(row["map"], grid.block(1))
                    order = row["order"]
                check(restricted(row["map"], grid.block(0)), main)
                for residue in range(1, d):
                    check(restricted(row["map"], grid.block(residue)), passive)
                    check(row["order"], order)
                rows[f"{s}/{t}/{word}/{d}"] = row
    return summary(rows), {"M33-material.json.gz": canonical(rows)}

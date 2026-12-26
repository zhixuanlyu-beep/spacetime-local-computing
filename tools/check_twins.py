"""Independent M32 audit using explicit directed edges and no project imports."""
from collections import Counter, deque
from graphlib import CycleError, TopologicalSorter
import gzip
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def equal(a, b):
    if a != b:
        raise ValueError(f"direction audit mismatch: {str(a)[:160]} vs {str(b)[:160]}")


class Explicit:
    """Use endpoint pairs throughout. State numbers only occur at file boundaries."""
    def __init__(self, s, t, layout, mask):
        self.n = n = s+t+4
        self.regions = [(n-2, n-1, 0, 1), tuple(range(s, s+4))]
        if layout == "mirror":
            self.regions[1] = self.regions[1][::-1]
        self.bars = [r for j, r in enumerate(self.regions) if mask & (1 << j)]
        self.centers = [r[2] for r in self.regions]
        self.outer = [*range(1, s), *range(s+3, n-2)]
        self.rates = None
        if not self.bars:
            self.rates = [1]*n
        elif layout == "mirror" and mask == 3:
            self.rates = [1]*(s+3)+[2]*t+[1]
        self.ring = [(j, (j+1) % n) for j in range(n)]
        self.region_edges = [(u, v) for f, w, c, a in self.regions
                             for u, v in ((f, w), (w, c), (a, c))]
        self.chords = [(f, c) for f, _, c, _ in self.bars]

    def seed(self, word):
        fixed = set(self.region_edges)
        arcs = [edge[::-1] if edge[::-1] in fixed else edge for edge in self.ring]
        for index, j in enumerate(self.outer):
            if word & (1 << index):
                arcs[j] = arcs[j][::-1]
        return tuple(arcs+self.chords)

    def code(self, state):
        a = sum(1 << u for (u, v), e in zip(self.ring, state) if (u, v) != e)
        for j, (f, _, c, _) in enumerate(self.regions):
            if (c, f) in state[self.n:]:
                a |= 1 << (self.n+j)
        return a

    def cut(self, state):
        return all(pair in state for pair in self.region_edges+self.chords)

    def legal(self, state):
        sorter = TopologicalSorter()
        for u, v in state:
            sorter.add(v, u)
        for _, _, c, a in self.bars:
            if (c, a) in state:
                sorter.add(a, c)
            else:
                sorter.add(c, a)
        try:
            sorter.prepare()
        except CycleError:
            return False
        return True

    def options(self, state, reverse=False):
        # Require a source (sink for inverse) in the complete port graph.
        blocked = {e[0 if reverse else 1] for e in state}
        for f, w, c, _ in self.bars:
            if ((f, c) if not reverse else (c, f)) in state:
                blocked.add(w)
            if ((f, w) if not reverse else (w, f)) in state:
                blocked.add(c)
        return set(range(self.n))-blocked

    def edit(self, state, x):
        extra = []
        for f, w, c, _ in self.bars:
            if x == w:
                extra.extend(((f, c), (c, f)))
            if x == c:
                extra.extend(((f, w), (w, f)))
        return tuple(e[::-1] if x in e or e in extra else e for e in state)

    def all_moves(self, seeds):
        pending = deque(seeds)
        actual = {}
        while pending:
            state = pending.popleft()
            index = self.code(state)
            if index in actual:
                continue
            moves, refused = [], []
            for x in sorted(self.options(state)):
                other = self.edit(state, x)
                if not self.legal(other):
                    refused.append(x)
                    continue
                if x not in self.options(other, True) or self.edit(other, x) != state:
                    raise ValueError("incorrect inverse")
                pending.append(other)
                moves.append([x, self.code(other)])
            actual[index] = [index, moves, refused]
        return [actual[k] for k in sorted(actual)]

    def large_trace(self, seed, item, priority=None):
        seen, state = set(), seed
        for i, x in enumerate(item["events"]):
            choices = self.options(state)
            if priority is not None:
                if state in seen:
                    raise ValueError("missed first repetition")
                seen.add(state)
                expected = min(choices) if priority == 0 else max(choices)
                equal(x, expected)
            if x not in choices:
                raise ValueError("disabled action")
            state = self.edit(state, x)
            if not self.legal(state) or x not in self.options(state, True):
                raise ValueError("invalid large-ring step")
        return self.code(state)

    def audit_samples(self, seed, row, transitions=None):
        for mode in ("constructed", "free"):
            runs = row[mode]
            equal(len(runs), 2 if mode == "free" or self.rates and max(self.rates) == 2 else 0)
            for j, item in enumerate(runs):
                free = mode == "free"
                route = item["events"]
                prefix = item.get("start", 0)
                recurrent = not free or item["status"] == "repeat"
                if transitions is not None:
                    end = self.code(seed)
                    visited = {}
                    for i, x in enumerate(route):
                        if free:
                            if end in visited:
                                raise ValueError("missed first repetition")
                            visited[end] = i
                            equal(x, (min, max)[j](transitions[end]))
                        end = transitions[end][x]
                    if free:
                        if recurrent:
                            equal(visited[end], prefix)
                        else:
                            equal(item["status"], "terminal")
                            equal(transitions[end], {})
                else:
                    end = self.large_trace(seed, item, j if free else None)
                    if free:
                        equal(item["status"], "repeat")
                        past = self.large_trace(seed, {"events": route[:prefix]})
                        equal(past, end)
                if free:
                    equal(end, item["state"])
                else:
                    equal(item["ok"], True)
                    equal(end, self.code(seed))
                if recurrent:
                    counts = [route[prefix:].count(x) for x in range(self.n)]
                    equal(counts, self.rates)
                    if free:
                        equal(item["period_counts"], counts)
                        equal(item["rates_match"], True)


def recurrent_vertices(moves):
    """Kosaraju decomposition using two iterative passes."""
    done, finish = set(), []
    reverse = {u: [] for u in moves}
    for u, steps in moves.items():
        for v in steps.values():
            reverse[v].append(u)
    for u in moves:
        stack = [(u, False)]
        while stack:
            v, returning = stack.pop()
            if returning:
                finish.append(v)
            elif v not in done:
                done.add(v)
                stack.append((v, True))
                stack.extend((w, False) for w in moves[v].values())
    result, done = set(), set()
    for u in reversed(finish):
        if u in done:
            continue
        group, stack = set(), [u]
        while stack:
            v = stack.pop()
            if v not in done:
                done.add(v)
                group.add(v)
                stack.extend(reverse[v])
        if len(group) > 1 or u in moves[u].values():
            result.update(group)
    return result


def questions(world, seed, row, moves, bound, joint):
    """Redo shortest distances on the lifted graph without the closed formula."""
    start = world.code(seed)
    positions = {(start, 0, 0)}
    layer, distance, found = positions.copy(), 0, {}
    while layer:
        next_layer = set()
        for state, u, v in layer:
            if state in joint:
                found.setdefault((u, v), distance)
            for x, other in moves[state].items():
                step = (other, u+(x == world.centers[0]), v+(x == world.centers[1]))
                if max(step[1:]) <= bound and step not in positions:
                    next_layer.add(step)
        positions.update(next_layer)
        layer = next_layer
        distance += 1
    equal(len(positions), row["augmented"])
    equal([q[:2] for q in row["queries"]], [list(p) for p in product(range(bound+1), repeat=2)])
    for u, v, residuals, request, path, actual, weak in row["queries"]:
        equal(weak, 0 <= sum(residuals) <= len(world.outer))
        equal(None if path is None else len(path), found.get((u, v)))
        if path is not None:
            state = start
            for x in path:
                state = moves[state][x]
            equal(state in joint, True)
            equal([path.count(x) for x in world.centers], [u, v])
            equal([path.count(x) for x in range(world.n)], actual)
            s = min(world.regions[1])
            equal(residuals, [sum((state >> x) & 1 for x in edges)
                              for edges in (range(1, s), range(s+3, world.n-2))])
        equal(request, actual)
    return len(found)


def audit_board(world, block, bound, stats):
    seeds = [world.seed(w) for w in range(1 << len(world.outer))]
    for seed in seeds:
        equal(world.cut(seed) and world.legal(seed), True)
    equal(world.all_moves(seeds), block["transitions"])
    moves = {s: dict(actions) for s, actions, _ in block["transitions"]}
    blocked = {s for s, _, refusals in block["transitions"] if refusals}
    terminals = {s for s in moves if not moves[s]}
    cyclic = recurrent_vertices(moves)
    joint = {world.code(state) for state in seeds}
    failed, pairs = [], 0
    for state, choices in moves.items():
        for a, b in combinations(choices, 2):
            pairs += 1
            left, right = moves[choices[a]], moves[choices[b]]
            if a not in right or b not in left or left[b] != right[a]:
                failed.append([state, a, b])
    equal(failed, block["failed_pairs"])
    for seed, entry in zip(seeds, block["entries"], strict=True):
        equal(world.seed(entry["word"]), seed)
        todo, seen = [world.code(seed)], set()
        while todo:
            state = todo.pop()
            if state not in seen:
                seen.add(state)
                todo.extend(moves[state].values())
        equal(len(seen), entry["reachable"])
        equal(bool(seen & cyclic), entry["cycle"])
        equal(bool(seen & terminals), entry["terminal"])
        equal(bool(seen & blocked), entry["veto"])
        world.audit_samples(seed, entry, moves)
        stats["reachable_cuts"] += questions(world, seed, entry, moves, bound, joint)
        stats["queries"] += len(entry["queries"])
        stats["wrong_total_only"] += sum(q[-1] != (q[4] is not None) for q in entry["queries"])
        stats["seeds"] += 1
        stats["can_cycle"] += int(entry["cycle"])
        stats["can_terminal"] += int(entry["terminal"])
    stats.update(states=len(moves), edges=sum(map(len, moves.values())), recurrent_states=len(cyclic),
                 terminal_states=len(terminals), pairs=pairs, failed_pairs=len(failed))


def audit(cfg, report, data):
    small, stats = cfg["small"], Counter()
    expected = set()
    for (s, t), layout, mask in product(small["arcs"], small["layouts"], small["active_masks"]):
        key = f"{s}/{t}/{layout}/{mask}"
        expected.add(key)
        audit_board(Explicit(s, t, layout, mask), data["small"][key], small["center_bound"], stats)
    equal(set(data["small"]), expected)
    for key, count in stats.items():
        equal(count, report["small"][key])
    large = set()
    for s, t in cfg["extension"]["arcs"]:
        world = Explicit(s, t, "mirror", 3)
        for i in range(4):
            key = f"{s}/{t}/{i}"
            large.add(key)
            row = data["extension"][key]
            indices = range(len(world.outer))
            word = sum(1 << j for j in indices
                       if (False, True, j % 2 == 0, (j*j+3*j+1) % 7 < 3)[i])
            equal(row["word"], word)
            world.audit_samples(world.seed(word), row)
    equal(set(data["extension"]), large)
    equal(len(large), report["extension"]["seeds"])
    return {**stats, "large_seeds": len(large)}


def main():
    protocol = (ROOT/"experiments/m32.json").read_bytes()
    results = json.loads((ROOT/"results/M32.json").read_bytes())
    name = "M32-directions.json.gz"
    evidence = gzip.decompress((ROOT/"results"/name).read_bytes())
    equal(sha256(protocol).hexdigest(), results["protocol"])
    equal(sha256(evidence).hexdigest(), results["raw_sha256"][name])
    print(audit(json.loads(protocol), results["result"], json.loads(evidence)))


if __name__ == "__main__":
    main()

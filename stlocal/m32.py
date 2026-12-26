"""Reachability census and certified direction cycles with two separated regions."""
from collections import Counter, deque
from itertools import combinations, product

import networkx as nx

from .edition import spec
from .evidence import canonical, check
from .twin import Board, follow, frequencies, prediction


def census(board):
    """Expand the entire union of reachable histories, without a target cut."""
    graph = nx.DiGraph()
    seeds = [board.seed(w) for w in range(1 << len(board.exterior))]
    queue = deque(seeds)
    graph.add_nodes_from(seeds)
    accepted, refused = {}, {}
    single = [[int(j == x) for j in range(board.n)] for x in range(board.n)]
    while queue:
        state = queue.popleft()
        if not board.valid(state):
            raise ArithmeticError("invalid source state")
        moves, blocked = board.choices(state)
        accepted[state], refused[state] = moves, blocked
        for x, target in moves.items():
            if (board.candidate(target, x, True) != state or
                    board.ledger(state, single[x]) != target & board.width):
                raise ArithmeticError("local inverse or single-step balance")
            if target not in graph:
                queue.append(target)
            graph.add_edge(state, target)
    if len(graph) > 1 << (board.n+2):
        raise ArithmeticError("direction-state budget exceeded")
    recurrent = set()
    for component in nx.strongly_connected_components(graph):
        if len(component) > 1 or any(graph.has_edge(x, x) for x in component):
            recurrent.update(component)
    terminal = {s for s in accepted if not accepted[s]}
    veto = {s for s in refused if refused[s]}
    failed, pairs = [], 0
    for state, moves in accepted.items():
        for a, b in combinations(moves, 2):
            pairs += 1
            after = accepted[moves[a]].get(b)
            if after is None or after != accepted[moves[b]].get(a):
                failed.append([state, a, b])
    stats = {"states": len(graph), "edges": sum(map(len, accepted.values())),
             "vetoes": sum(map(len, refused.values())), "terminal_states": len(terminal),
             "recurrent_states": len(recurrent), "pairs": pairs, "failed_pairs": len(failed)}
    data = [[s, list(accepted[s].items()), refused[s]] for s in sorted(graph)]
    return graph, accepted, (recurrent, terminal, veto), stats, data, failed


def cuts(board, seed, moves, bound):
    """First joint cut in BFS order for each exact pair of return counts."""
    a, b = board.centers
    queue = deque([(seed, 0, 0, ())])
    seen = {(seed, 0, 0)}
    first = {}
    while queue:
        state, u, v, path = queue.popleft()
        if board.joint(state) and (u, v) not in first:
            first[u, v] = path
        for x, target in moves[state].items():
            j, k = u+(x == a), v+(x == b)
            if max(j, k) > bound or (target, j, k) in seen:
                continue
            seen.add((target, j, k))
            queue.append((target, j, k, path+(x,)))
    if len(seen) > (1 << (board.n+2))*(bound+1)**2:
        raise ArithmeticError("cut-state budget exceeded")
    records = []
    for u, v in product(range(bound+1), repeat=2):
        path = first.get((u, v))
        actual = None if path is None else [path.count(x) for x in range(board.n)]
        residuals, wanted = prediction(board, seed, u, v)
        total = 0 <= sum(residuals) <= len(board.exterior)
        records.append([u, v, residuals, wanted, path, actual, total])
    return len(seen), records


def replay(board, seed, order):
    state, counts = seed, [0]*board.n
    for x in order:
        state = board.apply(state, x)
        counts[x] += 1
        if board.ledger(seed, counts) != state & board.width:
            raise ArithmeticError("prefix balance")
    end = state
    for x in reversed(order):
        state = board.apply(state, x, back=True)
    if state != seed:
        raise ArithmeticError("history did not reverse")
    return end, counts


def runs(board, seed, large=False):
    ray = frequencies(board)
    record = {"constructed": [], "free": []}
    for high in (False, True):
        if board.mask == 3 and board.layout == "mirror":
            order = board.construction(seed, high)
            state = seed
            for j, x in enumerate(order):
                try:
                    state = board.apply(state, x)
                except ValueError:
                    record["constructed"].append({"events": order, "ok": False, "failed": j})
                    break
            else:
                end, counts = replay(board, seed, order)
                record["constructed"].append({"events": order, "ok": end == seed and counts == ray})
        limit = 8*board.n**2 if large else 1 << (board.n+2)
        sample = follow(board, seed, high, limit)
        end, _ = replay(board, seed, sample["events"])
        check(end, sample["state"])
        if sample["status"] == "repeat":
            c = sample["period_counts"]
            sample["rates_match"] = ray is not None and c[0] > 0 and c == [c[0]*n for n in ray]
            if replay(board, seed, sample["events"][:sample["start"]])[0] != end:
                raise ArithmeticError("false recurrence")
        if sample["status"] == "terminal" and board.choices(end)[0]:
            raise ArithmeticError("false terminal")
        record["free"].append(sample)
    return record


def add_runs(stats, row):
    for item in row["constructed"]:
        stats["constructed" if item["ok"] else "construction_failed"] += 1
    for item in row["free"]:
        stats["free_"+item["status"]] += 1
        stats["free_vetoes_seen"] += item["refused"]
        if item["status"] == "repeat":
            stats["bad_rates"] += int(not item["rates_match"])
            stats["nonempty_transient"] += int(bool(item["start"]))
            stats["period_events"] += len(item["events"])-item["start"]
            stats["loop_multiplicity"] += item["period_counts"][0]


def small(board, bound):
    graph, moves, (recurrent, terminals, veto), counts, data, failed = census(board)
    stats = Counter(counts)
    seeds = []
    for word in range(1 << len(board.exterior)):
        seed = board.seed(word)
        reachable = nx.descendants(graph, seed) | {seed}
        nstates, questions = cuts(board, seed, moves, bound)
        rec = {"word": word, "reachable": len(reachable), "cycle": bool(recurrent & reachable),
               "terminal": bool(terminals & reachable), "veto": bool(veto & reachable),
               "augmented": nstates, "queries": questions, **runs(board, seed)}
        seeds.append(rec)
        stats["seeds"] += 1
        for key in ("cycle", "terminal", "veto"):
            stats["can_"+key] += int(rec[key])
        stats["cycle_and_terminal"] += int(rec["cycle"] and rec["terminal"])
        stats["augmented"] += nstates
        for u, v, residuals, predicted, path, actual, weak in questions:
            stats["queries"] += 1
            stats["reachable_cuts"] += int(path is not None)
            stats["wrong_total_only"] += int(weak != (actual is not None))
            stats["wrong_feasibility"] += int((predicted is None) != (actual is None))
            stats["wrong_counts"] += int(predicted is not None and actual is not None and predicted != actual)
            if path is not None:
                final = seed
                for x in path:
                    final = moves[final][x]
                if (board.ledger(seed, actual) != final & board.width or
                        residuals != [sum((final >> j) & 1 for j in arc[:-1]) for arc in board.arcs]):
                    raise ArithmeticError("joint balance")
        add_runs(stats, rec)
    return dict(stats), {"transitions": data, "failed_pairs": failed, "entries": seeds}


def words(length):
    return (0, (1 << length)-1, sum(1 << j for j in range(0, length, 2)),
            sum(1 << j for j in range(length) if (j*j+3*j+1) % 7 < 3))


def artifacts():
    cfg = spec("M32")
    panel = cfg["small"]
    boards, classes, overall, archive = {}, {}, Counter(), {}
    for (s, t), layout, mask in product(panel["arcs"], panel["layouts"], panel["active_masks"]):
        board = Board(s, t, layout, mask)
        key = f"{s}/{t}/{layout}/{mask}"
        counts, archive[key] = small(board, panel["center_bound"])
        boards[key] = counts
        classes.setdefault(layout+"/"+str(mask), Counter()).update(counts)
        overall.update(counts)
    check(overall["seeds"], panel["all_seeds"])
    large = {}
    outside = Counter()
    ext = cfg["extension"]
    for s, t in ext["arcs"]:
        board = Board(s, t, ext["layout"], ext["active_mask"])
        for i, word in enumerate(words(len(board.exterior))):
            row = {"word": word, **runs(board, board.seed(word), large=True)}
            large[f"{s}/{t}/{i}"] = row
            outside["seeds"] += 1
            add_runs(outside, row)
    evidence = {"small": archive, "extension": large}
    report = {"small": dict(overall), "per_layout": classes, "per_board": boards,
              "extension": dict(outside)}
    return report, {"M32-directions.json.gz": canonical(evidence)}

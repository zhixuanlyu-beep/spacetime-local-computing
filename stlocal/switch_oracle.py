"""M63. Exact costs under paid resets on complete window boundaries."""
from .switch_store import CHANGE, WINDOW, Segment, available


def intervals(stream, cap, bank):
    """Triangular matrix. Entry [rule][i][j-i-1] pays for windows [i,j)."""
    if not stream or len(stream) % WINDOW:
        raise ValueError("expected complete windows")
    n = len(stream)//WINDOW
    costs = {}
    for rule in available(bank):
        matrix = []
        for i in range(n):
            seg = Segment(rule, cap, bank)
            row = []
            for j in range(i, n):
                for call in stream[j*WINDOW:(j+1)*WINDOW]:
                    seg.serve(call)
                row.append(seg.price())
            seg.retire()
            matrix.append(row)
        costs[rule] = matrix
    return costs


def interval(costs, rule, i, j):
    if not 0 <= i < j <= len(costs[rule]):
        raise ValueError("invalid segment")
    return costs[rule][i][j-i-1]


def schedule(costs, plan):
    total = 0
    start = 0
    for end, rule in plan:
        total += (CHANGE if start else 0) + interval(costs, rule, start, end)
        start = end
    return total


def optimize(costs):
    n = len(next(iter(costs.values())))
    right = [None]*n+[(0, [])]
    for i in range(n-1, -1, -1):
        right[i] = min((interval(costs, p, i, j)+CHANGE*(j < n)+right[j][0],
                        [(j, p)]+right[j][1])
                       for j in range(i+1, n+1) for p in costs)
    left = [(0, [])]
    for j in range(1, n+1):
        left.append(min((left[i][0]+CHANGE*(i > 0)+interval(costs, p, i, j),
                         left[i][1]+[(j, p)]) for i in range(j) for p in costs))
    if left[-1] != right[0] or schedule(costs, right[0][1]) != right[0][0]:
        raise ArithmeticError("disagreeing optimal schedules")
    return left, right


def conditioned(costs, left, right, boundary):
    """Reveal the future only after the common prefix has actually been served."""
    n = len(right)-1
    if not 1 <= boundary <= n:
        raise ValueError("invalid reveal point")
    options = {}
    for i in range(boundary):
        for rule in costs:
            value, stop = min((left[i][0]+CHANGE*(i > 0)+interval(costs, rule, i, j)
                               +CHANGE*(j < n)+right[j][0], j) for j in range(boundary, n+1))
            plan = left[i][1]+[(stop, rule)]+right[stop][1]
            if schedule(costs, plan) != value or value < right[0][0]:
                raise ArithmeticError("infeasible conditional schedule")
            options[f"{i}/{rule}"] = [value, stop]
    if min(v for v, _ in options.values()) != right[0][0]:
        raise ArithmeticError("missing optimal open segment")
    return options


def validate(costs, run):
    plan = []
    for end, item in enumerate(run["windows"], 1):
        mode = item["mode"]
        if plan and plan[-1][1] == mode:
            plan.pop()
        plan.append((end, mode))
    monitor = sum(run["bill"].get(k, 0) for k in ("selector_io", "statistic", "threshold"))
    if (schedule(costs, plan)+monitor != run["charge"] or
            len(plan)-1 != run["counts"]["switches"]):
        raise ArithmeticError("unpaid store or migration")


def optimum(costs, boundary):
    left, right = optimize(costs)
    total, plan = right[0]
    return {"best": total, "plan": plan, "prefix": left[:boundary+1],
            "suffix": [v for v, _ in right], "conditional": conditioned(costs, left, right, boundary)}


def minimax(columns, rules, online):
    """Common-prefix actions with free foreknowledge only in the continuation."""
    best = {k: min(v["runs"][p]["charge"] for p in rules) for k, v in columns.items()}
    fixed = {p: [v["runs"][p]["charge"]-best[k] for k, v in columns.items()] for p in rules}
    same = {p: [v["runs"][p]["charge"]-best[k] for k, v in columns.items()] for p in online}
    actions = next(iter(columns.values()))["oracle"]["conditional"]
    flex = {a: [v["oracle"]["conditional"][a][0]-v["oracle"]["best"] for v in columns.values()]
            for a in actions}
    after = {p: [v["runs"][p]["charge"]-v["oracle"]["best"] for v in columns.values()]
             for p in online}

    def choose(table):
        loss, key = min((max(gaps), k) for k, gaps in table.items())
        return {"loss": loss, "choice": key, "gaps": table[key]}

    fixed_best, segmented = choose(fixed), choose(flex)
    if any(max(gaps) < segmented["loss"] for gaps in after.values()):
        raise ArithmeticError("prefix bound violated")
    return {"orders": list(columns), "static": fixed_best, "reveal": segmented,
            "online_static": {p: max(v) for p, v in same.items()},
            "online_oracle": {p: max(v) for p, v in after.items()}}

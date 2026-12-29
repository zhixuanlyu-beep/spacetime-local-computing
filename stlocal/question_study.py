"""M55. Evaluate the frozen finite-class policies against a physical oracle."""
from collections import Counter
from fractions import Fraction
import gzip
from hashlib import sha256
import sys

from .evidence import canonical, check, parse
from .protocol import ROOT
from .question_model import quantize
from .question_oracle import oracle, plan
from .question_tree import design, leaves, walk

SEALED = "a3dd7eee4fa7bcab2b790dd14476933fffc422cd11388f91d82e4d1c11cecfc4"


def frozen(cfg):
    data = gzip.decompress((ROOT/"experiments/m55_questions.json.gz").read_bytes())
    check(sha256(data).hexdigest(), SEALED)
    doc = parse(data)
    check(doc, design(cfg))
    return doc


def replay(book, cfg):
    labels = book["targets"]
    tree = book["trees"]
    records, counts = [], Counter()
    proposed = book["witness"]
    for ident, label in enumerate(labels):
        answers = {}

        def physical(query):
            # Avoid computing the same full amplitude twice across policies.
            # Resource counts below still charge each request in a fresh run.
            if query not in answers:
                answers[query] = oracle(label, query)
            return answers[query]

        traces = {}
        for bits in cfg["queries"]["precision"]:
            name = str(bits)
            leaf, log = walk(tree[name], lambda q: quantize(physical(q), bits))
            if ident not in leaf:
                raise ArithmeticError(("wrong target", label, bits, leaf))
            traces[name] = {"leaf": leaf, "log": log}
        if proposed and ident in proposed["ids"]:
            for q in [*proposed["passive"], proposed["question"]]:
                physical(q)
        # Check the raw values only after the questions have been answered.
        for q, p in answers.items():
            if p != book["predictions"][q][ident]:
                raise ArithmeticError(("inconsistent physical answer", label, q, p))
            n = len(q.split(":")[1])
            counts["replayed"] += 1
            counts["visits"] += n
            counts["pulses_each_way"] += len(plan(n)[1].events)
        records.append({"raw": answers, "traces": traces})
        if not (ident+1) % 12:
            print("M55 verified", ident+1, "targets", file=sys.stderr, flush=True)
    return records, dict(counts)


def path_map(tree):
    return {ident: i for i, group in enumerate(leaves(tree)) for ident in group}


def separation(book):
    """Every pair is assigned an explicit question or a structural identity."""
    eq = {"shape/k1/0", "clock/z/1", "clock_feedback/k1/0"}
    submitted = {}
    counts = Counter()
    targets, grid = book["targets"], book["predictions"]
    reference = path_map(book["trees"]["exact"])
    for i, x in enumerate(targets):
        type_x, phi_x, tag_x = x.rsplit("/", 2)
        for j in range(i+1, len(targets)):
            type_y, phi_y, tag_y = targets[j].rsplit("/", 2)
            identity = (type_x in eq and type_y in eq and phi_x == phi_y and tag_x == tag_y)
            q = next((q for q in book["questions"] if grid[q][i] != grid[q][j]), None)
            if identity and q or (q is None) != (reference[i] == reference[j]):
                raise ArithmeticError("proposed partition disagrees with catalogue")
            if q is None:
                counts["proved" if identity else "unresolved"] += 1
            else:
                counts["separated"] += 1
                counts["max_shortest"] = max(counts["max_shortest"], len(q.split(":")[1]))
            submitted[f"{i}/{j}"] = q if q is not None else ("commutes" if identity else None)
    return submitted, dict(counts)


def bound(gap, max_questions):
    """Conservative Hoeffding allocation. Still charge one shot at a forced node."""
    if gap is None:
        return 1
    constant = 2*(200*max_questions-1).bit_length()
    return (constant*gap.denominator**2+gap.numerator**2-1)//(gap.numerator**2)


def budgets(book, runs, bits):
    """Account each path separately. A probability query is not one Bernoulli shot."""
    tree = book["trees"][str(bits)]
    horizon = max(len(run["traces"][str(bits)]["log"]) for run in runs)
    smallest, where = None, None
    costs = []
    for ident, run in enumerate(runs):
        path = run["traces"][str(bits)]["log"]
        counter = Counter(preparations=len(path), visits=0, launches=0, kicks=0)
        if bits == "exact":
            counter.update(shots_99=0, visits_99=0)
        here, live = tree, list(range(len(runs)))
        for q, observed in path:
            if here["query"] != q:
                raise ValueError("unregistered query")
            launch, word = q.split(":")
            counter["visits"] += len(word)
            counter["kicks"] += word.count("1")
            counter["launches"] += launch != "none"
            grid = book["predictions"][q]
            buckets = {}
            for member in live:
                p = grid[member]
                buckets.setdefault(quantize(p, bits), []).append((Fraction(p), member))
            ordered = sorted((p, index, key) for key, group in buckets.items() for p, index in group)
            differences = [(b-a, i, j) for (a, i, left), (b, j, right) in zip(ordered, ordered[1:])
                           if left != right]
            minimum = min(differences) if differences else None
            gap = minimum[0] if minimum else None
            if gap is not None and (smallest is None or gap < smallest):
                smallest, where = gap, [q, *minimum[1:]]
            if bits == "exact":
                shots = bound(gap, horizon)
                counter["shots_99"] += shots
                counter["visits_99"] += len(word)*shots
            here = here["answers"][observed]
            live = [target for _, target in buckets[observed]]
        check(live, here["leaf"])
        costs.append(dict(counter))
    metrics = {k: {"min": min(row[k] for row in costs), "max": max(row[k] for row in costs),
                   "sum": sum(row[k] for row in costs)} for k in costs[0]}
    return costs, {**metrics, "leaves": len(list(leaves(tree))), "smallest_gap": str(smallest),
                   "example": where}

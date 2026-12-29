"""M55. Local questions for a finite class with partial observations."""
from collections import Counter
from fractions import Fraction

from .edition import spec
from .evidence import canonical
from .feedback_equivalence import EQUIVALENT, commute
from .question_study import SEALED, budgets, frozen, path_map, replay, separation


def distinct(table, questions):
    return len(set(zip(*(table[q] for q in questions), strict=True)))


def evaluate(book, cfg, runs, counts):
    queries = cfg["queries"]
    grid = book["predictions"]
    evidence, pair_counts = separation(book)
    checked = commute()
    if any(checked[name]["commuting_columns"] != 128 for name in EQUIVALENT):
        raise ArithmeticError("unverified structural identity")
    exact = path_map(book["trees"]["exact"])
    archives, results = {}, {}
    for bits in queries["precision"]:
        key = str(bits)
        nodes = path_map(book["trees"][key])
        lost = {}
        for pair, question in evidence.items():
            a, b = map(int, pair.split("/"))
            if nodes[a] != nodes[b] or exact[a] == exact[b]:
                continue
            x, y = grid[question][a], grid[question][b]
            lost[pair] = [question, x, y, str(abs(Fraction(x)-Fraction(y)))]
        costs, stats = budgets(book, runs, bits)
        archives[key] = {"costs": costs, "lost": lost}
        results[key] = {**stats, "lost_pairs": len(lost)}
    passive = ["none:"+"0"*j for j in range(1, queries["horizon"]+1)]
    groups = {
        "initial": distinct(grid, queries["initial"]),
        "passive": distinct(grid, passive),
        "no_launch": distinct(grid, [q for q in book["questions"] if q.startswith("none:")]),
        "all": distinct(grid, book["questions"]),
    }
    marker_counts = Counter(k.rsplit("/", 1)[1] for k in book["targets"])
    result = {"sealed": SEALED, "counts": counts, "targets": len(book["targets"]),
              "markers": dict(marker_counts), "catalogue": len(book["questions"]),
              "groups": groups, "pairs": pair_counts, "precision": results, "witness": book["witness"]}
    return result, {"runs": runs, "policies": archives, "pair_certificate": evidence,
                    "structural": checked}


def artifacts():
    cfg = spec("M55")
    book = frozen(cfg)
    runs, counts = replay(book, cfg)
    result, audit = evaluate(book, cfg, runs, counts)
    return result, {"M55-questions.json.gz": canonical(audit)}

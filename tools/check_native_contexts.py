"""Explain the five context failures without changing either M27 ranking."""
from collections import Counter
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stlocal.edition import spec
from stlocal.evidence import check, parse
from stlocal.logic import bit_rows
from stlocal.native import NativeIC
from stlocal.native_service import serve
from stlocal.paired import expected
from stlocal.selectors import SUMMARY, expressions, gate, lower, primary
from tools.check_cells import alternative


def evaluate(n, truth, tree):
    """Exhaust all forward and inverse continuations with the other reducer."""
    totals = Counter()
    examples = {}
    for context in (None, "and", "xor"):
        label = context or "alone"
        first = NativeIC(n, tree, "S", "direct", context)
        inverse = NativeIC(n, tree, "S", "direct", context, True)
        for row in bit_rows(n+1+int(bool(context))):
            wanted = expected(n, truth, row, context)
            observed = alternative(first, row)
            if not isinstance(observed, list):
                raise ValueError("unexpected rejected row")
            back = alternative(inverse, observed)
            failed = tuple(observed) != wanted or tuple(back) != row
            totals[label] += int(failed)
            if failed:
                examples.setdefault(label, (row, wanted, tuple(observed), tuple(back)))
    return dict(totals), examples


def recover():
    """Each replacement is a two-selector circuit, sometimes past the original quota."""
    _, evidence = primary()
    sup = parse(SUMMARY.read_bytes())
    measured = {}
    for n in (2, 3):
        key = f"{n}/direct"
        failures = sup["panels"][key]["repairs"]
        for tag, record in failures.items():
            truth = int(tag)
            column = next(i for i in range(n) if sum(x[i] << j for j, x in enumerate(bit_rows(n))) == truth)
            tree = evidence[key]["IC-S"]["first"][tag]["core"]
            before, example = evaluate(n, truth, tree)
            after, _ = evaluate(n, truth, gate(tree, n+2, n+1, "IC-S"))
            for label in ("and", "xor"):
                check(before[label], record["contexts"][label]["errors"]["forward"])
            # if x then (if y then 0 else x) else y
            term = (column, (n, n+1, column), n)
            rank = next(i for i, expr in enumerate(expressions(n+3), 1) if expr == term)
            replacement = lower(term, "IC-S")
            corrected, _ = evaluate(n, truth, replacement)
            if before["alone"] or after["alone"] or not sum(after.values()) or sum(corrected.values()):
                raise ValueError("unexpected contextual result")
            result, _ = serve(n, "direct", "IC-S", {truth: replacement}, spec("M27"))
            check(result["served"], [truth])
            measured[n, truth] = {"column": column, "original": before, "example": example["and"],
                                  "canonicalizing": after, "replacement": corrected,
                                  "rank": rank, "forward_work": result["fifo"]["work"]}
    return measured


if __name__ == "__main__":
    for task, row in recover().items():
        print(task, row)

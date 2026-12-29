"""Interrogate an M55 device. Supply --target for simulation or --replies for a real transcript."""
from argparse import ArgumentParser
from fractions import Fraction
import json
from pathlib import Path
from random import Random

from .adaptive_study import Observer, allocation, certificate
from .cover_replay import certificate as cover
from .edition import spec
from .evidence import parse
from .question_margin import decode, panels
from .question_model import quantize
from .question_oracle import oracle
from .question_study import bound, frozen
from .question_tree import leaves, walk


class MissingReply(Exception):
    """Return the next question to an external operator."""


def show(book, ids):
    return {str(i): book["targets"][i] for i in ids}


def compare(book, a, b, precision="exact", question=None):
    if a == b:
        raise ValueError("use two different labels")
    for i in (a, b):
        if i not in range(len(book["targets"])):
            raise ValueError("unknown device")
    if question is not None and question not in book["predictions"]:
        raise ValueError("outside registered catalogue")
    exact = rounded = None
    for q in book["questions"]:
        row = book["predictions"][q]
        if row[a] != row[b] and exact is None:
            exact = q
        if quantize(row[a], precision) != quantize(row[b], precision):
            rounded = q
            break
    rows = {}
    for q in dict.fromkeys([exact, rounded, question]):
        if q is None:
            continue
        raw = [oracle(book["targets"][i], q) for i in (a, b)]
        rows[q] = {"p": raw, "display": [display(v, precision) for v in raw],
                   "gap": str(abs(Fraction(raw[0])-Fraction(raw[1])))}
    return {"devices": show(book, [a, b]), "first_exact": exact, "first_display": rounded,
            "physical": rows}


def display(v, precision):
    k = quantize(v, precision)
    return k if precision == "exact" else str(Fraction(int(k), 1 << precision))


def fixed_panel(book, name):
    report = panels(book, spec("M55")["queries"]["initial"])
    if name == "minimum":
        plan = cover()
        gap = Fraction(plan["delta"])
        order = plan["panel"]
        unit = bound(gap, len(order))
        report["panels"][name] = {
            "queries": {q: {"gap": str(gap), "shots": unit} for q in order}, "order": order,
            "shots": len(order)*unit, "visits_99": plan["visits"]*unit,
        }
    return report


def interrogate(book, *, target=None, replies=None, precision="exact",
                adaptive=None, panel=None, question=None, samples=None, seed=0):
    if (target is None) == (replies is None):
        raise ValueError("choose either a simulated target or external replies")
    if target is not None and target not in range(len(book["targets"])):
        raise ValueError("unknown target index")
    if replies is not None and not isinstance(replies, dict):
        raise ValueError("replies must be an object keyed by question")
    if sum(v is not None for v in (adaptive, panel, question)) > 1:
        raise ValueError("choose one policy")
    if precision not in spec("M55")["queries"]["precision"]:
        raise ValueError("unknown precision")
    if (panel or adaptive is not None) and precision != "exact":
        raise ValueError("bounded errors require unrounded observations")
    if samples is not None and (target is None or adaptive is None or type(samples) is not int
                                or samples < 1):
        raise ValueError("use a positive sample count with a simulated adaptive target")
    rng = Random(seed) if samples is not None else None
    log = []
    result = {"transcript": log}
    seen = set()

    def measure(q):
        if q not in book["predictions"]:
            raise ValueError("outside registered catalogue")
        if replies is None:
            p = oracle(book["targets"][target], q)
            if samples is not None:
                probability = Fraction(p)
                successes = sum(rng.randrange(probability.denominator) < probability.numerator
                                for _ in range(samples))
                p = str(Fraction(successes, samples))
        else:
            if q not in replies:
                raise MissingReply(q)
            p = str(Fraction(str(replies[q])))
            if not 0 <= Fraction(p) <= 1:
                raise ValueError("reply outside [0,1]")
        seen.add(q)
        log.append([q, display(p, precision)])
        return p

    try:
        if question is not None:
            measure(question)
        elif panel:
            doc = fixed_panel(book, panel)
            fixed = doc["panels"][panel]
            result["assigned_gaps"] = {q: entry["gap"] for q, entry in fixed["queries"].items()}
            result["sufficient_shots_99"] = fixed["shots"]
            measured = {q: measure(q) for q in fixed["order"]}
            ident = decode(book, doc, panel, measured)
            if ident is None:
                raise ValueError("no unique class within the panel tolerances")
            ids = next(row for row in leaves(book["trees"]["exact"]) if ident in row)
            result["labels"] = show(book, ids)
        elif adaptive is not None:
            device = Observer(book, certificate())
            if adaptive not in device.choices:
                raise ValueError("unregistered adaptive budget")
            result["hoeffding_bound"] = allocation(device.choices[adaptive], device.gap)
            result["require_abs_error_below"] = str(device.gap/2)
            try:
                ids, _ = device.follow(adaptive, measure)
            except ValueError as exc:
                if samples is None or not str(exc).startswith("replies inconsistent"):
                    raise
                ids = []
                result["rejected"] = True
            result["labels"] = show(book, ids)
        else:
            rule = book["trees"][str(precision)]
            ids, _ = walk(rule, lambda q: quantize(measure(q), precision))
            result["labels"] = show(book, ids)
    except MissingReply as missing:
        result["next"] = missing.args[0]
    if replies is not None and replies.keys() != seen:
        raise ValueError("unrequested questions in transcript")
    result.update(preparations=len(log), visits=sum(len(q.split(":")[1]) for q, _ in log))
    if samples is not None:
        result["simulation"] = {"seed": seed, "samples_each": samples,
                                "copies": samples*len(log),
                                "visits": samples*result["visits"]}
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--target", type=int)
    choice.add_argument("--compare", nargs=2, type=int, metavar=("A", "B"))
    choice.add_argument("--replies", type=Path, help="JSON, e.g. {} for the first question")
    policy = parser.add_mutually_exclusive_group()
    policy.add_argument("--adaptive", type=int, help="maximum questions under bounded error")
    policy.add_argument("--panel", choices=("uniform", "weighted", "minimum"))
    policy.add_argument("--question", help="e.g. none:0001")
    parser.add_argument("--precision", choices=[str(x) for x in spec("M55")["queries"]["precision"]],
                        default="exact")
    parser.add_argument("--samples", type=int, help="Bernoulli copies per adaptive question")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    precision = "exact" if args.precision == "exact" else int(args.precision)
    try:
        book = frozen(spec("M55"))
        if args.compare:
            if args.panel or args.adaptive is not None or args.samples is not None:
                parser.error("--compare accepts an optional question and precision")
            result = compare(book, *args.compare, precision, args.question)
        else:
            data = None if args.replies is None else parse(args.replies.read_bytes())
            target = 0 if args.target is None and args.replies is None else args.target
            result = interrogate(book, target=target, replies=data, precision=precision,
                                 adaptive=args.adaptive, panel=args.panel, question=args.question,
                                 samples=args.samples, seed=args.seed)
    except (OSError, ValueError, ZeroDivisionError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

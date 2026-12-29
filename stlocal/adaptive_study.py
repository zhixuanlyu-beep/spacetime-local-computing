"""M55 bounded-error policies. The live procedure obtains scalar replies only."""
from argparse import ArgumentParser
from fractions import Fraction
import gzip
from hashlib import sha256

from .cover_replay import EXTRA
from .edition import spec
from .evidence import canonical, check, parse
from .margin_study import RAW
from .protocol import ROOT
from .question_oracle import oracle, plan
from .question_study import bound, frozen
from .question_tree import leaves

LOCK = "ac2b7d4828f2fce94f3b9f4e02ab7c1e80a858cc9b96330be08c1cf468b949dc"
SEALED = "579405109d2a37f2f799ca6dc786a1a59d89a7ea1a819543f211115d8a155668"
PROOF = ROOT/"benchmarks/M55-adaptive.json.gz"
ADDITIONS = ROOT/"benchmarks/M55-adaptive-replay.json.gz"


def certificate():
    check(sha256((ROOT/"experiments/m55_adaptive.json").read_bytes()).hexdigest(), LOCK)
    content = gzip.decompress(PROOF.read_bytes())
    check(sha256(content).hexdigest(), SEALED)
    cert = parse(content)
    check(cert["protocol"], LOCK)
    return cert


def allocation(item, gap):
    shots = bound(gap, item["questions"])
    return {"questions": item["questions"], "visits": item["visits"], "shots_each": shots,
            "shots": shots*item["questions"], "visits_99": shots*item["visits"]}


def members(mask):
    while mask:
        x = mask & -mask
        yield x.bit_length()-1
        mask ^= x


class Observer:
    """The state includes a certified conservative superset and the actual survivors."""

    def __init__(self, book, doc):
        self.questions = book["questions"]
        self.table = book["predictions"]
        self.initial = spec("M55")["queries"]["initial"]
        self.gap = Fraction(doc["delta"])
        self.choices = {item["questions"]: item for item in doc["policies"]}
        self.aliases = {min(row): row for row in leaves(book["trees"]["exact"])}
        self.ids = doc["representatives"]
        check(self.ids, sorted(self.aliases))
        self.full = (1 << len(self.ids))-1
        self.windows = {}

    def maximal(self, question, current):
        if question not in self.windows:
            vals = sorted((Fraction(self.table[question][ident]), i)
                          for i, ident in enumerate(self.ids))
            start, group, possible = 0, 0, []
            for value, i in vals:
                if value-vals[start][0] >= self.gap:
                    possible.append(group)
                    while value-vals[start][0] >= self.gap:
                        group ^= 1 << vals[start][1]
                        start += 1
                group |= 1 << i
            self.windows[question] = [*possible, group]
        kept = []
        for child in sorted({current & m for m in self.windows[question]},
                            key=lambda v: (-v.bit_count(), v)):
            if child and not any(child & x == child for x in kept):
                kept.append(child)
        return kept

    def follow(self, budget, respond):
        rule = self.choices[budget]
        current = survivors = self.full
        log = []
        for step in range(budget):
            if step < len(self.initial):
                question = self.initial[step]
            else:
                if current.bit_count() == 1:
                    break
                code = f"{current:x}/{budget-step}"
                question = self.questions[rule["actions"][code]]
            value = Fraction(respond(question))
            if not 0 <= value <= 1:
                raise ValueError("probability outside [0,1]")
            survivors = sum(1 << j for j in members(survivors)
                            if 2*abs(Fraction(self.table[question][self.ids[j]])-value) < self.gap)
            if not survivors:
                raise ValueError("replies inconsistent with the registered error bound")
            current = next(row for row in self.maximal(question, current)
                           if survivors & row == survivors)
            log.append([question, str(value)])
        if current.bit_count() != 1 or current != survivors:
            raise ArithmeticError("incomplete adaptive policy")
        return self.aliases[self.ids[current.bit_length()-1]], log

    def required(self):
        """Include every label in every node, even if rounding enlarged the live set."""
        need = {i: set(self.initial) for group in self.aliases.values() for i in group}
        for policy in self.choices.values():
            for key, q in policy["actions"].items():
                mask = int(key.split("/")[0], 16)
                for j in members(mask):
                    for i in self.aliases[self.ids[j]]:
                        need[i].add(self.questions[q])
        return need


def replay(book, observer, live=True):
    previous = parse(gzip.decompress((ROOT/"results/M55-questions.json.gz").read_bytes()))
    panels = parse(gzip.decompress(RAW.read_bytes()))
    extra = parse(gzip.decompress(EXTRA.read_bytes()))
    fresh = None if live else parse(gzip.decompress(ADDITIONS.read_bytes()))["fresh"]
    needed = observer.required()
    additional, total = [], 0
    for i, label in enumerate(book["targets"]):
        past = {**previous["runs"][i]["raw"], **panels[i], **extra[i]}
        updates = {}
        for q in sorted(needed[i]):
            if q in past:
                measured = past[q]
            else:
                measured = oracle(label, q) if live else fresh[i][q]
                updates[q] = measured
            check(measured, book["predictions"][q][i])
            total += 1
        additional.append(updates)
        data = {**past, **updates}
        for budget in observer.choices:
            for sign in (-1, 0, 1):
                def reply(query):
                    noisy = Fraction(data[query])+sign*observer.gap*Fraction(999, 2000)
                    return min(1, max(0, noisy))
                labels, _ = observer.follow(budget, reply)
                if i not in labels:
                    raise ArithmeticError("wrong recovery")
    counts = [allocation(row, observer.gap) for row in observer.choices.values()]
    fresh_steps = sum(len(plan(len(q.split(":")[1]))[1].events) for row in additional for q in row)
    return {"physical_required": total, "extra": sum(map(len, additional)),
            "fresh_pulses_each_way": fresh_steps, "fresh": additional, "worst": counts,
            "center_and_offsets": 3*len(book["targets"])*len(counts), "certificate": SEALED}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--cached", action="store_true")
    args = parser.parse_args()
    if args.write and args.cached:
        parser.error("a new archive requires live replays")
    book = frozen(spec("M55"))
    doc = replay(book, Observer(book, certificate()), not args.cached)
    raw = canonical(doc)
    if args.write:
        ADDITIONS.write_bytes(gzip.compress(raw, mtime=0))
    elif raw != gzip.decompress(ADDITIONS.read_bytes()):
        raise ValueError("wrong additional answers")
    print("M55 adaptive replays OK", {k: v for k, v in doc.items() if k != "fresh"})


if __name__ == "__main__":
    main()

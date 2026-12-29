"""Verify robust M55 policies and adversarial lower bounds with integers only."""
from fractions import Fraction
from functools import lru_cache
import gzip
from itertools import combinations
import json
from math import lcm
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    body = (ROOT/path).read_bytes()
    return json.loads(gzip.decompress(body) if path.endswith(".gz") else body)


def expect(value, error):
    if not value:
        raise ValueError(error)


def bits(mask):
    while mask:
        bit = mask & -mask
        yield bit.bit_length()-1
        mask -= bit


class Game:
    """One bit per behavior. One bit per question in the dual pair-separation table."""

    def __init__(self, book, delta, fixed):
        self.questions = book["questions"]
        types = list(zip(*(book["predictions"][q] for q in self.questions), strict=True))
        self.ids = sorted({types.index(row) for row in types})
        self.full = (1 << len(self.ids))-1
        self.length = [len(q.split(":")[1]) for q in self.questions]
        self.order = sorted(range(len(self.questions)), key=self.length.__getitem__)
        self.max_cost = max(self.length)
        rows = [[Fraction(book["predictions"][q][i]) for i in self.ids] for q in self.questions]
        unit = lcm(delta.denominator, *(p.denominator for row in rows for p in row))
        data = [[int(p*unit) for p in row] for row in rows]
        gap = int(delta*unit)
        self.windows = []
        for row in data:
            # For any possible reply, the least compatible probability is
            # a valid left endpoint. Every resulting set has a midpoint reply.
            self.windows.append({sum(1 << i for i, y in enumerate(row) if x <= y < x+gap)
                                 for x in set(row)})
        live = {self.full}
        for q in fixed:
            live = {child for v in live for child in self.split(v, self.questions.index(q))}
        self.roots = sorted(live)
        self.initial = len(fixed), sum(self.length[self.questions.index(q)] for q in fixed)
        self.distinguish = {}
        for i, j in combinations(range(len(self.ids)), 2):
            row = sum(1 << q for q, values in enumerate(data) if abs(values[i]-values[j]) >= gap)
            expect(row, "behavior pair cannot be separated")
            self.distinguish[i, j] = (row, min(self.length[k] for k in bits(row)))
        self.affordable = [sum(1 << q for q, cost in enumerate(self.length) if cost <= limit)
                           for limit in range(self.max_cost+1)]

    def split(self, v, q):
        possible = {v & mask for mask in self.windows[q]}
        return [x for x in possible if x and not any(y != x and y & x == x for y in possible)]

    def policy(self, strategy):
        """Visit every maximal feasible child, including overlapping answer sets."""
        depth, actions = strategy["questions"]-self.initial[0], strategy["actions"]
        seen = set()
        used = set()

        @lru_cache(None)
        def follow(v, left):
            if v.bit_count() == 1:
                return 0, 0
            token = f"{v:x}/{left}"
            expect(left > 0 and token in actions, "uncovered observation branch")
            q = actions[token]
            expect(type(q) is int and 0 <= q < len(self.questions), "invalid question")
            seen.add(token)
            used.add(q)
            cases = [follow(y, left-1) for y in self.split(v, q)]
            return 1+max(x for x, _ in cases), self.length[q]+max(y for _, y in cases)

        results = [follow(v, depth) for v in self.roots]
        cost = [init+max(pair[i] for pair in results) for i, init in enumerate(self.initial)]
        expect(set(actions) == seen, "unreachable policy state")
        expect(cost == [strategy["questions"], strategy["visits"]], "wrong worst cost")
        return [*cost, len(seen), len(used)]

    def visit_obstruction(self, core, budget):
        """Exact decision game on a small subset. Ignore the limit on question count."""
        expect(core > 0 and any(core & root == core for root in self.roots), "bad initial core")
        choices = []
        for q in self.order:
            groups = self.split(core, q)
            if core in groups:
                continue
            # A cheaper or equally cheap earlier question refines this one
            # whenever each of its possible responses fits in some new group.
            if any(all(any(x & y == x for y in groups) for x in earlier) for _, earlier in choices):
                continue
            choices.append((self.length[q], groups))

        @lru_cache(None)
        def achievable(v, limit):
            if v.bit_count() <= 1:
                return True
            for price, sets in choices:
                if price > limit:
                    break
                if not any(v & m == v for m in sets) and all(achievable(v & m, limit-price) for m in sets):
                    return True
            return False

        expect(not achievable(core, budget-self.initial[1]), "purportedly impossible cost is possible")
        return budget+1

    def refute(self, proof):
        """Certify that every possible first move admits an adversarial continuation."""
        costs = self.affordable
        done = []
        for index, (mask, depth, limit, refs) in enumerate(proof):
            v = int(mask, 16)
            expect(v > 0 and v & self.full == v and v.bit_count() >= 2, "invalid subproblem")
            expect(type(depth) is int and type(limit) is int and depth >= 1 and limit >= 0, "bad limits")
            usable = costs[min(limit, self.max_cost)]
            informative = 0
            for i, j in combinations(bits(v), 2):
                mask, shortest = self.distinguish[i, j]
                informative |= mask
                # If the pair can give a common answer now and no possible
                # follow-up can split it in budget, the move fails.
                balance = 0 if depth == 1 else min(self.max_cost, max(limit-shortest, 0))
                usable &= mask | costs[balance]
            # If no pair is separated the adversary can keep v intact.
            # Such a move may be deleted from any shortest successful strategy.
            usable &= informative
            for child in refs:
                expect(type(child) is int and 0 <= child < index, "circular proof")
                smaller, k, allowance, splits = done[child]
                expect(v & smaller == smaller and k == depth-1, "unrelated subproblem")
                # All labels of the child must admit the same answer. A bound
                # of k times the maximum length already allows every k-step plan.
                cheap = 0 if allowance >= k*self.max_cost else max(0, limit-allowance-1)
                usable &= splits | costs[min(cheap, self.max_cost)]
            expect(not usable, ("unjustified query", index, (usable & -usable).bit_length()-1))
            done.append((v, depth, limit, informative))
        v, d, l, _ = done[-1]
        expect(any(root & v == v for root in self.roots), "not a possible initial response")
        return [d+self.initial[0], l+self.initial[1]]


def verify(book, fixed, cert):
    delta = Fraction(cert["delta"])
    expect(delta == Fraction(27, 256), "wrong separation")
    game = Game(book, delta, fixed)
    expect(game.ids == cert["representatives"], "wrong representatives")
    upper = [game.policy(plan) for plan in cert["policies"]]
    minimum = min(row[1] for row in upper)
    game.visit_obstruction(int(cert["visit_core"], 16), minimum-1)
    excluded = [game.refute(p) for p in cert["refutations"]]
    # The first three words are prescribed. Every other word costs at
    # most max_cost, so the first exclusion also bounds unrestricted depth.
    expect(len(upper) == len(excluded) and bool(upper), "incomplete frontier")
    first = upper[0][0]-1
    expect(excluded[0] == [first, game.initial[1]+(first-game.initial[0])*game.max_cost],
           "no absolute depth lower bound")
    for index, (count, length, _, _) in enumerate(upper):
        expect(count == first+1+index, "missing question budget")
        if index:
            expect(upper[index-1][1] > length, "dominated policy")
            expect(excluded[index] == [count-1, upper[index-1][1]-1], "missing joint lower bound")
    return {"upper": upper, "excluded": excluded, "minimum_visits": minimum,
            "proof_nodes": [len(proof) for proof in cert["refutations"]]}


def main():
    cfg = read("experiments/m55.json")
    book = read("experiments/m55_questions.json.gz")
    doc = read("benchmarks/M55-adaptive.json.gz")
    print("M55 adaptive game OK", verify(book, cfg["queries"]["initial"], doc))


if __name__ == "__main__":
    main()

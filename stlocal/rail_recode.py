"""M47 supplement. Reversible sign-pair recoding and a shared XOR of products."""
from dataclasses import dataclass

from .boolean import update
from .rail_compile import graph_for
from .rail_polynomial import deposit, fit, indices
from .signed_support import Bound, domain, layout

STYLES = ("simplex", "reachable")
CAPS = ("same", "plus_one")


def encodings(plan):
    signs = plan.forms[0][2]
    alternatives = {"plain": ()}
    for name in ("positive", "negative", "aligned", "opposite"):
        target = []
        for j in range(0, len(signs), 2):
            if signs[j] != -signs[j+1]:
                raise ValueError("expected opposite rail weights")
            dst = {"positive": 0, "negative": 1, "aligned": int(signs[j] < 0),
                   "opposite": int(signs[j] >= 0)}[name]
            target.append(j+dst)
        alternatives[name] = tuple(target)
    return alternatives


def transform(destinations, bits):
    return bits ^ sum(((bits >> (i ^ 1)) & 1) << i for i in destinations)


def changes(destinations, wires):
    return tuple(update((wires[i ^ 1],), wires[i]) for i in destinations)


@dataclass(frozen=True)
class Segment:
    terms: tuple
    gates: int
    scratch: int


def segment(rows):
    rows = tuple(rows)
    prefixes = {seq[:j] for seq, _ in rows for j in range(2, len(seq))}
    price = sum(mask.bit_count() for _, mask in rows)+2*len(prefixes)
    return Segment(rows, price, max([0]+[len(c)-2 for c, _ in rows]))


@dataclass(frozen=True)
class Recipe:
    basis: str
    destinations: tuple
    direct: Segment
    parities: tuple

    @property
    def scratch(self):
        return max([self.direct.scratch]+[1+p.scratch for _, p in self.parities])

    @property
    def gates(self):
        return (2*len(self.destinations)+self.direct.gates
                +sum(2*p.gates+mask.bit_count() for mask, p in self.parities))

    def report(self):
        return {"basis": self.basis, "targets": self.destinations,
                "per_deposit": {"recoding": 2*len(self.destinations), "direct": self.direct.gates,
                                "parity": self.gates-2*len(self.destinations)-self.direct.gates},
                "groups": [(m, len(p.terms), p.gates) for m, p in self.parities]}


def share(name, targets, polynomial, cap):
    best = Recipe(name, targets, segment(polynomial.terms), ())
    bundles = {m for _, m in polynomial.terms if m.bit_count() > 2}
    for m in sorted(bundles, key=lambda k: (-k.bit_count(), k)):
        direct = segment((seq, bits) for seq, bits in best.direct.terms if bits != m)
        group = segment((seq, 1) for seq, bits in best.direct.terms if bits == m)
        trial = Recipe(name, targets, direct, (*best.parities, (m, group)))
        if trial.scratch <= cap and trial.gates < best.gates:
            best = trial
    return best


def emit(recipe, sources, outputs, temp):
    pre = changes(recipe.destinations, sources)
    result = [*pre, *deposit(recipe.direct, sources, outputs, temp)]
    for mask, group in recipe.parities:
        collect = deposit(group, sources, (temp[-1],), temp[:-1])
        result.extend(collect)
        result.extend(update((temp[-1],), outputs[i]) for i in indices(mask))
        result.extend(reversed(collect))
    result.extend(reversed(pre))
    if len(result) != recipe.gates:
        raise ArithmeticError("bad parity charge")
    return tuple(result)


@dataclass(frozen=True)
class Variant:
    graph: object
    layout: object
    table: tuple
    recipe: Recipe
    prices: dict

    def outer(self):
        wires = tuple(1+self.graph.program.scratch+i for i in self.layout.variables)
        return changes(self.recipe.destinations, wires)


def variants(basis, den, style, limits, roles):
    """Both caps use only widths from the public format and the plain polynomial."""
    if style not in STYLES:
        raise ValueError("unknown support")
    plan = layout(basis, den, limits)
    table, _ = domain(plan, style, limits)
    table = tuple(table)
    candidates = {key: [] for key in CAPS}
    prices = {}
    for name, transform_bits in encodings(plan).items():
        work = tuple(sorted((transform(transform_bits, x), y) for x, y in table))
        try:
            poly = fit(work, len(plan.variables), plan.outputs, limits["degree"],
                       limits["terms"], limits["rounds"])
        except Bound as exc:
            if name == "plain":
                raise
            prices[name] = {"stop": str(exc)}
            continue
        if name == "plain":
            # M42 reserves at least 2*precision-1 scratch lines.
            caps = (poly.scratch, min(poly.scratch+1, 2*den.bit_length()-1))
        cost = {"direct": [poly.gates+2*len(transform_bits), poly.scratch]}
        for option, cap in zip(CAPS, caps, strict=True):
            proposal = share(name, transform_bits, poly, cap)
            cost[option] = [proposal.gates, proposal.scratch]
            if proposal.scratch <= cap:
                candidates[option].append(proposal)
        prices[name] = cost
    result = {}
    for option, choices in candidates.items():
        selected = min(choices, key=lambda v: (v.gates, v.scratch, len(v.destinations), v.basis))
        graph = graph_for(plan, selected, roles, emit)
        if graph.program.width > limits["wires"] or len(graph.program.gates) > limits["events"]:
            raise Bound("hardware")
        result[option] = Variant(graph, plan, table, selected, prices)
    return result

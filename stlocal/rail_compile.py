"""M47. Keep the original swaps. Replace only the two output deposits."""
from dataclasses import dataclass
from hashlib import sha256

from .components import Program
from .evidence import canonical
from .observer_checks import propagate
from .rail_polynomial import Polynomial, deposit, fit
from .signed_circuit import Graph, permute
from .signed_support import Bound, Layout, domain, layout


@dataclass(frozen=True)
class Compilation:
    graph: Graph
    layout: Layout
    table: tuple
    polynomial: Polynomial
    states: int

    def certificate(self):
        return {"states": self.states, "traversed": 2*self.states, "patterns": len(self.table),
                "table_hash": sha256(canonical(self.table)).hexdigest(),
                "variables": self.layout.variables, "polynomial": self.polynomial.report()}


def graph_for(plan, polynomial, roles, emit=deposit):
    scratch = polynomial.scratch
    temporary = tuple(range(1, scratch+1))
    start = 1+scratch
    data = tuple(range(start, start+len(plan.initial)))
    public = tuple(range(start+len(data), start+len(data)+plan.outputs))
    a, b = plan.moves
    inverse = {old: new for new, old in enumerate(a)}
    unconditional = permute(data, a)
    controlled = permute(data, [inverse[j] for j in b], 0)
    output = emit(polynomial, tuple(data[i] for i in plan.variables), public, temporary)
    gates = (*output, *unconditional, *controlled, *output)
    program = Program(1, scratch, len(data)+len(public), gates, tuple(roles[g.kind] for g in gates))
    bill = {"old": len(output), "unconditional": len(unconditional),
            "controlled": len(controlled), "new": len(output)}
    return Graph(program, plan.denominator, 1, public, bill, plan.initial, plan.denominator)


def compile_readout(basis, denominator, style, limits, roles):
    """No reference graph, mode oracle, or training transcript is an input."""
    plan = layout(basis, denominator, limits)
    table, states = domain(plan, style, limits)
    table = tuple(table)
    poly = fit(table, len(plan.variables), plan.outputs, limits["degree"],
               limits["terms"], limits["rounds"])
    graph = graph_for(plan, poly, roles)
    if graph.program.width > limits["wires"]:
        raise Bound("wires")
    if len(graph.program.gates) > limits["events"]:
        raise Bound("events")
    return Compilation(graph, plan, table, poly, states)


def check_deposit(result, recoding=()):
    """Test the actual isolated gates on the promised domain, including scratch."""
    graph = result.graph
    program = graph.program
    n = graph.bill["old"]
    word = program.gates[:n]
    if word != program.gates[len(program.gates)-n:]:
        raise ArithmeticError("old and new deposits differ")
    table = result.table
    start = [0]*program.width
    expected = [0]*program.width
    offset = 1+program.scratch
    controls = [offset+i for i in result.layout.variables]
    for j, w in enumerate(controls):
        start[w] = expected[w] = sum(((x >> j) & 1) << k for k, (x, _) in enumerate(table))
    for j, w in enumerate(graph.public):
        start[w] = sum(1 << k for k in range(j % 2, len(table), 2))
        expected[w] = start[w] ^ sum(((y >> j) & 1) << k for k, (_, y) in enumerate(table))
    allowed = set(controls) | set(range(1, offset))
    k = len(recoding)
    if k and (word[:k] != recoding or word[-k:] != recoding[::-1]
              or any(g.kind != "CX" or not set(g.ports) <= set(controls) for g in recoding)):
        raise ArithmeticError("unbalanced rail transform")
    for g in word[k:len(word)-k]:
        if (any(w not in allowed for w in g.ports[:-1])
                or not (0 < g.ports[-1] < offset or g.ports[-1] in graph.public)):
            raise ArithmeticError("deposit interface violation")
    out = propagate(word, range(n), start, len(table))
    if out != tuple(expected) or propagate(word, reversed(range(n)), out, len(table)) != tuple(start):
        raise ArithmeticError("isolated deposit or cleanup failed")


def swaps(word, temporary, edge):
    """Normalize line numbers so changing scratch cannot hide a modified swap."""
    if edge < 0 or 2*edge > len(word):
        raise ValueError("wrong readout span")
    return tuple((kind, *(i-temporary if i else 0 for i in wires))
                 for kind, *wires in word[edge:len(word)-edge])

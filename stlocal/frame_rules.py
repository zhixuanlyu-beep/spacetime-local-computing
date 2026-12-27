"""M49 finite local frame checks. Explicit matching composition, no active queue."""
from itertools import product

from .delivery_domain import signature
from .interaction import Circuit, D, E, G


class Micro(Circuit):
    """An open frame at each numbered boundary. A decoder returns a bare bit."""

    def __init__(self, rep, op, bits):
        sizes = {"literal": 1, "discard": 0, "copy": 2, "select": 1, "decode": 1}
        self.rep, self.outputs = rep, sizes[op]
        self.wires = [-1]*(3*self.outputs)
        self.kinds = [-1]*self.outputs
        self.inputs = []
        if op == "literal":
            # Actual input preparation uses a placeholder, followed by
            # exchanging the two ports and filling the P bypass when set.
            result = (self.literal(None),)
            if bits[0]:
                s, spare = self.inputs[0]
                i, j = self.wires[s+1:s+3]
                self.wires[i], self.wires[j] = s+2, s+1
                self.wires[s+1], self.wires[s+2] = j, i
                if spare is not None:
                    self.kinds[spare//3] = G
                    self.link(spare+1, spare+2)
        elif op in ("discard", "copy"):
            result = self.fan(self.literal(bits[0]), self.outputs)
        elif op == "select":
            result = (self.mux(*(self.literal(b) for b in bits)),)
        else:
            self.decode(self.literal(bits[0]), 1)
            result = ()
        for j, p in enumerate(result):
            self.link(3*j+1, p)
        self.validate()

    def state(self):
        return tuple(self.kinds), tuple(self.wires)

    def expected(self, bits, op):
        if op == "select":
            bits = (bits[1] if bits[0] else bits[2],)
        self.kinds = [-1]*self.outputs
        self.wires = [-1]*(3*self.outputs)
        for j in range(self.outputs):
            p = self.bit(bits[0]) if op == "decode" else self.literal(bits[0])
            self.link(3*j+1, p)
        self.validate()
        return rooted(self.state())


def reindex(kinds, wires, ids):
    mapping = {old: new for new, old in enumerate(ids)}
    links = []
    for old in ids:
        for x in range(3*old, 3*old+3):
            y = wires[x]
            if y < 0:
                links.append(-1)
            else:
                if y == x or wires[y] != x:
                    raise ArithmeticError("not a matching")
                links.append(3*mapping[y//3]+y % 3)
    return tuple(kinds[i] for i in ids), tuple(links)


def rooted(state):
    """Renumber by first appearance from fixed roots. Reject all garbage."""
    kinds, links = state
    ids = [j for j, v in enumerate(kinds) if v == -1]
    placed = set(ids)
    for j in ids:
        for y in links[3*j:3*j+3]:
            if y >= 0 and y//3 not in placed:
                ids.append(y//3)
                placed.add(y//3)
    if len(placed) != len(kinds):
        raise ArithmeticError("residual disconnected component")
    return reindex(kinds, links, ids)


def pairs(state):
    kinds, wires = state
    for j, typ in enumerate(kinds):
        x = wires[3*j]
        if typ >= 0 and x % 3 == 0 and x > 3*j:
            yield j, x//3


def contract(state, pair):
    """Keep disconnected components until the final root check.

    Auxiliary slots of both retiring cells form the seam between the old
    matching and the local replacement. Each path must have two surviving
    endpoints. A closed seam is a bare cycle and counts as a failure.
    """
    kinds, wires = map(list, state)
    a, b = pair
    if wires[3*a] != 3*b:
        raise ValueError("not a principal pair")
    if kinds[a] > kinds[b]:
        a, b = b, a
    x, y = 3*a, 3*b
    change = {}

    def new(kind):
        cell = len(wires)
        wires.extend([-1]*3)
        kinds.append(kind)
        return cell

    if kinds[a] == kinds[b]:
        if kinds[a] != E:
            for i in (1, 2):
                t = y+(3-i if kinds[a] == G else i)
                change[x+i], change[t] = t, x+i
    elif kinds[a] == E:
        change[y+1], change[y+2] = new(E), new(E)
    else:
        for i in (1, 2):
            change[x+i] = new(D)
            change[y+i] = new(G)
        for i, j in product((1, 2), repeat=2):
            h, k = change[x+i]+j, change[y+j]+i
            wires[h], wires[k] = k, h
    unseen = set(change)
    while unseen:
        todo, ends = [unseen.pop()], []
        while todo:
            edge = todo.pop()
            for other in (wires[edge], change[edge]):
                if other not in change:
                    ends.append(other)
                elif other in unseen:
                    todo.append(other)
                    unseen.remove(other)
        if len(ends) != 2:
            raise ArithmeticError("bare cycle")
        i, j = ends
        wires[i], wires[j] = j, i
    return reindex(kinds, wires, [v for v in range(len(kinds)) if v not in pair])


def check_case(rep, op, bits, limit):
    net = Micro(rep, op, bits)
    start = net.state()
    goal = net.expected(bits, op)
    table, ids = [start], {start: 0}
    depth, paths, trace = [0], [1], [()]
    endpoints, edges, terminal = 0, [], set()
    for i, state in enumerate(table):
        outgoing = []
        try:
            for move in pairs(state):
                after = contract(state, move)
                if after not in ids:
                    if len(ids) == limit:
                        raise ArithmeticError("frame state limit")
                    ids[after] = len(table)
                    table.append(after)
                    depth.append(depth[i]+1)
                    paths.append(0)
                    trace.append((*trace[i], move))
                j = ids[after]
                if depth[j] != depth[i]+1:
                    raise ArithmeticError("cycle or unequal lengths")
                outgoing.append((*move, j))
                paths[j] += paths[i]
            if not outgoing:
                if rooted(state) != goal:
                    raise ArithmeticError("noncanonical boundary")
                endpoints += paths[i]
                terminal.add(depth[i])
        except ArithmeticError as error:
            raise ValueError((rep, op, bits, trace[i], str(error))) from error
        edges.append(outgoing)
    if len(terminal) != 1 or not endpoints:
        raise ArithmeticError("missing or inconsistent terminal")
    return {"cuts": len(table), "work": terminal.pop(), "orders": endpoints,
            "initial": start, "goal": goal, "states": signature(table), "edges": edges}


def tables(limit):
    full = {}
    for rep in ("S", "P"):
        ops = full[rep] = {}
        for op in ("literal", "discard", "copy", "select", "decode"):
            num = 3 if op == "select" else 1
            ops[op] = [check_case(rep, op, bits, limit) for bits in product((0, 1), repeat=num)]
    return full


def work(full):
    return {rep: {k: [q["work"] for q in values] for k, values in ops.items()}
            for rep, ops in full.items()}

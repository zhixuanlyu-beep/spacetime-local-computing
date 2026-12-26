"""Mine closed intervals of a reduced decision graph, certifying their full interface.

Each region returns one XOR target. Its three boundary values may be correlated
in the parent. We still test every value independently before allowing substitution.
"""
from collections import Counter
from dataclasses import dataclass
from itertools import chain

from .boolean import anf, controls, update
from .components import Program
from .logic import bit_rows
from .templates import normalize


def essential(n, truth):
    """Reject a nominal source if no input distinguishes its two values."""
    return all(any(((truth >> x) ^ (truth >> (x ^ (1 << bit)))) & 1
                   for x in range(1 << n) if not (x >> bit) & 1) for bit in range(n))


def replay(gates, inputs, scratch, target):
    initial = [*inputs] + [0]*scratch + [target]
    frame = initial.copy()
    for gate in gates:
        gate.apply(frame)
    if frame[:-1] != initial[:-1]:
        raise ValueError("region did not restore the context")
    result = frame[-1]
    for gate in reversed(gates):
        gate.apply(frame)
    if frame != initial:
        raise ValueError("failed reverse replay")
    return result


@dataclass(frozen=True, order=True)
class Region:
    start: int
    end: int  # inclusive decision-node indices
    key: int
    wires: tuple  # parent sockets in canonical source order
    old: int      # whole-circuit contribution, including the cleanup sweep
    new: int

    @property
    def saving(self):
        return self.old-self.new


def group_controls(graph):
    return tuple(tuple(controls(node)) for node in graph.nodes)


def local_word(groups, width, start, end, boundary):
    """Turn a closed sequence of node definitions into a cleaned subcircuit."""
    sources = tuple(boundary) + tuple(range(width+start, width+end+1))
    if len(boundary) != 3 or len(set(sources)) != len(sources):
        raise ValueError("duplicate or missing socket")
    binding = {p: i for i, p in enumerate(sources)}
    prep, body = [], []
    for k in range(start, end+1):
        where = body if k == end else prep
        for row in groups[k]:
            where.append(update(tuple(binding[p] for p in row), binding[width+k]))
    return tuple(prep + body + prep[::-1])


def inspect(graph, groups, readers, start, end, roles):
    n = len(graph.order)
    if not (0 <= start < end < len(groups) and end-start <= 3):
        raise ValueError("invalid region bounds")
    for k in range(start, end):
        uses = readers.get(n+k, ())
        if not uses:
            return None, "unused_node"
        if max(uses) > end:
            return None, "external_reader"
    inputs = sorted({w for g in groups[start:end+1] for pair in g for w in pair if w < n+start})
    if len(inputs) != 3:
        return None, "boundary_width"
    old = local_word(groups, n, start, end, inputs)
    truth = sum(replay(old, x, end-start, 0) << i for i, x in enumerate(bit_rows(3)))
    if not essential(3, truth):
        return None, "redundant_socket"
    (_, key), ports = normalize(3, truth)
    new = anf(3, key, roles)
    for j, x in enumerate(bit_rows(3)):
        for target in (0, 1):
            clean = replay(old, x, end-start, target)
            fresh = replay(new.gates, tuple(x[w] for w in ports), new.scratch, target)
            if clean != fresh or clean != (target ^ ((truth >> j) & 1)):
                raise ValueError("local XOR contract failed")
    # Original internal outputs are ordinarily uncomputed only at the end
    # of the parent. The substituted block returns its temporary immediately.
    factor = 1 if end == len(groups)-1 else 2
    original = 2*sum(len(g) for g in groups[start:end])+factor*len(groups[end])
    option = Region(start, end, key, tuple(inputs[w] for w in ports),
                    original, factor*len(new.gates))
    return option, "useful" if option.saving > 0 else "no_saving"


def scan(graph, roles):
    groups = group_controls(graph)
    readers = {}
    for k, terms in enumerate(groups):
        for w in chain.from_iterable(terms):
            readers.setdefault(w, set()).add(k)
    tally, candidates = Counter(), []
    for i in range(len(groups)):
        for j in range(i+1, min(i+4, len(groups))):
            option, reason = inspect(graph, groups, readers, i, j, roles)
            tally[reason] += 1
            if option:
                candidates.append(option)
    return tuple(candidates), dict(tally)


def cover(size, candidates, keys):
    """Maximum saving disjoint intervals, with a reproducible tie order."""
    ending = [[] for _ in range(size)]
    for c in candidates:
        if not (0 <= c.start < c.end < size):
            raise ValueError("out of range interval")
        if c.saving > 0 and c.key in keys:
            ending[c.end].append(c)
    dp = [(0, 0, ())]
    for group in ending:
        best = dp[-1]
        for c in group:
            cost, n, path = dp[c.start]
            best = min(best, (cost-c.saving, n+1, path+(c,)))
        dp.append(best)
    cost, _, chosen = dp[-1]
    return -cost, chosen


def compile_cover(graph, chosen, roles):
    """Rebind every live wire and uncompute the parent using its actual prefix."""
    n, size = len(graph.order), len(graph.nodes)
    if not chosen:
        return graph.compile(roles)
    valid, _ = scan(graph, roles)
    if any(c not in valid or c.saving <= 0 for c in chosen):
        raise ValueError("uncertified replacement")
    if any(u.end >= v.start for u, v in zip(chosen, chosen[1:])):
        raise ValueError("overlapping or unordered regions")
    by_start = {c.start: c for c in chosen}
    macros = {c.key: anf(3, c.key, roles) for c in chosen}
    temporary = max(p.scratch for p in macros.values())
    kept = size-sum(c.end-c.start for c in chosen)
    scratch = kept-1+temporary
    sockets = {p: p for p in range(n)}
    groups = group_controls(graph)
    prep, output = [], []
    i = blocks = 0
    while i < size:
        item = by_start.get(i)
        last = item.end if item else i
        root = last == size-1
        out = n+scratch if root else n+blocks
        if item:
            word = macros[item.key]
            if word.scratch > 1:
                raise ValueError("local auxiliary budget exceeded")
            binding = (tuple(sockets[x] for x in item.wires)
                       + ((n+kept-1,) if word.scratch else ()) + (out,))
            emitted = [gate.mapped(binding) for gate in word.gates]
        else:
            emitted = [update(tuple(sockets[p] for p in row), out) for row in groups[i]]
        (output if root else prep).extend(emitted)
        sockets[n+last] = out
        i = last+1
        blocks += 1
    if graph.root & 1:
        output.append(update((), n+scratch))
    gates = tuple(prep + output + prep[::-1])
    if len(gates)+sum(r.saving for r in chosen) != graph.rank()[0]:
        raise ValueError("inconsistent replacement cost")
    return Program(n, scratch, 1, gates, tuple(roles[g.kind] for g in gates))

"""Bind decision-graph regions and ordinary nodes as actual callable XOR chips."""
from collections import Counter
from dataclasses import dataclass, replace
from itertools import chain

from .boolean import anf, update
from .components import Program
from .logic import bit_rows
from .motifs import Recipe
from .regions import group_controls, replay


@dataclass(frozen=True)
class Block:
    program: Program
    sources: tuple
    macro: int | None = None


def split(graph, chosen, roles):
    n = len(graph.order)
    groups = group_controls(graph)
    if not groups:
        raise ValueError("expected a nontrivial decision graph")
    replacements = {item.start: item for item in chosen}
    sockets = {w: w for w in range(n)}
    blocks = []
    i = 0
    while i < len(groups):
        item = replacements.get(i)
        last = item.end if item else i
        if item:
            incoming = item.wires
            program = anf(3, item.key, roles)
        else:
            incoming = tuple(dict.fromkeys(chain.from_iterable(groups[i])))
            at = {w: j for j, w in enumerate(incoming)}
            gates = tuple(update(tuple(at[w] for w in row), len(at)) for row in groups[i])
            program = Program(len(at), 0, 1, gates, tuple(roles[g.kind] for g in gates))
        if last == len(groups)-1 and graph.root & 1:
            program = replace(program, gates=program.gates+(update((), program.outputs[0]),),
                              witnesses=program.witnesses+(roles["X"],))
        args = tuple(sockets[w] for w in incoming)
        sockets[n+last] = n+len(blocks)
        blocks.append(Block(program, args, item.key if item else None))
        i = last+1
    if [p.macro for p in blocks if p.macro is not None] != [c.key for c in chosen]:
        raise ValueError("overlapping regions")
    return tuple(blocks)


def certify(whole, blocks, truth):
    """Check the wiring before execution and both targets on every input row."""
    n = whole.inputs
    work = len(blocks)-1
    local = max(b.program.scratch for b in blocks)
    if work+local != whole.scratch:
        raise ValueError("miscounted parent or private storage")
    # Compare the mapped primitive inventory, including physical wire names.
    # Replaying XOR chips for cleanup can permute gates inside a chip.
    inventory = Counter()
    for j, b in enumerate(blocks):
        if (len(b.sources) != b.program.inputs or len(set(b.sources)) != len(b.sources)
                or any(type(w) is not int or not 0 <= w < n+j for w in b.sources)):
            raise ValueError("invalid parent socket")
        binding = (b.sources + tuple(range(n+work, n+work+b.program.scratch))
                   + ((n+j,) if j < work else whole.outputs))
        for gate in b.program.gates:
            inventory[gate.mapped(binding)] += 1 if j == work else 2
    if inventory != Counter(whole.gates):
        raise ValueError("split changed primitive inventory")
    order = list(enumerate(blocks))
    for index, row in enumerate(bit_rows(n)):
        for target in (0, 1):
            expected = target ^ ((truth >> index) & 1)
            if replay(whole.gates, row, whole.scratch, target) != expected:
                raise ValueError("wrong inline program")
            frame = [*row]+[0]*work+[target]
            for j, block in order + order[-2::-1]:
                sources = tuple(frame[k] for k in block.sources)
                frame[n+j] = replay(block.program.gates, sources, block.program.scratch, frame[n+j])
            if frame != [*row]+[0]*work+[expected]:
                raise ValueError("bad split interface")
    return 2 << n


@dataclass(frozen=True)
class Plan:
    truth: int
    forward: tuple  # (catalog key, bound input and output wires, optional region key)

    @property
    def sequence(self):
        return self.forward + self.forward[-2::-1]


@dataclass(frozen=True)
class Job:
    plan: Plan
    bits: tuple
    target: int
    wanted: int
    method: str

    @property
    def scratch(self):
        return len(self.plan.forward)-1

    def frame(self):
        return [*self.bits]+[0]*self.scratch+[self.target]

    def operations(self):
        return tuple((key, wires) for key, wires, _ in self.plan.sequence)


def bind(width, truth, blocks, catalog, indices):
    """Append-only key assignment. No union or re-sorting across the split."""
    steps = []
    for j, b in enumerate(blocks):
        p = b.program
        if p not in indices:
            key = len(catalog)
            catalog.append(Recipe(key, (), p, p.net().paths))
            indices[p] = key
        steps.append((indices[p], b.sources+(width+j,), b.macro))
    return Plan(truth, tuple(steps))

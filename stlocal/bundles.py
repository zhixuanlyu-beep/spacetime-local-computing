"""Multi-output contiguous subgraphs that preserve every parent workspace bit."""
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from .components import Program
from .logic import bit_rows


@dataclass(frozen=True)
class Chunk:
    program: Program
    sources: tuple
    targets: tuple
    macro: int | None

    @property
    def size(self):
        return len(self.targets)

    @property
    def role(self):
        if self.size > 1:
            return "bundle"
        return "node" if self.macro is None else "macro"

    def ports(self):
        return self.sources+self.targets


def possible(blocks, start, length, limits):
    if not 0 <= start < len(blocks) or length < 1 or start+length > len(blocks):
        return False
    if length == 1:
        return True
    # Never put the result node in a block requiring partial cleanup.
    if length > limits["bundle_nodes"] or start+length == len(blocks):
        return False
    items = blocks[start:start+length]
    return (all(b.macro is None and not b.program.scratch for b in items)
            and sum(len(b.program.gates) for b in items) <= limits["bundle_gates"])


def combine(n, blocks, start, length, limits):
    """Sources outside the chunk are normalized by first use, then output ports."""
    if not possible(blocks, start, length, limits):
        raise ValueError("illegal group boundary")
    items = blocks[start:start+length]
    targets = tuple(range(n+start, n+start+length))
    for j, block in enumerate(items):
        if (len(block.sources) != block.program.inputs or block.program.output_count != 1
                or len(set(block.sources)) != len(block.sources)
                or any(type(x) is not int or not 0 <= x < n+start+j for x in block.sources)):
            raise ValueError("invalid parent binding")
    if length == 1:
        b = items[0]
        return Chunk(b.program, b.sources, targets, b.macro)
    sources = tuple(dict.fromkeys(x for b in items for x in b.sources if x < targets[0]))
    port = {k: i for i, k in enumerate(sources+targets)}
    program, witnesses = [], []
    for b, y in zip(items, targets, strict=True):
        args = tuple(port[x] for x in b.sources+(y,))
        program.extend(g.mapped(args) for g in b.program.gates)
        witnesses.extend(b.program.witnesses)
    packed = Program(len(sources), 0, length, tuple(program), tuple(witnesses))
    return Chunk(packed, sources, targets, None)


@lru_cache(maxsize=8192)
def installation(program):
    """One preparation and teardown at the M17 price, outside execution."""
    return (1+3*len(program.gates)+2*sum(len(g.ports) for g in program.gates)
            + 3*program.width)


def per_call(p, active, relaxed=False):
    work = 1+2*(p.inputs+p.output_count)+len(p.gates)+p.width
    access = 1+len(active) if active and not relaxed else 0
    return work+access+(0 if p in active else installation(p))


def intervals(n, blocks, limits):
    for i in range(len(blocks)):
        for size in range(1, limits["bundle_nodes"]+1):
            if not possible(blocks, i, size, limits):
                break
            yield i, combine(n, blocks, i, size, limits)


@dataclass(frozen=True)
class Choice:
    chunks: tuple
    work: int
    effort: tuple

    def stats(self):
        return {"lengths": [c.size for c in self.chunks], "estimated_calls_work": self.work,
                "planner": dict(self.effort), "fee": sum(v for _, v in self.effort)}


def choose(n, blocks, limits, active=frozenset(), mode="adaptive"):
    """Follow the fixed prefix store. The only new input is the current task."""
    if not blocks or mode not in ("plain", "greedy", "adaptive", "bound"):
        raise ValueError("invalid grouping mode")
    charges = Counter()
    end = len(blocks)
    if mode in ("plain", "greedy"):
        i, work, chunks = 0, 0, []
        while i < end:
            size = 1
            if mode == "greedy":
                while possible(blocks, i, size+1, limits):
                    size += 1
                charges["candidates"] += 1
                charges["sources"] += sum(len(b.sources) for b in blocks[i:i+size])
                charges["gates"] += sum(len(b.program.gates) for b in blocks[i:i+size])
            c = combine(n, blocks, i, size, limits)
            i += size
            chunks.append(c)
            work += (1 if i == end else 2)*per_call(c.program, active)
        return Choice(tuple(chunks), work, tuple(sorted(charges.items())))

    # Each arc is a legal chunk. Length decreases from left to right in
    # the final tie-break only. The terminal update is always a singleton.
    paths = {end: ((0, 0, ()), ())}
    for i in reversed(range(end)):
        variants = []
        for k in range(1, limits["bundle_nodes"]+1):
            if not possible(blocks, i, k, limits):
                break
            block = combine(n, blocks, i, k, limits)
            charges["candidates"] += 1
            charges["sources"] += sum(len(b.sources) for b in blocks[i:i+k])
            charges["gates"] += len(block.program.gates)
            charges["lookups"] += 1
            charges["comparisons"] += 1
            price = per_call(block.program, active, mode == "bound")
            count = 1 if i+k == end else 2
            (cost, calls, priority), path = paths[i+k]
            variants.append(((cost+count*price, calls+count, (-k,)+priority), (block,)+path))
        paths[i] = min(variants, key=lambda row: row[0])
    score, selected = paths[0]
    return Choice(selected, score[0], tuple(sorted(charges.items())))


def simulate(frame, chunk, inverse):
    p = chunk.program
    local = [frame[x] for x in chunk.sources]+[0]*p.scratch+[frame[x] for x in chunk.targets]
    for g in (reversed(p.gates) if inverse else p.gates):
        g.apply(local)
    if local[:p.inputs+p.scratch] != [frame[x] for x in chunk.sources]+[0]*p.scratch:
        raise ValueError("changed external source or dirty private work")
    for w, value in zip(chunk.targets, local[p.inputs+p.scratch:], strict=True):
        frame[w] = value


def forward_word(n, chunks, work):
    sequence, start = [], n
    for c in chunks:
        p = c.program
        if (c.targets != tuple(range(start, start+p.output_count))
                or len(c.sources) != p.inputs or len(set(c.sources)) != p.inputs
                or any(type(v) is not int or not 0 <= v < start for v in c.sources)):
            raise ValueError("aliased or out-of-order grouped sockets")
        # Number private lanes above the parent result. They are returned in each call.
        binding = c.sources+tuple(range(n+work+1, n+work+1+p.scratch))+c.targets
        sequence.extend(g.mapped(binding) for g in p.gates)
        start += c.size
    if start != n+work+1 or chunks[-1].size != 1:
        raise ValueError("wrong parent output boundary")
    return tuple(sequence)


@lru_cache(maxsize=4096)
def verify_layout(n, blocks, chunks, truth):
    work = len(blocks)-1
    single = tuple(Chunk(b.program, b.sources, (n+i,), b.macro) for i, b in enumerate(blocks))
    if forward_word(n, single, work) != forward_word(n, chunks, work):
        raise ValueError("grouping changed primitive sequence")
    for j, x in enumerate(bit_rows(n)):
        for y in (0, 1):
            frame = list(x)+[0]*work+[y]
            for c in chunks:
                simulate(frame, c, False)
            for c in reversed(chunks[:-1]):
                simulate(frame, c, True)
            if frame != list(x)+[0]*work+[y ^ (truth >> j & 1)]:
                raise ValueError("incorrect grouped result or residual workspace")
    return 2 << n

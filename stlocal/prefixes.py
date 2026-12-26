"""M23 supplementary family. Rank all reachable exterior cuts on two disjoint arms."""
from bisect import bisect_left
from collections import Counter
from dataclasses import asdict, dataclass
from hashlib import sha256
from itertools import product
from math import ceil

from .causal_clock import background, forward
from .cut_memory import Pattern, Window, receive, send
from .evidence import canonical, check
from .protocol import ROOT

PREFIX_ID = "610dc2c8d2e98dedc38dc08f155c91e3851961f3a6dbc04616422d90855e970e"
FULL = Window(2, "full")
LEFT = tuple(range(-3, FULL.left-1, -1))
RIGHT = tuple(range(2, FULL.right+1))
LEFT_BITS = len(LEFT)


def alternatives(seed, sites, bound):
    """Independent enumeration of the signed-gradient constraints of one arm."""
    pool = {(0, 0)}
    for x in sites:
        i = x if x < 0 else x-1
        sign = seed.ring.black[i]
        increment = sign if x < 0 else -sign
        future = set()
        for height, bits in pool:
            for flip in (False, True):
                h = height + (increment if flip else 0)
                if 0 <= h <= bound[x]:
                    negative = (sign < 0) ^ flip
                    future.add((h, bits | (FULL.masks[i] if negative else 0)))
        pool = future
    return {bits for _, bits in pool}


def arm(seed, sites, bounds):
    """All legal prefixes under the caps, merging by local firing multiplicities."""
    record = sum(FULL.masks[x if x < 0 else x-1] for x in sites)
    limit = tuple(bounds[x] for x in sites)
    initial = (0,)*len(sites)
    seen = {initial: (seed, ())}
    pending = [initial]
    edges, sinks, merged = 0, 0, 0
    results = {}
    while pending:
        counts = pending.pop()
        world, word = seen[counts]
        code = FULL.encode(world) & record
        if code in results:
            raise ValueError("two prefixes of one arm share a direction code")
        results[code] = (world, word)
        moves = 0
        for j, x in enumerate(sites):
            if counts[j] >= limit[j] or not world.enabled(x):
                continue
            moves += 1
            after = world.fire(x)
            if after.fire(x, back=True) != world:
                raise ValueError("failed prefix inverse")
            later = (*counts[:j], counts[j]+1, *counts[j+1:])
            if later in seen:
                if seen[later][0] != after:
                    raise ValueError("prefix order changed a physical state")
                merged += 1
            else:
                seen[later] = after, word+(x,)
                pending.append(later)
        edges += moves
        sinks += int(moves == 0)
    if set(results) != alternatives(seed, sites, bounds):
        raise ValueError("reachability disagrees with edge-gradient recurrence")
    stats = {"caps": limit, "sites": sites, "cuts": len(results), "transitions": edges,
             "max_prefix": max(len(word) for _, word in results.values()), "merged": merged,
             "sinks": sinks}
    return results, stats


@dataclass(frozen=True)
class Ranked:
    """Only rank is retained. An expanded 20-bit scratch word is recomputed for a scan."""
    left: tuple
    right: tuple
    k: int = 2

    @property
    def size(self):
        return len(self.left)*len(self.right)

    @property
    def width(self):
        return (self.size-1).bit_length()

    def validate(self, register):
        if type(register) is not int or not 0 <= register < self.size:
            raise Pattern("unused rank")

    @staticmethod
    def index(table, word):
        i = bisect_left(table, word)
        if i == len(table) or table[i] != word:
            raise Pattern("cut outside registered prefixes")
        return i

    def encode(self, world, register=0):
        # Full-width XOR is its own inverse, even on non-blank scratch.
        if type(register) is not int or not 0 <= register < (1 << self.width):
            raise ValueError("bad register width")
        hi, lo = divmod(FULL.encode(world), 1 << LEFT_BITS)
        rank = self.index(self.left, lo) * len(self.right) + self.index(self.right, hi)
        return register ^ rank

    def expand(self, register):
        self.validate(register)
        left, right = divmod(register, len(self.right))
        return self.left[left] | (self.right[right] << LEFT_BITS)

    def balances(self, world, register, central, active, right_first):
        return FULL.balances(world, self.expand(register), central, active, right_first)

    fit = staticmethod(FULL.fit)
    next_site = staticmethod(FULL.next_site)


def build():
    seed = background(20, (0, 0, 1, 0), (0, 2, 2))
    _, (a, b) = forward(seed, 2, True)
    caps = Counter(a+b)
    # A dormant exterior edit reads and writes at most its site and two neighbors.
    if max(LEFT)+1 >= min(RIGHT)-1:
        raise ValueError("overlapping arm support")
    left, ls = arm(seed, LEFT, caps)
    right, rs = arm(seed, RIGHT, caps)
    book = Ranked(tuple(sorted(left)), tuple(sorted(i >> LEFT_BITS for i in right)))
    return book, left, right, {"left": ls, "right": rs}


def experiment():
    check(sha256((ROOT / "experiments" / "m23_prefix.json").read_bytes()).hexdigest(), PREFIX_ID)
    book, left, right, dimensions = build()
    stride = 1 if book.size <= 100_000 else ceil(book.size/10_000)
    group_ids, sizes, terminals, failures, pairs = {}, Counter(), [], [], []
    for rank, (lo, hi) in enumerate(product(book.left, book.right)):
        if rank % stride:
            continue
        start, _ = left[lo]
        for x in right[hi << LEFT_BITS][1]:
            start = start.fire(x)
        if book.encode(start) != rank or book.expand(rank) != FULL.encode(start):
            raise ValueError("incorrect prefix code")
        try:
            end = send(start, book, 2, True)
            if end.register != rank or receive(end, book, 2, True) != start:
                raise ValueError("failed ranked inverse")
        except ValueError as failure:
            failures.append([rank, str(failure)])
            continue
        bare = end.world, end.first, end.second
        if bare not in group_ids:
            group_ids[bare] = len(group_ids)
            terminals.append([asdict(part) for part in bare])
        index = group_ids[bare]
        sizes[index] += 1
        pairs.append((rank, index))
    largest = max(sizes.values(), default=0)
    summary = {**dimensions, "family": book.size, "stride": stride, "restored": len(pairs),
               "failures": len(failures), "terminal_classes": len(sizes),
               "largest_preimage": largest, "minimum_bits": (largest-1).bit_length() if largest else None,
               "rank_bits": book.width, "unused": (1 << book.width)-book.size,
               "table_payload_bits": LEFT_BITS*len(book.left) + len(RIGHT)*len(book.right),
               "temporary_expanded_bits": FULL.width, "protocol": PREFIX_ID}
    raw = {"left": [[i, left[i][1]] for i in book.left],
           "right": [[i, right[i << LEFT_BITS][1]] for i in book.right],
           "terminal_classes": terminals, "failures": failures, "rank_to_class": pairs}
    return summary, raw

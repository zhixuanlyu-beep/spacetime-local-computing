"""Finite static allocation. Inputs are key counts, per-key costs and layout.

The optimizer receives no tasks, future trace or labels denoting hot keys.
A predicted set is evaluated at the observed frequencies without modification.
"""
from dataclasses import dataclass
from itertools import combinations
from random import Random


@dataclass(frozen=True)
class Layout:
    sizes: tuple
    prices: tuple
    limit: int
    span: int
    policy: str
    seed: int | None = None

    def __post_init__(self):
        if (len(self.sizes) != len(self.prices) or not self.sizes
                or any(type(w) is not int or not 0 < w <= self.span for w in self.sizes)
                or any(type(c) is not int or c < 1 for c in self.prices)
                or not 0 < self.span <= self.limit
                or self.policy not in ("direct", "padded", "packed")
                or (self.seed is not None and self.policy != "direct")):
            raise ValueError("invalid layout or item")

    @property
    def slots(self):
        return min(len(self.sizes), self.limit // self.span)

    def mapping(self):
        numbers = list(range(len(self.sizes)))
        if self.seed is not None:
            Random(self.seed).shuffle(numbers)
        return tuple(k % self.slots for k in numbers)

    def validate(self, subset):
        if (tuple(sorted(set(subset))) != subset
                or any(type(i) is not int or not 0 <= i < len(self.sizes) for i in subset)):
            raise ValueError("bad set of resident graphs")
        size = sum(self.sizes[k] for k in subset)
        if size > self.limit or self.policy != "packed" and len(subset) > self.slots:
            raise ValueError("exceeds admission limit")
        if self.policy == "direct":
            mapping = self.mapping()
            if len({mapping[k] for k in subset}) != len(subset):
                raise ValueError("colliding resident keys")
        return size

    def extend(self, state, key, mapping):
        if self.policy == "direct":
            mask = 1 << mapping[key]
            return None if state & mask else state | mask
        if self.policy == "padded":
            return state+1 if state < self.slots else None
        use = state + self.sizes[key]
        return use if use <= self.limit else None


def frequencies(counts, layout):
    if not counts or any(type(k) is not int or not 0 <= k < len(layout.sizes)
                         or type(n) is not int or n < 1 for k, n in counts.items()):
        raise ValueError("invalid demand histogram")
    return sum(counts.values())


def gain(layout, counts, subset):
    """Relative to cold service. A training-only item still incurs its full price."""
    calls = frequencies(counts, layout)
    layout.validate(subset)
    saved = sum((counts.get(k, 0)-1)*layout.prices[k] for k in subset)
    return saved - (len(subset)+int(bool(subset)))*calls


def enumerate_sets(layout, counts):
    """Independent small-domain check, pricing acquisition, rental and lookup separately."""
    keys = sorted(counts)
    if len(keys) > 12:
        raise ValueError("diagnostic enumeration exceeds the declared domain")
    calls = frequencies(counts, layout)
    # Unrequested keys can only raise cost, even when there is free space.
    best = (0, 0, ())
    count = 1
    for n in range(1, len(keys)+1):
        for group in combinations(keys, n):
            try:
                size = layout.validate(group)
            except ValueError:
                continue
            count += 1
            missed = sum(counts[k]*layout.prices[k] for k in keys if k not in group)
            install = sum(layout.prices[k] for k in group)
            extra = missed + install + calls*(n+1) - sum(counts[k]*layout.prices[k] for k in keys)
            best = min(best, (extra, size, group))
    return best, count


def allocate(layout, counts, scale=1):
    """A state is a mask of occupied banks, a padded count or actual occupied sites."""
    if type(scale) is not int or scale < 1:
        raise ValueError("expected a positive integral planning horizon")
    calls = frequencies(counts, layout)
    target = {k: scale*v for k, v in counts.items()}
    budget = scale*calls
    mapping = layout.mapping()
    states = {0: (0, 0, ())}  # cost minus cold, before probes; physical weight; keys
    extensions = 0
    for k in sorted(target):
        extra = budget - (target[k]-1)*layout.prices[k]
        for used, (old, weight, chosen) in tuple(states.items()):
            extensions += 1
            nxt = layout.extend(used, k, mapping)
            if nxt is None:
                continue
            option = old + extra, weight + layout.sizes[k], chosen+(k,)
            if nxt not in states or option < states[nxt]:
                states[nxt] = option
    best = min((delta + (budget if chosen else 0), weight, chosen)
               for delta, weight, chosen in states.values())
    reference, admissible = enumerate_sets(layout, target)
    delta, size, selected = best
    if best != reference or -delta != gain(layout, target, selected):
        raise ValueError("selector disagrees with complete enumeration")
    effort = {"initial_counters": len(layout.sizes), "reads_and_increments": 2*calls,
              "scores": len(counts), "extensions": extensions, "terminal": len(states),
              "copies": len(selected)}
    return {"keep": selected, "gates": size, "predicted_saving": -delta,
            "feasible_sets": admissible, "operations": effort, "selector": sum(effort.values())}

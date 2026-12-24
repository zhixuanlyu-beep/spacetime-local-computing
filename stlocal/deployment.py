"""Gate-site-limited deployment with the M14 accounting contract."""
from collections import Counter
from random import Random

from .retention import STRUCTURE, Service


def structural_cost(recipe):
    """One installation plus retirement, independent of how long the cell lives."""
    p = recipe.program
    return 1 + 3*len(p.gates) + 2*sum(map(len, recipe.paths)) + 3*p.width


def static_subset(frequencies, catalog, limit, cold):
    """Best static, unpacked subset with one probe per request. Includes no-store."""
    calls = sum(frequencies.values())
    states = {0: (0, ())}
    for k in sorted(frequencies):
        recipe = catalog[k]
        weight = len(recipe.program.gates)
        benefit = (frequencies[k]-1)*structural_cost(recipe) - calls
        for used, (saved, chosen) in tuple(states.items()):
            new = used + weight
            if new <= limit and saved+benefit > states.get(new, (-1, ()))[0]:
                states[new] = saved+benefit, chosen+(k,)
    usage = min(states, key=lambda size: (-states[size][0], size))
    gain, subset = states[usage]
    if gain <= calls:
        return cold, ()
    return cold + calls - gain, subset


def cycle(label, k, period, inverse=False):
    """Extend the M14 cycle to arbitrary bank counts and local key sets."""
    if label is not None and label[0] != k:
        return label
    age = 0 if label is None else label[1]
    after = (age + (-1 if inverse else 1)) % period
    return (k, after) if after else None


class Shelf(Service):
    """Use the actual installer, slot handoff, reverse scan and tariff from M14."""
    def __init__(self, catalog, method, cfg, limit, seed=None, fixed=None):
        if method not in cfg["methods"]:
            raise ValueError("unknown deployment method")
        span = cfg["limits"]["cell_span"][method]
        maximum = cfg["limits"]["temporary_gate_sites"]
        if any(len(record.program.gates) > min(span, maximum) for record in catalog):
            raise ValueError("graph does not fit a reserved position")
        if limit == 0 or fixed == ():
            mode = "description"
        else:
            mode = "local" if fixed is None else "frozen"
        super().__init__(catalog, None, mode, cfg["limits"]["period"], ())
        indices = list(range(len(catalog)))
        if seed is not None:
            Random(seed).shuffle(indices)
        self.indices = tuple(indices)
        self.address_bits = max(1, (len(catalog)-1).bit_length())
        self.limit = limit
        self.allocated = 0
        if mode == "local":
            slots = min(limit // span, len(catalog))
            if not slots:
                raise ValueError("cannot fit any bank")
            self.cells = [None]*slots
            self.tag_bits = (self.period-1).bit_length() + self.address_bits
            self.allocated = span*slots
        elif mode == "frozen":
            if seed is not None or len(set(fixed)) != len(fixed):
                raise ValueError("bad static layout")
            self.cells = [None]*len(catalog)
            self.seeds = fixed
            self.tag_bits = 1
            for k in fixed:
                self.cells[k] = self.install(k)
                self.allocated += self.cells[k].device.ng
            self.space()
        if self.allocated > limit:
            raise ValueError("static capacity exceeded")

    def address(self, k):
        return self.indices[k] % len(self.cells)

    def transition(self, prev, key, offset, reverse=False):
        if prev is not None and self.address(prev.key) != self.address(key):
            raise ValueError("wrong bank")
        self.count("controller")
        return cycle(prev.tag() if prev else None, key, self.period, reverse)


def execute(tasks, catalog, cfg, limit=0, seed=None, fixed=None):
    machine = Shelf(catalog, tasks[0].method, cfg, limit, seed, fixed)
    trace, ready, output = [], [], []
    sites = 0
    for task in tasks:
        original = task.frame()
        bits = original.copy()
        for i, (key, args) in enumerate(task.operations()):
            if len(set(args)) != len(args):
                raise ValueError("two sockets attempted to use the same wire")
            x = tuple(bits[w] for w in args[:-1])
            y = args[-1]
            result, stamp, action = machine.request(key, x, bits[y], len(trace), False)
            bits[y] = result
            trace.append(action[1])
            if i == task.scratch:
                ready.append(stamp)
            sites = max(sites, sum(c.device.ng for c in machine.cells if c is not None))
        if bits[:-1] != original[:-1] or bits[-1] != task.wanted:
            raise ValueError("incorrect output or dirty scratch")
        output.append(bits[-1])
    cleanup = machine.finish(tasks)
    if sites > limit or machine.peak["gate_sites"] > limit + cfg["limits"]["temporary_gate_sites"]:
        raise ValueError("capacity exceeded")
    if len(ready) != len(tasks) or len(trace) != machine.stats["calls"]:
        raise ValueError("incomplete execution")
    stats = machine.stats
    structure = sum(machine.cost[k] for k in STRUCTURE)
    totals = {"work": machine.serial, "without_construction": machine.serial-structure,
              "depth": machine.depth, "first": ready[0], "last": ready[-1],
              "calls": len(trace), "hits": sum(trace), "activations": stats["builds"],
              "conflicts": stats["conflicts"], "cleanup": cleanup, "sites": sites,
              "peak": dict(machine.peak), "allocation": machine.allocated,
              "metadata_bits": machine.tag_bits*len(machine.cells),
              "static_addresses": len(catalog)*machine.address_bits,
              "job_scratch": max(t.scratch for t in tasks), "gate_intervals": stats["gate_intervals"],
              "diagnostics": stats["diagnostic_events"], "events": dict(machine.cost)}
    return totals, {"readable": ready, "outputs": output, "hits": trace}


def workload(tasks, catalog, cfg):
    cold, record = execute(tasks, catalog, cfg)
    frequency = Counter(k for task in tasks for k, _ in task.operations())
    details = {"cold": [cold, record]}
    for cap in cfg["limits"]["gate_budgets"]:
        expected, chosen = static_subset(frequency, catalog, cap, cold["work"])
        measured, evidence = execute(tasks, catalog, cfg, cap, fixed=chosen)
        if measured["work"] != expected or evidence["outputs"] != record["outputs"]:
            raise ValueError("static solution disagrees with execution")
        local = []
        for seed in cfg["limits"]["placements"]:
            outcome, sample = execute(tasks, catalog, cfg, cap, seed)
            if sample["outputs"] != record["outputs"] or outcome["diagnostics"] != cold["diagnostics"]:
                raise ValueError("the placement changed the job")
            local.append([outcome, sample])
        details[str(cap)] = {"local": local, "oracle": [chosen, measured, evidence]}
    return details

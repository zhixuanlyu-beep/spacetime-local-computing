"""Reversible two-bank retention and itemized work accounting.

Only a request key, that bank's finite label and an enable bit enter turn().
The cleanup sweep has the original command tape and no hit/eviction log.
"""
from collections import Counter
from dataclasses import dataclass
from random import Random

from .motifs import build_program, invoke
from .resident import Resident

STRUCTURE = ("description", "emit", "witnesses", "install", "connect",
             "validate", "disconnect", "retire")
DYNAMIC = ("local", "random")


def turn(tag, key, period, enabled=True, backward=False):
    """A cycle through vacancy and the requesting key's own age states."""
    if (type(period) is not int or period < 2 or type(key) is not int or key not in range(6)
            or enabled not in (0, 1) or type(backward) is not bool):
        raise ValueError("invalid local control")
    if tag is not None:
        occupant, age = tag
        if (type(occupant) is not int or occupant not in range(6) or occupant % 2 != key % 2
                or type(age) is not int or not 1 <= age < period):
            raise ValueError("foreign label")
        if occupant != key:
            return tag
    if not enabled:
        return tag
    age = 0 if tag is None else tag[1]
    after = (age + (-1 if backward else 1)) % period
    return (key, after) if after else None


@dataclass
class Cell:
    key: int
    device: Resident
    age: int = 1

    def tag(self):
        return self.key, self.age


class Service:
    """Serial request port. No execution result can be consulted by the admission rule."""
    def __init__(self, catalog, library, strategy, period, frozen, *, seed=None, commands=0):
        if strategy not in ("fresh", "description", "empty", "resident", "frozen", *DYNAMIC):
            raise ValueError("unknown retention policy")
        if (seed is not None) != (strategy == "random"):
            raise ValueError("unexpected entropy source")
        self.catalog = catalog
        self.library = library
        self.mode, self.period = strategy, period
        self.dynamic = strategy in DYNAMIC
        self.cost = Counter()
        self.stats = Counter()
        self.peak = Counter()
        self.serial = self.depth = 0
        rng = Random(seed) if seed is not None else None
        self.coins = tuple(rng.getrandbits(1) for _ in range(commands)) if rng else ()
        self.tag_bits = 2 + (period-1).bit_length() if self.dynamic or strategy == "empty" else 2
        self.cells = ([None]*len(catalog) if strategy == "resident"
                      else [] if strategy in ("fresh", "description") else [None, None])
        self.seeds = (tuple(range(len(catalog))) if strategy == "resident"
                      else tuple(frozen) if strategy == "frozen" else ())
        for k in self.seeds:
            slot = self.address(k)
            if self.cells[slot] is not None:
                raise ValueError("two startup graphs at one address")
            self.cells[slot] = self.install(k)
        self.space()

    def address(self, k):
        return k if self.mode == "resident" else k % 2

    def count(self, name, amount=1):
        self.cost[name] += amount
        self.serial += amount
        self.depth += amount

    def space(self, temp=None):
        live = [c for c in self.cells if c is not None]
        if temp is not None:
            live.append(temp)
        for key, n in (("graphs", len(live)), ("gate_sites", sum(c.device.ng for c in live)),
                       ("work_bits", sum(c.device.program.scratch for c in live)),
                       ("cursor_bits", sum(sum(t.bit_length() for t in c.device.ends) for c in live))):
            self.peak[key] = max(n, self.peak[key])

    def rent(self):
        for c in self.cells:
            if c is not None:
                self.count("retain")
                self.stats["gate_intervals"] += c.device.ng

    def install(self, k):
        recipe = self.catalog[k]
        program = recipe.program
        if self.mode == "fresh":
            program = build_program(recipe.masks, self.library)
            self.count("witnesses", len(program.witnesses))
            self.count("emit", len(program.gates))
        self.count("description")
        device = Resident(program, 1)
        self.count("install", device.ng)
        self.count("connect", sum(device.span))
        recipe.verify(device)
        self.count("validate", device.ng + program.width)
        self.stats["builds"] += 1
        return Cell(k, device)

    def retire(self, cell):
        self.count("disconnect", sum(cell.device.span))
        self.count("retire", cell.device.ng)
        self.stats["recycles"] += 1

    def transition(self, prev, key, offset, reverse=False):
        enabled = True
        if self.mode == "random":
            enabled = self.coins[offset]
            self.count("coin")
        self.count("controller")
        return turn(prev.tag() if prev else None, key, self.period, enabled, reverse)

    def update(self, key, tag, reusable=None):
        """Forward promotion takes the just-executed graph. Reverse may need a rebuild."""
        slot = self.address(key)
        old = self.cells[slot]
        if tag is None:
            if old is not None:
                self.retire(old)
            self.cells[slot] = None
        else:
            k, age = tag
            if old is None:
                old = reusable if reusable is not None else self.install(k)
                self.cells[slot] = old
            if old.key != k:
                raise ValueError("invalid admission or replacement")
            old.age = age
        if reusable is not None and self.cells[slot] is not reusable:
            self.retire(reusable)

    def request(self, key, inputs, target, index, fault):
        self.rent()
        before = self.serial
        old = None
        if self.cells:
            self.count("probe")
            old = self.cells[self.address(key)]
        hit = old is not None and old.key == key
        if old is not None and not hit:
            self.stats["conflicts"] += 1
        tag = self.transition(old, key, index) if self.dynamic else None
        current = old if hit else self.install(key)
        self.space(None if hit else current)
        self.count("binding")
        if fault:
            # A one-request port refusal. Never use a faulty attachment.
            self.stats["refusals"] += 1
            self.count("retry")
            if not hit:
                self.retire(current)
            current = self.install(key)
            self.space(current)
            self.count("binding")
            hit = False
        if current.key != key or self.catalog[key].program != current.device.program:
            raise ValueError("wrong port binding")
        self.stats["hits"] += int(hit)
        self.stats["calls"] += 1
        chip = current.device
        self.count("attach", chip.io)
        ready_start = self.serial
        value, audit = invoke(chip, inputs, target)
        ready = ready_start + audit["readout"][0]
        self.count("gates", chip.ng)
        self.count("lane_return", chip.program.width)
        self.depth += audit["depth"] - chip.ng - chip.program.width
        self.stats["diagnostic_events"] += chip.ng + chip.program.width
        self.stats["clean_returns"] += audit["clean_returns"]
        self.count("detach", chip.io)
        spare = None if hit else current
        if self.dynamic:
            self.update(key, tag, spare)
        elif spare is not None:
            self.retire(spare)
        return value, ready, [key, int(hit), int(fault), self.serial-before]

    def finish(self, jobs):
        before = self.serial
        if self.dynamic:
            pos = self.stats["calls"]
            for job in reversed(jobs):
                for key, _ in reversed(job.operations()):
                    self.rent()
                    pos -= 1
                    self.count("probe")
                    old = self.cells[self.address(key)]
                    self.update(key, self.transition(old, key, pos, True))
                    self.space()
            if pos:
                raise ValueError("incorrect inverse command scan")
        for key in self.seeds:
            slot = self.address(key)
            self.retire(self.cells[slot])
            self.cells[slot] = None
        if any(self.cells) or self.stats["builds"] != self.stats["recycles"]:
            raise ValueError("unreturned application storage")
        if self.serial != self.cost.total():
            raise ValueError("missing cost")
        return self.serial - before


def serve(jobs, catalog, library, strategy, period, frozen, seed=None, *, inject=False):
    if not jobs:
        raise ValueError("empty workflow")
    steps = sum(2*len(job.keys)-1 for job in jobs)
    machine = Service(catalog, library, strategy, period, frozen, seed=seed, commands=steps)
    trace, outputs, readouts = [], [], []
    for job in jobs:
        data = job.frame()
        for i, (key, (a, b, c, y)) in enumerate(job.operations()):
            j = machine.stats["calls"]
            data[y], ready, event = machine.request(
                key, (data[a], data[b], data[c]), data[y], j, inject and j % 17 == 2)
            trace.append(event)
            if i == job.scratch:
                readouts.append(ready)
        if data != job.frame()[:-1] + [job.expected(catalog)]:
            raise ValueError("incorrect output or dirty job workspace")
        outputs.append(data[-1])
    cleanup = machine.finish(jobs)
    stats = machine.stats
    if stats["calls"] != steps or len(readouts) != len(jobs):
        raise ValueError("incomplete stream")
    structure = sum(machine.cost[k] for k in STRUCTURE)
    metrics = {
        **{k: stats[k] for k in ("hits", "calls", "builds", "recycles", "refusals", "conflicts",
                                "diagnostic_events", "clean_returns", "gate_intervals")},
        "work": machine.serial, "depth": machine.depth, "first_ready": readouts[0],
        "last_ready": readouts[-1], "cleanup_work": cleanup, "residual_bits": 0,
        "controller_bits": machine.tag_bits * len(machine.cells),
        "entropy_bits": len(machine.coins), "command_bits": sum(2+3*len(t.keys) for t in jobs),
        "io_bits": sum(len(t.inputs)+1 for t in jobs), "job_scratch": max(t.scratch for t in jobs),
        "peak": dict(machine.peak), "events": dict(machine.cost),
        "no_build_price": machine.serial-structure,
        "extra_rent_per_site": machine.serial+stats["gate_intervals"],
    }
    return metrics, {"outputs": outputs, "ready": readouts, "calls": trace}

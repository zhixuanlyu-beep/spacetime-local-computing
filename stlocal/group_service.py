"""Fixed-set M36 service with all bundled outputs physically bound."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from random import Random

from .bundles import installation, verify_layout
from .deployment import Shelf
from .evidence import canonical, check
from .logic import bits_of
from .motifs import Recipe
from .resident import State


def catalog(programs):
    return tuple(Recipe(i, (), p, p.net().paths) for i, p in enumerate(programs))


@dataclass(frozen=True)
class Schedule:
    truth: int
    work: int
    forward: tuple
    checked: int

    def commands(self):
        return tuple((k, c, False) for k, c in self.forward)+tuple(
            (k, c, True) for k, c in reversed(self.forward[:-1]))

    def record(self):
        return {"truth": f"{self.truth:016x}", "parent": self.work, "checked": self.checked,
                "forward": [(k, b.sources, b.targets, b.role, b.macro) for k, b in self.forward]}


def bind(n, tasks, layouts, prefix=()):
    programs = {p: i for i, p in enumerate(prefix)}
    if len(programs) != len(prefix):
        raise ValueError("duplicate prefix layout")
    tape = []
    for (truth, blocks), layout in zip(tasks, layouts, strict=True):
        checked = verify_layout(n, blocks, layout.chunks, truth)
        forward = tuple((programs.setdefault(c.program, len(programs)), c) for c in layout.chunks)
        tape.append(Schedule(truth, len(blocks)-1, forward, checked))
    return tuple(programs), tape


class GroupShelf(Shelf):
    """M17 installer, capacity and retirement. Static programs, no admissions."""
    def traverse(self, key, chunk, frame, inverse):
        if self.dynamic or self.catalog[key].program != chunk.program:
            raise ValueError("incorrect frozen binding")
        p = chunk.program
        if p.inputs != len(chunk.sources) or p.output_count != len(chunk.targets):
            raise ValueError("binding arity")
        self.rent()
        cell = None
        if self.cells:
            self.count("probe")
            cell = self.cells[self.address(key)]
            if cell is not None and cell.key != key:
                raise ValueError("wrong resident key")
        hit = cell is not None
        if not hit:
            cell = self.install(key)
            self.space(cell)
        self.stats["hits"] += int(hit)
        self.stats["calls"] += 1
        self.count("binding")
        device = cell.device
        self.count("attach", device.io)
        ports = chunk.ports()
        if len(set(ports)) != len(ports) or any(v < 0 or v >= len(frame) for v in ports):
            raise ValueError("aliased parent socket")
        base = State((0,)*p.scratch + tuple(frame[w] for w in ports),
                     device.ends if inverse else (0,)*p.width)
        end, events, cert = device.run(base, "fifo", inverse)
        if end.data[:p.scratch+p.inputs] != base.data[:p.scratch+p.inputs]:
            raise ValueError("dirty invocation or modified source")
        # External diagnostic, never changes the returned values or the store.
        back, checked, _ = device.run(end, "lifo", not inverse)
        if back != base or len(checked) != len(events):
            raise ValueError("non-invertible call")
        for x, v in zip(chunk.targets, end.data[p.scratch+p.inputs:], strict=True):
            frame[x] = v
        ready = self.serial + (cert["readout"][0] if not inverse else len(events))
        self.count("gates", device.ng)
        self.count("lane_return", p.width)
        self.stats["diagnostics"] += len(checked)
        self.count("detach", device.io)
        if not hit:
            self.retire(cell)
        return hit, ready


def independent_bill(programs, counts, keep):
    """Reconstruct the complete invoice without installation or call functions."""
    events, loads = Counter(), Counter()
    calls = sum(counts.values())
    if keep:
        events.update(probe=calls, retain=calls*len(keep))
    for k, p in enumerate(programs):
        times = counts[k]
        times_loaded = 1 if k in keep else times
        if times_loaded:
            loads[k] += times_loaded
            links = p.width+sum(len(g.ports) for g in p.gates)
            size = len(p.gates)
            events.update(description=times_loaded, install=size*times_loaded,
                          connect=links*times_loaded, validate=(size+p.width)*times_loaded,
                          disconnect=links*times_loaded, retire=size*times_loaded)
        if times:
            sockets = p.inputs+p.output_count
            events.update(binding=times, attach=times*sockets, detach=times*sockets,
                          gates=len(p.gates)*times, lane_return=p.width*times)
    return dict(events), loads


def execute(method, programs, plans, limits, keep, capacity, prefix=False):
    keep = tuple(keep)
    sites = sum(len(programs[k].gates) for k in keep)
    if sites > capacity or len(plans) != limits["functions_per_half"]:
        raise ValueError("capacity or stream shape")
    cfg = {"methods": [method], "limits": {**limits, "cell_span": {method: limits["temporary_gate_sites"]}}}
    store = GroupShelf(catalog(programs), method, cfg, sites, fixed=keep)
    n = limits["width"]
    rng = Random(limits["prefix_bits_seed" if prefix else "test_bits_seed"])
    count = limits["prefix" if prefix else "test"]
    activity, roles, seen, hits = Counter(), Counter(), set(), []
    observed, expected, ready = [], [], []
    parent = 0
    schedules = [p.commands() for p in plans]
    for j in range(count):
        i = j % len(plans)
        job = plans[i]
        x, y = divmod(rng.getrandbits(n+1), 2)
        frame = list(bits_of(x, n))+[0]*job.work+[y]
        original = tuple(frame[:-1])
        parent += 2*job.work
        for key, block, inverse in schedules[i]:
            hit, stamp = store.traverse(key, block, frame, inverse)
            activity[key] += 1
            hits.append(int(hit))
            label = block.role if method.startswith(("groups/", "parts/")) else "whole"
            kind = label+("_cleanup" if inverse else "_forward")
            roles[kind+"_calls"] += 1
            if hit:
                roles[kind+"_hits"] += 1
                if not inverse:
                    seen.add((label, key, i))
            if not inverse and block.targets[-1] == len(frame)-1:
                ready.append(stamp)
        if tuple(frame[:-1]) != original or frame[-1] != (y ^ (job.truth >> x & 1)):
            raise ValueError("changed inputs, dirty workspace or wrong output")
        observed.append(frame[-1])
        expected.extend(int(k in keep) for k, _, _ in schedules[i])
    cleanup = store.finish(())
    bill, loads = independent_bill(programs, activity, keep)
    check(dict(store.cost), bill)
    check(hits, expected)
    check(store.serial, sum(bill.values()))
    check(store.stats["builds"], sum(loads.values()))
    check(store.stats["diagnostics"], bill["gates"]+bill["lane_return"])
    check(len(ready), count)
    check(store.allocated, sites)
    check(store.stats["gate_intervals"], len(hits)*sites)
    if store.peak["gate_sites"] > capacity+limits["temporary_gate_sites"]:
        raise ValueError("temporary gate-site limit")
    return {"events": bill, "service": store.serial, "parent": parent, "base": store.serial+parent,
            "roles": dict(roles), "sites": sites, "keep": keep, "peak": dict(store.peak),
            "gate_intervals": store.stats["gate_intervals"], "loads": sum(loads.values()),
            "diagnostics": store.stats["diagnostics"], "cleanup": cleanup,
            "preinstall_cycle": sum(installation(programs[k]) for k in keep),
            "used": {str(k): v for k, v in activity.items()}, "forward": sorted(seen),
            "calls": len(hits), "hits": sum(hits), "jobs": count,
            "metadata_bits": store.tag_bits*len(store.cells),
            "static_addresses": len(programs)*store.address_bits,
            "hit_digest": sha256(canonical(hits)).hexdigest(), "outputs": observed,
            "first_ready": ready[0], "last_ready": ready[-1]}

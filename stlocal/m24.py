"""Finite directed gray-graph feedback with both first packet paths still present."""
from collections import Counter, defaultdict
from dataclasses import asdict
from functools import lru_cache
import gzip
from hashlib import sha256

from .causal_clock import background, backward, forward
from .coherent import PHASE, apply, norm2
from .cut_memory import Window
from .cut_unitary import (BASIS, SOURCE, columns, diagnostics, fixed_reference, motion,
                          restore_overlap)
from .dilation import Boundary
from .edition import spec
from .evidence import canonical, check, parse, path_for
from .m23 import prelim, signed, tagged
from .quantum_graph import Images, Wide, compile_cut, sockets


class Library:
    """An optical block can be shared only after both actual shift maps agree."""
    def __init__(self):
        self.labels = {}
        self.reports = []
        self.measured = {}

    def identify(self, layouts):
        if layouts not in self.labels:
            self.labels[layouts] = len(self.labels)
            self.reports.append({"forward": asdict(layouts[0]), "reverse": asdict(layouts[1]),
                                 "quarters": {}})
        return self.labels[layouts]

    def certify(self, layouts, q):
        index = self.identify(layouts)
        if (index, q) not in self.measured:
            values = diagnostics(*layouts, q)
            self.measured[index, q] = values
            self.reports[index]["quarters"][str(q)] = values
        return self.measured[index, q]


@lru_cache(maxsize=128)
def output(layout, q):
    return apply(columns(layout, q), SOURCE)


def gold(start, circuit, link, q):
    """Exact old definite-port graph, fields and reverse. Never feeds the new path."""
    old, _ = forward(start, q, link, right_first=True)
    if backward(old, q, link, right_first=False) != start:
        raise ValueError("M18 inverse failed")
    f, s = old.first.field, old.second.field
    if f.denominator_squared*s.denominator_squared != 256:
        raise ValueError("M18 and M24 have different normalization")
    signal = old.first.port() if link else 0
    new = circuit.continuations[signal].travel.end
    prod = {(i, j, 0): complex(*u)*complex(*v) for i, u in enumerate(f.amplitudes)
            for j, v in enumerate(s.amplitudes) if complex(*u) and complex(*v)}
    if new != old.world or output(circuit.layouts(link)[0], q) != prod:
        raise ValueError("physical reduction to M18 failed")


def repeated(circuit, q):
    """Explicitly recompute the same amplitude for four scheduler choices."""
    base, _ = circuit.layouts(True)
    paths = (circuit.first, *circuit.continuations)
    if not all(p.travel.order != p.travel.alternate for p in paths):
        raise ValueError("duplicate-history test needs two different schedules")
    total = defaultdict(complex)
    for a in range(2):
        for b in range(2):
            shifts = [motion(sockets(p.travel.alternate if choice else p.travel.order))
                      for p, choice in zip(paths, (a, b, b), strict=True)]
            variant = type(base)(shifts[0], tuple(shifts[1:]), base.active)
            state = output(variant, q)
            if state != output(base, q):
                raise ValueError("same cut has different optical amplitudes")
            for key, z in state.items():
                total[key] += z
    return {"scheduler_pairs": 4, "once": norm2(output(base, q))/256, "added": norm2(total)/256}


def overlap(images, keys, layouts, q, label):
    """Form a uniform coherent input and read the physical graph and record indices.

    Reverse individual projected components via the independently checked image
    bijection. Norms of the unnormalized groups are kept throughout.
    """
    if not keys or len(set(keys)) != len(keys):
        raise ValueError("expected distinct input basis geometries")
    sizes = {idx: len(graph.ring.sites()) for graph, idx in images.graphs.items()}
    vector = {}
    for origin in keys:
        for (i, j, m), z in output(layouts[origin][0], q).items():
            graph, record = images.image(origin, i, True)
            key = graph, record, i, j, m
            if key in vector:
                raise ValueError("duplicated physical degree of freedom")
            vector[key] = z
    if norm2(vector) != len(keys)*256:
        raise ValueError("lost a coherent graph amplitude")
    groups = defaultdict(dict)
    for (g, r, i, j, m), z in vector.items():
        source = images.reverse[i >> 3][g, r]
        block = r if label == "record" else sizes[g]
        groups[block, source][i, j, m] = z
    scores, recovered = defaultdict(complex), defaultdict(lambda: defaultdict(complex))
    for (block, source), amplitudes in groups.items():
        back = apply(columns(layouts[source][1], q, False, True), amplitudes)
        scores[block] += restore_overlap(back, 0)
        for ket, z in back.items():
            recovered[source][ket] += z
    if (set(recovered) != set(keys)
            or any({k: v for k, v in part.items() if v} != {k: 16*z for k, z in SOURCE.items()}
                   for part in recovered.values())):
        raise ValueError("cross-graph interferometer did not return")
    den = (len(keys)*256)**2
    prob = [norm2({0: sum(z*(phase if b & 1 else 1) for b, z in scores.items())})/den
            for phase in PHASE]
    return {"input_graphs": len(keys), "physical_graphs": len({k[0] for k in vector}),
            "records": len({k[1] for k in vector}), "site_counts": sorted({sizes[k[0]] for k in vector}),
            "blocks": len(scores), "nonzero_amplitudes": len(vector),
            "phase_on_odd": prob, "dephased_return": norm2(scores)/den}


def primary(cfg, library):
    window = Window(cfg["k"])
    images, rows, representative, layouts = Images(), [], {}, {}
    by_particle = defaultdict(list)
    counts, local_sizes, extents = Counter(), set(), set()
    for cells in cfg["locals"]:
        bit = int(cells[2])
        seed = background(cfg["radius"], tuple(map(int, cells)), tuple(cfg["gray"]))
        for mask in range(cfg["source_subsets"]):
            start = prelim(seed, window, mask)
            circuit = compile_cut(start, window, guard=not mask)
            idx = images.insert(start, circuit)
            by_particle[bit].append(idx)
            layouts[idx] = circuit.layouts(True)
            paths = (circuit.first, *circuit.continuations)
            for path in paths:
                f = path.travel
                counts["walks"] += 1
                counts["audited_local_steps"] += len(f.order)
                counts["different_schedules"] += f.order != f.alternate
                counts["changed_gray_population"] += len(f.gray_sizes) > 1
                counts["black_flips"] += f.changed_arrows
                local_sizes.update(f.gray_sizes)
                extents.update(f.order)
            row = {"origin": idx, "carrier": bit, "mask": mask, "record": circuit.register,
                   "graph_ids": [g for g, _ in images.entries[idx]],
                   "paths": [path.report(not mask) for path in paths], "blocks": []}
            for link in cfg["link"]:
                pair = circuit.layouts(link)
                block = library.identify(pair)
                row["blocks"].append(block)
                for q in cfg["phase"]:
                    diagnostics_row = library.certify(pair, q)
                    if not mask:
                        representative[f"{bit}/{int(link)}/{q}"] = {
                            "block": block, "ports": diagnostics_row["first_port"],
                            "active": diagnostics_row["active"],
                            "echo": {k: v["return"] for k, v in diagnostics_row["echo"].items()}}
                    if q in (0, 2):
                        gold(start, circuit, link, q)
                        counts["m18_exact"] += 1
                    elif link:
                        check(diagnostics_row["first_port"], [.5, .5])
                        check(diagnostics_row["active"], [.5, .5])
                        counts["balanced_connected"] += 1
            if bit and not mask:
                wrong = repeated(circuit, 1)
            rows.append(row)
    census = images.check()
    record = overlap(images, by_particle[1], layouts, 2, "record")
    size = overlap(images, [group[0] for group in by_particle.values()], layouts, 2, "size")
    check(record["physical_graphs"], 1)
    check(record["records"], cfg["source_subsets"])
    check(record["dephased_return"], 1/cfg["source_subsets"])
    check(len(size["site_counts"]), 2)
    check(size["dephased_return"], .5)
    graphs = [asdict(world) for world in images.graphs]
    return ({**census, **dict(counts), "dimension_per_control": len(BASIS)*len(rows),
             "distinct_layouts": len(library.labels), "different_checked_operators": 2*len(library.measured),
             "gray_populations": sorted(local_sizes), "extent": [min(extents), max(extents)],
             "duplicate_history": wrong, "record_echo": record, "size_echo": size,
             "representatives": representative},
            {"rows": rows, "graphs": graphs})


def archived_failures():
    doc = parse(path_for("M23").read_bytes())
    name = "M23-cuts.json.gz"
    payload = gzip.decompress(path_for("M23").with_name(name).read_bytes())
    check(sha256(payload).hexdigest(), doc["raw_sha256"][name])
    data = parse(payload)
    for group in ("arbitrary", "scale"):
        chosen = [(index, row) for index, row in enumerate(data[group])
                  if not row["supplement"] and row["status"] == "two_ports"]
        check(len(chosen), doc["result"][group]["primary"]["outcomes"]["two_ports"])
        for index, row in chosen:
            yield group, index, row


def retry_input(group, sample):
    cells = (0, 0, sample["bit"], 0)
    if group == "arbitrary":
        w = Window(1, "full")
        return signed(background(20, cells, (0, 2, 2)), w, sample["signs"]), w
    if group == "scale":
        seed = background(sample["radius"], cells, tuple(sample["gray"]), sample["seam"])
        return tagged(seed), Window(sample["k"])
    raise ValueError("missing two-port input family")


def replays(library):
    rows, summaries, guarded = [], defaultdict(Counter), set()
    for group, index, sample in archived_failures():
        start, w = retry_input(group, sample)
        q = sample["phase"]
        tally = summaries[group]
        tally["attempts"] += 1
        row = {"group": group, "index": index, "phase": q, "trials": []}
        options = (w, Wide(1, "full")) if group == "arbitrary" else (w,)
        for step, aperture in enumerate(options):
            name = "retry" if step else "initial"
            run = {"bounds": [aperture.left, aperture.right], "bits": aperture.width}
            row["trials"].append(run)
            try:
                kind = (group, aperture.k, aperture.left)
                circuit = compile_cut(start, aperture, guard=kind not in guarded)
                guarded.add(kind)
            except Boundary as error:
                run.update({"status": "escape", "reason": str(error)})
                tally[name+"_escape"] += 1
                continue
            layouts = circuit.layouts(True)
            info = library.certify(layouts, q)
            check(info["first_port"], [.5, .5])
            check(info["active"], [.5, .5])
            tally[name+"_complete"] += 1
            tally["complete"] += 1
            run.update({"status": "complete", "block": library.identify(layouts),
                        "paths": [p.report() for p in (circuit.first, *circuit.continuations)],
                        "record": circuit.register,
                        "images": [sha256(canonical(asdict(p.travel.end))).hexdigest()
                                   for p in circuit.continuations]})
            break
        else:
            tally["unresolved"] += 1
        rows.append(row)
    return {g: dict(counts) for g, counts in summaries.items()}, rows


def artifacts():
    cfg = spec("M24")["primary"]
    check(cfg["probe_phase"], list(range(4)))
    library = Library()
    data, raw = primary(cfg, library)
    closure, attempts = replays(library)
    result = {"primary": data, "m13_column_comparisons": fixed_reference(), "incidents": closure,
              "distinct_optical_layouts": len(library.labels),
              "different_checked_operators": 2*len(library.measured),
              "gram_columns_per_direction": 2*len(library.measured)*len(BASIS)}
    return result, {"M24-images.json.gz": canonical(
        {"primary": raw, "incidents": attempts, "layouts": library.reports})}

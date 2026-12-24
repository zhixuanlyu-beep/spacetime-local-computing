"""Check observation-only solutions against complete graphs, then break the blind."""
from dataclasses import asdict
from hashlib import sha256

from .components import Builder, load_library
from .edition import spec
from .evidence import canonical, check, parse
from .logic import bit_rows
from .motifs import invoke, recipes
from .protocol import ROOT
from .resident import Resident
from .synthesis import Term, refine, scalar_domain, search


def manifest(role):
    path = ROOT / "experiments" / f"m15_{role}.json"
    data = path.read_bytes()
    if sha256(data).hexdigest() != spec("M15")["inputs"][role]:
        raise ValueError("different observation bank")
    return parse(data)


def fuse(term, catalog, library):
    builder = Builder(term.width, library)
    ports = list(range(term.width))
    for key, (a, b, c) in zip(term.keys, term.wiring(), strict=True):
        left, right = catalog[key].masks
        x = builder.add(f"binary_{left:02d}", ports[a], ports[b])
        y = builder.add(f"binary_{right:02d}", x, ports[c])
        ports.append(y)
    return builder.finish(ports[-1])


def physical(term, truth, catalog, library):
    program = fuse(term, catalog, library)
    if len(program.gates) != term.rank([len(r.program.gates) for r in catalog])[0]:
        raise ValueError("unexpected cost after fusion")
    device = Resident(program, 1)
    outputs, rows = [], []
    for j, x in enumerate(bit_rows(term.width)):
        for target in (0, 1):
            y, audit = invoke(device, x, target)
            check(y, target ^ ((truth >> j) & 1))
            outputs.append(y)
            rows.append([j, target, y, audit["readout"][0], audit["depth"]])
    return ({"inputs_with_targets": len(outputs), "gate_sites": device.ng,
             "scratch": program.scratch, "causal_depth": rows[0][-1],
             "first_read": rows[0][-2]}, rows)


def term_from(record):
    return Term(record["width"], record["shape"], tuple(record["keys"]), tuple(record["leaves"]))


def blind(observations, masks, counts):
    all_solutions, scans, alternate = {}, {}, {}
    for n in (5, 6, 7):
        tasks = {key: int(o["hex"], 16) for key, o in observations.items() if o["width"] == n}
        summary, solutions = search(n, tuple(tasks.values()), masks, counts)
        scans[str(n)] = summary
        for key, truth in tasks.items():
            all_solutions[key] = solutions[truth]
        if n == 5:
            domain = scalar_domain(masks, counts)
            check(len(domain), summary["candidates"])
            for key, target in tasks.items():
                full = [t for t, y in domain if y == target]
                entries = solutions[target]
                check(len(full), sum(k for _, k in entries))
                term, trace, checks, probes = refine(domain, target, masks)
                if term != next(iter(full), None) or term != (entries[0][0] if entries else None):
                    raise ValueError("independent search did not recover ranked optimum")
                alternate[key] = {"counterexamples": trace, "confirmation_probes": checks,
                                  "filter_probes": probes}
    check(sorted(all_solutions), sorted(observations))
    return all_solutions, scans, alternate


def unblind(items, observations):
    labels = manifest("sources")
    check(sorted(labels), sorted(items))
    lookup = {name: key for key, sources in labels.items() for name in sources}
    pairs = []
    for name, key in lookup.items():
        if not name.startswith("permuted/"):
            continue
        original, perm = name[len("permuted/"):].rsplit("/", 1)
        src = lookup[original]
        n = observations[src]["width"]
        truth = int(observations[src]["hex"], 16)
        if sorted(perm) != list(map(str, range(n))):
            raise ValueError("not a port permutation")
        changed = 0
        for j, x in enumerate(bit_rows(n)):
            y = int("".join(str(x[int(i)]) for i in perm), 2)
            changed |= ((truth >> y) & 1) << j
        check(changed, int(observations[key]["hex"], 16))
        for metric in ("matches", "min_fused", "segmented_gates"):
            check(items[src][metric], items[key][metric])
        pairs.append([src, key, perm])
    categories = {}
    for group in ("pair", "held", "new", "permuted", "predicate"):
        targets = sorted({key for name, key in lookup.items() if name.startswith(group+"/")})
        categories[group] = {"distinct": len(targets), "solved": sum(bool(items[k]["matches"])
                                                                  for k in targets)}
    return labels, categories, pairs


def artifacts():
    observations = manifest("observations")
    library = load_library()
    catalog = recipes(spec("M14"), library)
    masks = tuple(r.masks for r in catalog)
    counts = tuple(len(r.program.gates) for r in catalog)
    solutions, scans, extra = blind(observations, masks, counts)
    items, records = {}, {}
    for key, entries in solutions.items():
        choice = entries[0][0] if entries else None
        measurement, physical_rows = None, []
        if choice:
            truth = int(observations[key]["hex"], 16)
            measurement, physical_rows = physical(choice, truth, catalog, library)
        items[key] = {"width": observations[key]["width"], "matches": sum(c for _, c in entries),
                      "variants": len(entries), "selected": asdict(choice) if choice else None,
                      "min_fused": choice.rank(counts)[0] if choice else None,
                      "segmented_gates": choice.rank(counts)[1] if choice else None,
                      "physical": measurement}
        records[key] = {"representatives": [[asdict(t), n] for t, n in entries],
                        "execution": physical_rows}
    labels, groups, pairs = unblind(items, observations)
    result = {"distinct": len(items), "accepted": sum(bool(x["matches"]) for x in items.values()),
              "non_unique": sum(x["matches"] > 1 for x in items.values()),
              "candidates": sum(x["candidates"] for x in scans.values()), "by_width": scans,
              "groups": groups, "relabelings": len(pairs), "items": items,
              "executions": sum(len(x["execution"]) for x in records.values()),
              "failed": {key: labels[key] for key in items if not items[key]["matches"]},
              "refinement": {"targets": len(extra),
                             "max_counterexamples": max(len(t["counterexamples"]) for t in extra.values()),
                             "filter_probes": sum(t["filter_probes"] for t in extra.values()),
                             "confirmation_probes": sum(t["confirmation_probes"] for t in extra.values())}}
    return result, {"M15-terms.json.gz": canonical({"by_id": records, "refine": extra, "pairs": pairs})}

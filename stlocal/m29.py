"""Matched graph, amplitude and intervention evidence across M29 scales."""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product

from .edition import spec
from .evidence import canonical, check
from .scale import (CAP, COUNTER_BITS, GRAY_LIMIT, SETTINGS, chamber, continuation,
                    entrance, maps, optics, prepare)
from .scale_law import law, prediction


def digest(view):
    """Compact locator only. Actual comparisons keep the complete immutable chamber."""
    return sha256(repr(view).encode("ascii")).hexdigest()


def ordinary_ticks(events):
    return events.count(-2), events.count(1)


def relation(first, branch, k, prefix=()):
    one, two = prediction(k, first.end.active, branch.end.active, prefix)
    left, right = first.order, branch.order
    return {"sites": (Counter(left), Counter(right)) == (one, two),
            "totals": (len(left), len(right)) == (one.total(), two.total()),
            "sockets": all(ordinary_ticks(seq) == (counts[-2], counts[1])
                           for seq, counts in ((left, one), (right, two)))}


class Library:
    """Intern complete sequences or optical permutations only after physical runs."""
    def __init__(self):
        self.events = []
        self.labels = {}
        self.blocks = []
        self.transforms = {}

    def book(self, segment):
        key = segment.order, segment.alternate, segment.backward
        if key not in self.labels:
            self.labels[key] = len(self.events)
            counts = Counter(segment.order)
            self.events.append({"forward": segment.order, "alternate": segment.alternate,
                                "backward": segment.backward, "peak": max(counts.values()),
                                "extent": [min(counts), max(counts)],
                                "ticks": ordinary_ticks(segment.order)})
        return self.labels[key]

    def block(self, first, branches, setting):
        pair = maps(first, branches, setting)
        if pair not in self.transforms:
            direct, inverse = pair
            results = [optics(*pair, q) for q in range(4)]
            joint = [prob for prob, _ in results]
            active = [sum(n for j, n in enumerate(prob) if direct.active[j//2]) for prob in joint]
            self.transforms[pair] = len(self.blocks)
            self.blocks.append({"joint": joint, "second_active": active,
                                "forward": (direct.first, *direct.second),
                                "inverse": (inverse.first, *inverse.second),
                                "active": direct.active, "nonzero": [nnz for _, nnz in results]})
        return self.transforms[pair]


def tree(world, k, arm, lib, baseline, prefix=()):
    first = entrance(world, k, arm)
    branches = tuple(continuation(first, k, signal) for signal in (0, 1))
    sign = first.end.active
    paths = first, *branches
    observations = tuple(chamber(p.end, 8*k+1) for p in paths)
    correct = [relation(first, branch, k, prefix) for branch in branches]
    result = {"active": sign, "paths": [lib.book(p) for p in paths],
              "chambers": [digest(view) for view in observations],
              "comparisons": correct, "same_chamber": baseline.setdefault(sign, observations) == observations,
              "toggles": all(p.end.active == (sign ^ bool(i)) for i, p in enumerate(branches)),
              "exposure": (len(first.order)+sum(len(p.order) for p in branches)),
              "different_orders": sum(p.order != p.alternate for p in paths)}
    return result, first, branches


def status(exc):
    return {"type": type(exc).__name__, "reason": str(exc)}


def closed(t):
    return (t["same_chamber"] and t["toggles"] and
            all(all(row.values()) for row in t["comparisons"]))


def primary(config, lib):
    """Each full input is measured; only physically identical settings share a graph."""
    rows = []
    ks = config["known_k"] + config["held_k"]
    for k, m, gray in product(ks, config["center"], config["gray"]):
        baseline = {}
        for margin, seam, load in product(config["radii_above_8k"], config["reverse_seam"],
                                          config["remote_load"]):
            radius = 8*k+margin
            result = {"k": k, "m": m, "gray": gray, "radius": radius, "seam": seam, "load": load,
                      "graphs": {}, "settings": {}}
            rows.append(result)
            try:
                world = prepare(k, radius, m, tuple(gray), seam, load)
                seen = {}
                for setting in config["settings"]:
                    arm = setting != "cut_matter"
                    armed = bool(m & 1 and arm)
                    if armed not in seen:
                        item, first, branches = tree(world, k, arm, lib, baseline)
                        if item["active"] != armed:
                            raise ValueError("entrance response changed")
                        seen[armed] = first, branches
                        result["graphs"][str(int(armed))] = item
                    first, branches = seen[armed]
                    index = lib.block(first, branches, setting)
                    block = lib.blocks[index]
                    wrong = [q for q in config["quarter"] if block["joint"][q] != law(k, m, setting, q)]
                    result["settings"][setting] = {"graph": int(armed), "block": index, "wrong": wrong}
                result["ok"] = (all(closed(g) for g in result["graphs"].values())
                                and all(not s["wrong"] for s in result["settings"].values()))
            except ValueError as exc:
                result.update({"ok": False, "error": status(exc)})
    return rows


def paired(rows, lib):
    """Compare physical controls, using all four quarters for carrier contrasts."""
    groups = defaultdict(dict)
    for row in rows:
        key = row["k"], row["radius"], row["seam"], row["load"], tuple(row["gray"])
        groups[key][row["m"]] = row
    effects = {}
    for setting in SETTINGS:
        stats = Counter(dict.fromkeys(("q_pairs", "q_moved", "q_0_to_2_moved", "two_ports"), 0))
        contrast = {}
        for group in groups.values():
            values = {}
            for m, row in group.items():
                if setting not in row["settings"]:
                    continue
                entry = row["settings"][setting]
                block = lib.blocks[entry["block"]]
                flag = entry["graph"]
                values[m] = block, flag
                weights = block["second_active"]
                stats["two_ports"] += sum(0 < sum(v[:2]) < 4 for v in block["joint"])
                for q in (0, 1):
                    stats["q_pairs"] += 1
                    changed = weights[q] != weights[q+2]
                    stats["q_moved"] += changed
                    stats["q_0_to_2_moved"] += int(changed and q == 0)
            for i, j in ((0, 1), (1, 2), (1, 3)):
                if i not in values or j not in values:
                    continue
                a, u = values[i]
                b, v = values[j]
                counts = contrast.setdefault(f"{i}-{j}", Counter())
                counts["inputs"] += 1
                counts["arm_changed"] += u != v
                for q in range(4):
                    x, y = a["joint"][q], b["joint"][q]
                    counts["phases"] += 1
                    counts["first_changed"] += sum(x[:2]) != sum(y[:2])
                    counts["joint_changed"] += x != y
                    counts["second_active_changed"] += a["second_active"][q] != b["second_active"][q]
        effects[setting] = {**stats, "carrier": {key: dict(value) for key, value in contrast.items()}}
    return effects


def summarize(rows, lib):
    graphs = [g for row in rows for g in row["graphs"].values()]
    paths = [lib.events[i] for g in graphs for i in g["paths"]]
    settings = [entry for row in rows for entry in row["settings"].values()]
    return {"inputs": len(rows), "complete": sum(row["ok"] for row in rows),
            "failures": [j for j, row in enumerate(rows) if not row["ok"]],
            "trees": len(graphs), "segments": len(paths), "chambers_matched": sum(g["same_chamber"] for g in graphs),
            "different_orders": sum(g["different_orders"] for g in graphs),
            "branches": 2*len(graphs),
            "exact_sites": sum(c["sites"] for g in graphs for c in g["comparisons"]),
            "packets_max": max((len(p["forward"]) for p in paths), default=0),
            "site_max": max((p["peak"] for p in paths), default=0),
            "forward_events": sum(g["exposure"] for g in graphs),
            "optical_cases": len(settings)*4, "wrong_phases": sum(len(s["wrong"]) for s in settings),
            "comparisons": paired(rows, lib)}


def near(config, lib):
    rows = []
    for k, m, gray in product(config["k"], config["center"], config["gray"]):
        radius = 8*k+4
        base = prepare(k, radius, m, tuple(gray))
        baseline = {}
        original, first, paths = tree(base, k, True, lib, baseline)
        old_block = lib.block(first, paths, "connected")
        for prefix in config["preparations"]:
            item = {"k": k, "m": m, "gray": gray, "prefix": prefix,
                    "reference": original["paths"], "old_block": old_block}
            rows.append(item)
            try:
                world = prepare(k, radius, m, tuple(gray), prefix=prefix)
                result, initial, branches = tree(world, k, True, lib, baseline, prefix)
                index = lib.block(initial, branches, "connected")
                match = (initial.end == first.end and
                         all(left.end == right.end for left, right in zip(paths, branches, strict=True)))
                item.update({"tree": result, "block": index, "equal_graphs": match,
                             "ok": closed(result) and match and index == old_block})
            except ValueError as exc:
                item.update({"ok": False, "error": status(exc)})
    return rows


def stress(config, lib):
    """Never discard a short ring, even if the entrance or a dark port fails."""
    rows = []
    for k, m, gray, seam in product(config["k"], config["center"], config["gray"], config["seam"]):
        for radius in sorted({3, 4, 5, k+2, 2*k+1, 4*k+1, 6*k+1, 8*k, 8*k+1}):
            base = {"k": k, "radius": radius, "m": m, "gray": gray, "seam": seam}
            try:
                world = prepare(k, radius, m, tuple(gray), seam)
                first = entrance(world, k)
            except ValueError as exc:
                for signal in (0, 1):
                    rows.append({**base, "signal": signal, "status": "entrance", "error": status(exc)})
                continue
            for signal in (0, 1):
                row = {**base, "first": lib.book(first), "signal": signal}
                rows.append(row)
                try:
                    path = continuation(first, k, signal)
                    checks = relation(first, path, k)
                    row.update({"second": lib.book(path), "match": checks,
                                "status": "exact" if all(checks.values()) else "changed"})
                except ValueError as exc:
                    row.update({"status": "continuation", "error": status(exc)})
    return rows


def pressure_summary(rows):
    finished = [row for row in rows if "match" in row]
    safe = [row for row in rows if row["radius"] >= 8*row["k"]+1]
    return {"branches": len(rows), "outcomes": dict(Counter(r["status"] for r in rows)),
            "reasons": dict(Counter(row["error"]["reason"] for row in rows if "error" in row)),
            "closed": len(finished), "halo": len(safe),
            "halo_exact": sum(r["status"] == "exact" for r in safe),
            "matches": {k: sum(r["match"][k] for r in finished) for k in ("sites", "totals", "sockets")},
            "clock_only": sum(r["match"]["sockets"] and not r["match"]["sites"] for r in finished)}


def artifacts():
    config = spec("M29")
    d = config["domain"]
    check(d["settings"], SETTINGS)
    check(config["resources"], {"events_per_packet": CAP, "per_site_bits": COUNTER_BITS,
                                "gray_limit": GRAY_LIMIT, "local_orders": 2})
    lib = Library()
    major = primary(d, lib)
    local = near(config["near_control"], lib)
    limits = stress(config["pressure"], lib)
    held = [r for r in major if r["k"] in d["held_k"]]
    known = [r for r in major if r["k"] in d["known_k"]]
    scales = {}
    for k in (*d["known_k"], *d["held_k"]):
        rows = [r for r in major if r["k"] == k]
        summary = summarize(rows, lib)
        comparisons = summary.pop("comparisons")
        scales[str(k)] = {**summary, "connected": comparisons["connected"]}
    summary = {"held": summarize(held, lib), "known": summarize(known, lib), "scales": scales,
               "near": {"inputs": len(local), "passed": sum(r["ok"] for r in local)},
               "pressure": pressure_summary(limits), "event_sequences": len(lib.events),
               "optical_maps": len(lib.blocks)*4, "basis_per_map": 512,
               "counter_bits_at_max_radius": 2*COUNTER_BITS*(2*max(r["radius"] for r in major)+1)}
    raw = {"primary": major, "near": local, "pressure": limits,
           "trajectories": lib.events, "blocks": lib.blocks}
    return summary, {"M29-scales.json.gz": canonical(raw)}

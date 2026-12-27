"""Fifth-campaign synthesis. Reconstruct the reader from prior measurements."""
from bisect import bisect_right
from collections import Counter
import gzip
from hashlib import sha256

from .edition import spec
from .evidence import canonical, check, verify
from .lab_circuit import observers
from .m19 import archive, checkpoint
from .protocol import ROOT
from .ranking import candidates, ordering


def eighths(record, pairs):
    """The sampled p, g marginals and joint bins are exact on an eighth grid."""
    def unit(fraction):
        n, d = fraction
        if not 0 <= n <= d or d <= 0 or n*8 % d:
            raise ValueError("invalid eighth")
        return n*8//d

    check(len(record["values"]), pairs)
    result = []
    for u, chord, joint in record["values"]:
        bins = [unit(p) for p in joint]
        check([len(bins), sum(bins)], [4, 8])
        result.extend([unit(u), unit(chord), *bins])
    return result


def chamber(data, report, cfg):
    """Check coherent material marginals without averaging amplitudes or schedules."""
    size, pairs = cfg["geometry"], cfg["pairs"]
    lookup, traces, live, audited = {}, {}, {}, {}
    for field in ("histories", "coherent"):
        for key, entry in data[field].items():
            s, t, direction, suffix = key.split("/", 3)
            entrance = "/".join((s, t, direction))
            if field == "coherent":
                a, b = (eighths(data["histories"][f"{entrance}/{load}/k1/{suffix}"], pairs)
                        for load in ("first", "other"))
                actual = eighths(entry, pairs)
                check([2*x for x in actual], [x+y for x, y in zip(a, b, strict=True)])
                audited[key] = sha256(bytes(actual)).hexdigest()
                suffix = "coherent/k1/"+suffix
            if entrance == size:
                code = "".join(map(str, eighths(entry, pairs)))
                traces[suffix] = lookup.setdefault(code, len(lookup))
    check(len(audited), report["field"]["superpositions"])
    stats = Counter()
    for key, both in data["stream"].items():
        s, t, direction, control, load, q = key.split("/")
        geometry = "/".join((s, t, direction))
        suffix = f"{load}/k1/{q}/off/none"
        raw = eighths(data["histories"][geometry+"/"+suffix], pairs)
        check(len(both), 2)
        check(both[0]["returns"], both[1]["returns"])
        stats["different_work"] += int(both[0]["events"] != both[1]["events"])
        for entry in both:
            changes = sum(a != b for a, b in zip(entry["chords"], entry["chords"][1:]))
            check([x*8 for x in entry["drives"]], raw[::6])
            check([x*8 for x in entry["chords"]], raw[1::6])
            check([sum(entry["counts"]), changes], [entry["events"], entry["changes"]])
            stats.update(returns=pairs, events=entry["events"], runs=1, other_inverse=int(entry["other_inverse"]),
                         outside=int(entry["outside"]), changes=changes, changed=int(changes > 0))
        if geometry == size and control == "0":
            live[suffix] = [both[0]["changes"], *(e["events"] for e in both)]
    check(dict(stats), report["stream"])
    check([len(traces), len(live)], [648, 4])
    return {"paths": traces, "rows": list(lookup), "live": live, "pairs": pairs}, audited


def prefix(rows, services, seq):
    """Meter both probe orders. Remember the first candidate even if service fails."""
    spend, first = [0], {}
    for index, number in enumerate(seq, 1):
        item = rows[number-1]
        spend.append(spend[-1]+item[5][0]+item[6][0])
        truth = item[0]
        if truth is not None and truth not in first:
            ok = not services[str(number)]["failed"]
            first[truth] = [index, number, ok]
    return spend, first


def discovery(raw, report, cfg):
    series, audited = {}, {}
    cap = cfg["max"]
    for panel, data in raw.items():
        n, mode, engine = panel.split("/")
        if n != "4":
            continue
        trees = candidates(4, mode, engine)
        check(len(trees), len(data["rows"]))
        names = ["original"] if engine == "reversible" else cfg["orders"]
        for name in names:
            key = "/".join((mode, engine, name))
            plan = data["orders"][name]
            seq = ordering(trees, 4, mode, name)
            check(sha256(canonical(seq)).hexdigest(), plan["permutation"])
            spend, first = prefix(data["rows"], data["services"], seq)
            check({str(t): r[:2] for t, r in first.items()}, plan["first"])
            if name == "original":
                base = spend
            stop = max(cap, bisect_right(spend, base[cap])-1)
            series[key] = {"cost": spend[:stop+1],
                           "hits": [[t, *r] for t, r in first.items() if r[0] <= stop]}
            audited[key] = {}
            for kind in ("fixed", "work", "end"):
                points = {"all": plan["end"]} if kind == "end" else plan[kind]
                for cut, result in points.items():
                    count = len(seq) if kind == "end" else int(cut)
                    if kind == "work":
                        count = bisect_right(spend, base[count])-1
                    found = sorted(t for t, r in first.items() if r[0] <= count)
                    served = [t for t in found if first[t][2]]
                    probe = result["probe"]
                    check([count, spend[count], found, served],
                          [result["count"], probe["fifo"]+probe["lifo"], result["found"], result["served"]])
                    if kind == "end":
                        check([len(found), len(served)], report["panels"][panel]["exhausted"][name])
                    audited[key][kind+"/"+cut] = [count, spend[count], len(found), len(served)]
    check(len(series), 18)
    return {"series": series, "max": cap}, audited


def service_cost(row):
    check(sum(row["events"].values()), row["service"])
    check(row["service"]+row["parent"], row["base"])
    return row["base"]


def reuse(raw, report):
    rows, audited = {}, {}
    for family, data in raw.items():
        for regime, methods in data["sets"].items():
            results = report["cohorts"][family][regime]
            for cap, prices in results["budget"].items():
                for price, variants in prices.items():
                    for book, claims in variants.items():
                        name = "groups/"+book
                        prefix = data["prefix"][name]
                        group = methods[name]
                        choice = group["policies"][cap]["adaptive"]
                        run = group["runs"][choice["run"]]["service"]
                        hits = [run["roles"].get(t+"_forward_hits", 0) for t in ("bundle", "macro")]
                        check(hits, [claims["forward"], claims["macro"]])
                        for scope in ("ready", "paid"):
                            key = "/".join((family, regime, cap, price, book, scope))
                            fee = report["training"]+results["scan"] if scope == "paid" else 0
                            prices_by_method = {}
                            for method, schedules in methods.items():
                                initial = data["prefix"][method]
                                for label, use in schedules["policies"][cap].items():
                                    last = schedules["runs"][use["run"]]["service"]
                                    cost = service_cost(initial["service"])+service_cost(last)
                                    cost += int(price)*(initial["planner"]+use["planner"]+use["selector"])
                                    if method.endswith("/learned") or method == "shortest_plus":
                                        cost += fee
                                    prices_by_method[method, label] = cost
                            goal = prices_by_method[name, "adaptive"]
                            controls = [(v, m, k) for (m, k), v in prices_by_method.items()]
                            whole = min(t for t in controls if not t[1].startswith(("groups/", "parts/")))
                            parts = min(t for t in controls if t[1].startswith("parts/"))
                            other = [t for t in controls if t[1] == name
                                     and t[2] in ("ban_bundle", "adaptive_cold", "cold")]
                            if book == "learned":
                                other.extend(t for t in controls if t[1] == "groups/no_book")
                            best = min(whole, parts, *other)
                            ban = prices_by_method[name, "ban_bundle"]
                            bill = claims[scope]
                            passed = bool(hits[0] and goal < best[0])
                            check([goal, whole, parts, best, ban, passed], [bill["goal"], bill["whole"],
                                  bill["singles"], bill["cheapest"], bill["ban"], claims[scope+"_passes"]])
                            pieces = [prefix["service"]["base"], run["base"],
                                      int(price)*(prefix["planner"]+choice["planner"]+choice["selector"]),
                                      fee if book == "learned" else 0]
                            check(sum(pieces), goal)
                            rows[key] = [goal, whole[0], parts[0], ban, best[0], *hits,
                                         run["calls"], run["hits"], run["events"].get("retain", 0),
                                         *pieces, passed]
                            audited[key] = [whole, parts, best, len(controls), passed]
    check(len(rows), 216)
    return rows, audited


def registrations(cfg):
    for name, item in cfg["registrations"].items():
        data = (ROOT/"experiments"/name).read_bytes()
        if name.endswith(".gz"):
            data = gzip.decompress(data)
        check(sha256(data).hexdigest(), item["sha256"])


def artifacts():
    cfg = spec("M44")
    registrations(cfg)
    verify("M31")
    reports = {k: checkpoint(k, v) for k, v in cfg["checkpoints"].items()}
    chamber_book, marginal = chamber(archive("M43-chambers.json.gz"), reports["M43"], cfg["chamber"])
    reader, controls = observers(archive("M42-switches.json.gz"), reports["M42"], cfg["observer"])
    orders, stops = discovery(archive("M35-orders.json.gz"), reports["M35"], cfg["native"])
    costs, invoices = reuse(archive("M36-groups.json.gz"), reports["M36"])
    book = {"chamber": chamber_book, "circuit": reader, "native": orders, "reuse": costs}
    coverage = {"chamber": len(chamber_book["paths"]), "marginals": len(marginal)*chamber_book["pairs"],
                "observers": len(controls), "programs": len(reader["programs"]),
                "replays": 2*sum(map(len, controls.values())), "orders": len(stops), "bills": len(costs)}
    audit = {"coherent": marginal, "controls": controls, "prefix": stops, "invoices": invoices}
    result = {k: cfg[k] for k in ("checkpoints", "registrations", "supplements")}
    result.update(book=book, coverage=coverage)
    return result, {"M44-audit.json.gz": canonical(audit)}


def render(document):
    template = (ROOT/"stlocal/laboratory.template.html").read_bytes()
    token = b"@@DATA@@"
    if template.count(token) != 1:
        raise ValueError("reader requires a single data insertion")
    data = canonical(document["result"]["book"]).replace(b"<", b"\\u003c")
    return {ROOT/"docs/laboratory.html": template.replace(token, data)}

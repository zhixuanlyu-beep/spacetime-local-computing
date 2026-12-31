"""Check the offline M65 reader directly against the stored evidence. Stdlib only."""
from collections import Counter
import gzip
from hashlib import sha256
import json
from math import gcd
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def raw(file):
    data = (ROOT/file).read_bytes()
    return gzip.decompress(data) if file.endswith(".gz") else data


def load(file):
    return json.loads(raw(file))


def require(ok, where):
    if not ok:
        raise ValueError(f"eighth report disagreement: {where}")


def clocks(book, counts):
    streams = load("results/M59-streams.json.gz")["comparisons"]
    for key, sample in book["stream"].items():
        mode, bits = key.split("/")
        evidence = streams[mode][bits]
        require(sample["samples"] == evidence["inputs"], key)
        require(sample["rate"] == [9, evidence["quotas"][0]], key)
        for row, run in zip(sample["series"], evidence["runs"], strict=True):
            records = row["log"]
            require([entry[0] for entry in records[1:]] == run["path"], key)
            require(row["stops"] == [0]+[v[0] for v in run["read"]], key)
            for index, (site, _, a, b, qa, qb, p, f, c) in enumerate(records):
                require(qa.bit_count()+qb.bit_count()+p.bit_count() == 2, key)
                if index:
                    prev = records[index-1]
                    require((f, c) == (prev[-2]+int(site == 8), prev[-1]+int(site == 0)), key)
                    counts["events"] += 1
                if mode == "off":
                    require(a == b == -1, key)
            for i, (step, f, h, k, active, delay) in enumerate(run["read"], 1):
                frame = records[step]
                require(frame[-2:] == [f, i] and (f % 4, i % 4) == (h, k), key)
                require(frame[4] == delay and int(records[step-1][2] == 1) == active, key)
    for name, item in load("results/M60-common.json.gz").items():
        view = book["pulse"][name]
        normal = item["devices"]["normal"]
        require(view["sites"] == [a[1] for a in normal["program"]["actions"]], name)
        require(view["open"] == [arm["openings"] for arm in normal["arms"]], name)
        for j, lane in enumerate(view["moved"]):
            require(list(map(int, lane)) == normal["arms"][j]["signs"], name)
        for case, table in item["experiments"].items():
            for kind, row in table.items():
                what = "normal" if kind == "blind" else kind.removeprefix("blind_")
                p = view["response"][case][what][int(kind.startswith("blind"))]
                histogram = [0]*4
                for w, n in zip([p, 2-p], view["center"]["normal"], strict=True):
                    histogram[n % 4] += w
                require((p, histogram) == (row["left"], row["read"]), case)
                for side in (0, 1):
                    x, y = [a[side] for a in view["open"]]
                    expected = [p*(i in x)+(2-p)*(i in y) for i in range(1, 10)]
                    require(row["openings"][side] == expected, case)
                counts["pulses"] += 1


def records(book, counts):
    data = load("results/M61-observer.json.gz")["tables"]
    values = {(k, x["prefix"], x["hand"], x["source"], x["capacity"], x["position"]): x
              for k, group in data.items() for x in group}
    for trial in book["observer"]:
        key = tuple(trial[k] for k in ("group", "prefix", "hand", "phase", "r", "pos"))
        item = values.pop(key)
        require(item["layout"] == trial["layout"] and item["cost"] == trial["cost"], key)
        for j, (frame, joint) in enumerate(zip(trial["series"], item["joint"], strict=True)):
            require(joint == frame[-1] and frame[0] == item["fires"][j], key)
            require(frame[1:3] == [run["work"][j] for run in item["runs"]], key)
            for i, mask in enumerate((1 << trial["r"], 1)):
                if i and not trial["r"]:
                    require(frame[6] is None, key)
                    continue
                den, cells = joint
                a, b = [sum(row[k] for row in cells if row[0] & mask) for k in (1, 2)]
                div = gcd(a, b, den)
                require(frame[5+i] == [a//div, b//div, den//div], key)
            counts["writes"] += 1
    require(not values, "missing observer cases")


def services(book, counts):
    d = book["consumer"]
    forecast = load("experiments/m62_forecasts.json.gz")
    for engine, src in load("results/M62-demand.json.gz").items():
        for number, jobs in src["services"].items():
            pack = d["rows"][engine][number]
            original = forecast[engine][int(number)-1]
            require(original["truth"] == pack["table"], engine)
            for name, job in jobs.items():
                masks = original["forecast"][name]
                fees = [sum(x+y for _, _, x, y in trials) for trials in job["trials"]]
                require([job["bad"]]+[masks[p] for p in d["methods"]]+[fees] == pack["cells"][name], name)
                counts["rows"] += len(job["trials"])
    probe = d["witness"]
    require(probe["fifo"] == probe["lifo"] and probe["fifo"][2:] == [183, 0] and
            probe["supplement"]["measured_closed_cells"] == 8, "disconnected cells")


def switching(book, counts):
    cases = book["switching"]["cases"]
    source = load("results/M63-switching.json.gz")
    fees = {"initial", "final", "control", "tags_read", "tags_write", "history", "selector_io"}

    def bill(v):
        return [sum(v.values()), sum(x for k, x in v.items() if k in fees)]

    for group, trials in source.items():
        for tail, item in trials.items():
            key = group+"/"+tail
            view = cases[key]
            for rule, run in item["runs"].items():
                require(view["prices"][rule] == bill(run["bill"]), key)
                if rule in ("switch", "many", "wait"):
                    frames = [[x["mode"], x["hits"], *bill(x["bill"])] for x in run["windows"]]
                    require(view["windows"][rule] == frames, key)
                    counts["windows"] += len(frames)
            matrix = item["matrix"]
            start = 0
            paid = 0
            for stop, rule in view["plan"]:
                require(start < stop <= 20, key)
                paid += (3 if start else 0)+matrix[rule][start][stop-start-1]
                start = stop
            require(start == 20 and view["fits"] == item["fits"], key)
            cost = [0]*21
            for a in range(19, -1, -1):
                cost[a] = min(cost[b]+(3 if b < 20 else 0)+matrix[rule][a][b-a-1]
                              for rule in matrix for b in range(a+1, 21))
            require(paid == view["oracle"] == cost[0], key)
            counts["streams"] += 1


def forecasts(book, counts):
    view = book["decoder"]
    raw_data = load("results/M64-readout.json.gz")
    choices = load("experiments/m64_words.json.gz")["tasks"]
    fringe = load("benchmarks/M64-access.json.gz")["fringe"]
    require(view["programs"] == raw_data["programs"], "gate plans")
    for key, item in choices.items():
        snapshot = view["tasks"][key]
        require(snapshot["fringe"] == [x for x in fringe[key]["trials"] if x["offset"]], key)
        counts["fringes"] += len(snapshot["fringe"])
        for level, test in item["lessons"].items():
            data = snapshot["select"][level]
            require(test["certificate"]["access"] == data["access"], key)
            for run, row in test["runs"].items():
                require(data[run][:5] == [row[v] for v in ("answer", "certified", "preparations",
                                                            "permits", "probe_gates")], key)
                counts["choices"] += 1
    for name, scores in raw_data["scores"].items():
        for key, row in scores.items():
            r, k, m = key.split("/")
            pair = raw_data["source"][name][r+"/"+k]
            states = view["tasks"][f"{r}/{row['u']}/{m}"]
            require(states["next"] == row["next"], key)
            require(states["current"] == [s["reads"][int(m)-1]["p2"] for s in pair], key)
            for access, program in row["models"].items():
                sel = states["select"][access]
                require(program["correct"] == sel["exact"][1], key)
                if name != "train" and access == "local" and program["correct"]:
                    counts["delivered"] += 1


def audit():
    cfg = load("experiments/m65.json")
    checks = Counter()
    for filename, ref in cfg["inventory"].items():
        require(sha256(raw(filename)).hexdigest() == ref["sha256"], filename)
        checks["frozen"] += 1
    doc = load("results/M65.json")
    data = raw("results/M65-relay.json.gz")
    require(sha256(data).hexdigest() == doc["raw_sha256"]["M65-relay.json.gz"], "raw")
    unit = json.loads(data)
    text = raw(cfg["reader"]["path"]).decode("utf-8")
    head = '<script type="application/json" id="kit">'
    require(text.count(head) == 1, "one evidence block")
    book = json.loads(text.split(head)[1].split("</script>")[0])
    require(book == unit["book"] and cfg["reader"]["starter"] == book["start"], "embedded evidence")
    for operation in (clocks, records, services, switching, forecasts):
        operation(book, checks)
    return dict(checks)


if __name__ == "__main__":
    print("M65 independent archive OK", audit())

"""Cross-check M28 with M23 preparations, elementary masks and traffic counts.

Standard library only, without the rail interpreter or a rank codec. Verifies
the experimental accounts, not the 3-D port rules or the optical amplitudes.
"""
from collections import Counter
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAIR = [-4, -6, -8, -10, -12, -14, -16, 3, 5, 7]
FULL = [*range(-16, -2), *range(2, 8)]


def equal(x, y):
    if x != y:
        raise ValueError(f"M28 discrepancy: {str(x)[:100]} != {str(y)[:100]}")


def load(stage, key):
    summary = json.loads((ROOT/"results"/f"M{stage}.json").read_bytes())
    filename = f"M{stage}-{key}.json.gz"
    data = gzip.decompress((ROOT/"results"/filename).read_bytes())
    equal(sha256(data).hexdigest(), summary["raw_sha256"][filename])
    return summary["result"], json.loads(data)


def entries(mode, original):
    if mode == "fixed":
        yield 0, 0, 0, Counter()
    elif mode == "paired":
        for index in range(1024):
            word = index ^ 896
            equal(word, original["collisions"][index]["code"])
            yield index, word, word, Counter(x for j, x in enumerate(PAIR) if index >> j & 1)
    else:
        prefixes = original["prefixes"]
        for li, (low, lhs) in enumerate(prefixes["left"]):
            for ri, (high, rhs) in enumerate(prefixes["right"]):
                index = 14*li+ri
                word = low+16384*high
                yield index, word, index if mode == "ranked" else word, Counter(lhs+rhs)


def inspect(route, report, sites, width, first, second):
    pc_width = len(route).bit_length()
    equal(pc_width, report["pc_width"])
    ops = Counter()
    position = 0
    selected = []
    seen = {"first": Counter(), "second": Counter()}
    for pc, (x, op, arg) in enumerate(route):
        equal(x, position)
        if not -16 <= x <= 7 or not 0 <= arg < 32:
            raise ValueError("invalid tape range")
        ops[op] += 1
        position += (op == "east") - (op == "west")
        if op in seen:
            seen[op][x] += 1
            equal(arg, seen["first"][x]+seen["second"][x])
        elif op == "sense":
            selected.append(x)
        elif op in ("swap", "copy", "rank", "expand", "arm", "mix1", "mix2", "phase", "switch"):
            equal(x, 0)
        elif op == "offset":
            if x not in sites:
                raise ValueError("unauthorized peripheral")
        elif op not in ("west", "east", "carry"):
            raise ValueError("unknown operation")
        if op == "arm":
            equal(pc, report["ready_for_graph"])
        if pc+1 == report["record_ready"]:
            equal(ops["sense"], len(sites))
            equal(ops["swap"], len(sites))
            equal(ops["rank"], int(width == 15))
            equal(position, 0)
    equal([position, selected, seen["first"], seen["second"]], [0, sites, first, second])
    hops = ops["west"]+ops["east"]
    equal([dict(ops), len(route), hops], [report["ops"], report["actions"], report["hops"]])
    lanes = {0: 0, 10: 1, 15: 5, 20: 5}[width]
    equal(hops, 176+6*sum(map(abs, sites)))
    equal(report["routed_data_slots"], hops*lanes)
    equal(report["routed_control_slots"], hops*(1+pc_width))
    equal(report["retained"], width)
    equal(report["compact_program_bits"], 14*len(route))
    equal(report["local_dispatch_bits"], 2*len(route)*(pc_width+9))
    equal(report["codec_flat_rom_bits"], 16384000*int(width == 15))
    equal(report["mutable_layout"], 24*(2+pc_width+lanes)+width+{0: 0, 10: 10, 20: 80, 15: 100}[width])


def check(mode, original, item, raw):
    sites = {"paired": PAIR, "fixed": []}.get(mode, FULL)
    width = {"paired": 10, "fixed": 0, "raw": 20, "ranked": 15}[mode]
    first, second = map(Counter, original["witness"]["examples"][0]["events"])
    for route, info in zip(raw["programs"], item["routes"], strict=True):
        inspect(route, info, sites, width, first, second)
    if raw["programs"][0] == raw["programs"][1]:
        raise ValueError("the two routes are identical")
    codes, words, fires, traffic, alt = [], [], 0, 0, 0
    for entry, row in zip(entries(mode, original), raw["rows"], strict=True):
        i, word, code, offsets = entry
        codes.append(code)
        words.append(word)
        equal([row["origin"], row["code"], row["prefix"], row["peak"]],
              [i, code, offsets.total(), max(offsets.values(), default=0)])
        # Prefix slots consume earliest occurrences, including in packet two.
        removed = sum((first & offsets).values())
        counts = [first.total()-removed, second.total()-offsets.total()+removed]
        ones = sum(5*abs(x) for j, x in enumerate(sites) if word >> j & 1)
        if sites == FULL:
            ones += 4*sum(offsets[x+(1 if x < 0 else -1)].bit_count() for x in sites)
        expected = {"fired": counts, "data_ones": [ones]*2, "marks": [code & 1, 0, code, 0],
                    "hops": [r["hops"] for r in item["routes"]]}
        equal(row["ab"], expected)
        retry = sites != FULL or i % 257 == 0 or i == 20019
        equal("ba" in row, retry)
        if retry:
            equal(row["ba"], expected)
            alt += 1
        fires += sum(counts)
        traffic += ones
    n = len(codes)
    equal({len(set(codes)), n}, {item["inputs"]})
    equal([n, alt, [], True, fires, [traffic, traffic]],
          [item[k] for k in ("restored", "alternative", "failures",
                              "operational", "firings", "data_ones")])
    for view in item["views"]["sensors"]:
        mask = sum(1 << j for j, x in enumerate(sites) if abs(x) <= view["radius"])
        bins = Counter(w & mask for w in words)
        largest = max(bins.values())
        equal([len(bins), largest, (largest-1).bit_length()],
              [view[k] for k in ("classes", "largest", "bits")])
        if largest > 1:
            a, b = view["witness"]
            equal((words[a] ^ words[b]) & mask, 0)
            equal(bins[words[a] & mask], largest)
            if codes[a] == codes[b]:
                raise ValueError("false witness")
    for name, data in item["environment"].items():
        mask = {"bit": 1, "all": (1 << width)-1}.get(name, 0)
        bins = Counter(code & mask for code in codes)
        equal(len(bins), data["classes"])
        equal(Fraction(sum(bins[code & mask] for code in codes), n*n), Fraction(*data["echo"]))
    print(f"{mode}: {n} records, {alt} alternative, {fires} firings, {traffic} payload ones")


def main():
    _, original = load(23, "cuts")
    report, raw = load(28, "observer")
    for mode in ("fixed", "paired", "raw", "ranked"):
        check(mode, original, report[mode], raw[mode])


if __name__ == "__main__":
    main()

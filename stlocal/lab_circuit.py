"""M44. Pack M42 gates for the offline reader and cross-check a small replay suite."""
from base64 import b64decode, b64encode
from collections import Counter
from fractions import Fraction

from .active_batch import sensor
from .evidence import check
from .mode_batch import targets


def encode_word(program):
    """Three octets per gate. Wire 255 denotes a missing second control."""
    packed = bytearray()
    for label, *wires in program["word"]:
        if (label not in ("CX", "CCX") or len(wires) != len(label)
                or len(set(wires)) != len(wires)
                or not all(0 <= x < program["width"] < 255 for x in wires)):
            raise ValueError("invalid observer gate")
        packed.extend([wires[0], 255 if label == "CX" else wires[1], wires[-1]])
    return b64encode(packed).decode("ascii")


def moves(circuit):
    raw = b64decode(circuit, validate=True)
    return tuple(zip(raw[::3], raw[1::3], raw[2::3], strict=True))


def apply(bits, word):
    for a, b, z in word:
        if bits[a] and (b == 255 or bits[b]):
            bits[z] ^= 1


def specification(record, program):
    basis, hardware = record["basis"], record["hardware"]
    rank = basis["rank"]
    den = record["output_den"]
    count = basis["bins"]*den.bit_length()
    check([record["rank"], len(basis["initial"]), len(basis["rows"]), hardware["state"]],
          [rank, rank, rank, 2*rank])
    check([hardware["status"], hardware["wires"], hardware["temporary"], hardware["accumulator"],
           hardware["gates"], sum(hardware["breakdown"].values())],
          ["compiled", program["width"], program["scratch"], count, *[len(program["word"])]*2])
    check(program["width"], 1+program["scratch"]+2*rank+count)
    units = [None]*rank
    for block in basis["blocks"]:
        check(block["bits"], 1)
        for i in block["indices"]:
            if not 0 <= i < rank or units[i] is not None:
                raise ValueError("bad orbit partition")
            units[i] = block["unit"]
    if None in units:
        raise ValueError("incomplete partition")
    signed = []
    for unit, val in zip(units, basis["initial"], strict=True):
        scale = Fraction(*unit)
        if scale <= 0 or Fraction(*val) not in (0, scale, -scale):
            raise ValueError("amplitude does not fit a single signed pair")
        signed.append(int(Fraction(*val)/scale))

    def price(p):
        return [p["gates"], p["wires"]]

    rivals = {k: price(v) for k, v in record["earlier"].items() if k != "linear"}
    rivals["linear"] = price(record["previous"])
    return {"program": hardware["graph"], "den": den, "bins": basis["bins"],
            "scratch": program["scratch"], "bits": program["width"], "state": signed,
            "parts": hardware["breakdown"], "minimal": record["minimal"], "units": units,
            "prices": rivals, "oversize": record["previous"]["status"] == "budget"}


def probabilities(counts, view, den):
    a, b, c, d = counts
    weights = {"g": [a+b, c+d], "p": [a+c, b+d], "joint": [a, b, c, d]}[view]
    total = sum(weights)
    if total <= 0 or any(value < 0 or value*den % total for value in weights):
        raise ValueError("reading is off the public grid")
    return [value*den//total for value in weights]


def packet(desc, signed, output, mask):
    bits = [0]*desc["scratch"]
    for value in signed:
        bits.extend((int(value > 0), int(value < 0)))
    width = desc["den"].bit_length()
    bits.extend((n >> j & 1) ^ mask for n in output for j in range(width))
    check(len(bits), desc["bits"]-1)
    return bits


def replay(key, desc, circuit, action, readings, word, mask):
    """Validate the actual public XOR, every rail and each inverse prefix."""
    view = key.rsplit("/", 1)[1]

    def observe(prefix):
        return probabilities(readings(prefix), view, desc["den"])

    outputs = [observe("")]
    check(outputs[0], [desc["den"]]+[0]*(desc["bins"]-1))
    signed = desc["state"]
    first = packet(desc, signed, outputs[0], mask)
    state = first
    reference = [first]
    for pos, ch in enumerate(word, 1):
        drive = int(ch)
        data = [drive, *state]
        apply(data, circuit)
        signed = [s*signed[j] for j, s in action[drive]]
        outputs.append(observe(word[:pos]))
        reference.append(packet(desc, signed, outputs[-1], mask))
        check(data, [drive, *reference[-1]])
        state = data[1:]
    # Reference packets only grade the inverse. No saved packet is fed back.
    for i in range(len(word)-1, -1, -1):
        drive = int(word[i])
        data = [drive, *state]
        apply(data, reversed(circuit))
        check(data, [drive, *reference[i]])
        state = data[1:]
    check(state, first)
    return outputs


def observers(raw, report, cfg):
    programs = {k: encode_word(v) for k, v in raw["programs"].items()}
    cases, tests, totals = {}, {}, Counter()
    for name, pair in targets():
        readings, clear = sensor(pair)
        for view in ("p", "g", "joint"):
            key = name+"/"+view
            row = raw["cases"][key]
            code = row["hardware"]["graph"]
            desc = specification(row, raw["programs"][code])
            cases[key] = desc
            totals.update(desc["parts"])
            circuit = moves(programs[code])
            tests[key] = {}
            for word in cfg["controls"]:
                if len(word) > cfg["max_word"] or set(word)-set("01"):
                    raise ValueError("invalid control sequence")
                readings_by_mask = [replay(key, desc, circuit, row["basis"]["moves"],
                                           readings, word, mask) for mask in (0, 1)]
                check(*readings_by_mask)
                tests[key][word] = readings_by_mask[0]
        clear()
    check(sorted(cases), sorted(raw["cases"]))
    check(sorted({v["program"] for v in cases.values()}), sorted(programs))
    check(dict(totals), report["groups"]["all"]["breakdown"])
    check([len(cases), len(programs)], [36, 23])
    return {"cases": cases, "programs": programs, "limit": cfg["max_word"]}, tests

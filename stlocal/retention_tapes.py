"""M71. Paired independent calibration tapes and a charged reversible tap."""
from fractions import Fraction
import gzip
from hashlib import sha256
from random import Random

from .edition import spec
from .evidence import canonical, check, parse
from .logic import bits_of
from .protocol import ROOT
from .scope_service import connect
from .sign_material import Form, ordered


def source(cfg):
    raw = gzip.decompress((ROOT/"results/M70-signs.json.gz").read_bytes())
    check(sha256(raw).hexdigest(), cfg["primary"])
    return parse(raw)


def select(data, cohort):
    bank = {}
    for name, row in data["instruments"].items():
        if row["stage"] != cohort:
            continue
        options = row["calibration"]["masks"]
        if not options and row["device"]["unrestricted_conflict"] is not None:
            continue
        i = options[0].bit_count()-1 if options else 4
        marker = tuple(map(int, name.split("/")))
        if i not in bank or marker < bank[i]:
            bank[i] = marker
    return ["/".join(map(str, bank[i])) for i in range(5)]


def preparation(n, price):
    a, b, c = (price[k] for k in ("preparation", "delivery", "adapter"))
    return (a["rail_swaps"]+a["couplings"]+a["mixers"]+8*n+
            b["carrier_hops"]+b["load_and_park"]+b["pointer_swaps"]+b["signals"]+
            c["CZ"]+c["H"]+c["increment_gates"]+c["fold_CX"])


def installation(g, w, ports):
    return 1+3*g+3*w+2*ports


def terms(data, name):
    item = data["instruments"][name]
    profile = data["groups"][item["group"]]
    report = profile["controllers"]["reversible"]["primary"]["fit_typed"]
    bills = report["bill"]
    readings = profile["pairs"]
    n = int(name.split("/")[0])
    prep = preparation(n, item["price"])
    price = bills["fit_probes"]+bills["transcript_tests"]
    choice = report["accepted"]
    parity, g, live, mount = None, 0, 0, 0
    if choice is not None:
        form = ordered(spec("M70"))[choice]
        parity = form.m
        check([parity, form.slot], [profile["fits"][0], "typed"])
        k = parity.bit_count()
        g = k+1
        mount = installation(g, 6, 2*g)
        # Solo, right and chain. The tap is installed for verification last
        # and stays available through the live job.
        price += installation(k, 5, 2*k)+installation(g, 6, 2*g+1)+mount
        price += bills["solo_work"]+bills["service_forward"]+bills["service_reverse"]
        live = prep+1+2*(g+6)
    expected = price+(prep+5)*sum(Fraction(len(readings), i) for i in range(1, len(readings)+1))
    return {"instrument": name, "pairs": readings, "parity": parity, "g": g, "P": mount,
            "R": prep, "fixed": price, "live": live, "expected": [expected.numerator,
                                                                   expected.denominator]}


def check_tap(machine, sample):
    x, t = divmod(sample, 2)
    start = machine.load((bits_of(x, 4),))
    end, fw, _ = machine.run(start, "fifo")
    if machine.outputs(end) != ((t, t),):
        raise ArithmeticError("unqualified phase control")
    # The intervening CZ acts diagonally with (-1)^(source*t).
    recovered, undo, _ = machine.run(end, "lifo", True)
    if recovered != start:
        raise ArithmeticError("tap not restored")
    return len(fw)+len(undo)


def tapes(cohort, index, task):
    rng = Random(710000+100*cohort+index)
    alphabet = task["pairs"]
    program = (None if task["parity"] is None else
               connect(Form(task["parity"], "typed").program(), "tap"))
    visits = []
    for _ in range(20):
        seen, transcript = set(), []
        while len(seen) < len(alphabet):
            w = rng.choice(alphabet)
            seen.add(w)
            transcript.append(w)
        sample = None
        if program is not None:
            sample = rng.choice(alphabet)
            check(check_tap(program, sample)+task["R"]+1, task["live"])
        price = task["fixed"]+(task["R"]+5)*len(transcript)
        visits.append({"shots": transcript, "sample": sample, "C": price})
    return visits


def rounds(rng, repeat, run):
    result = []
    for _ in range(repeat):
        row = list(range(5))
        rng.shuffle(row)
        for i in row:
            result.extend([i]*run)
    return result


def requests(cfg, c):
    prefix = rounds(Random(710100+c), 4, 1)
    records = {}
    for i, name in enumerate(cfg["streams"]):
        r = Random(710200+10*c+i)
        if name == "round":
            suffix = rounds(r, 16, 1)
        elif name == "burst":
            suffix = rounds(r, 2, 8)
        elif name == "permuted":
            suffix = list(range(5))*16
            r.shuffle(suffix)
        elif name == "mixed":
            suffix = (rounds(r, 1, 4)+rounds(r, 4, 1)+rounds(r, 1, 4)+rounds(r, 4, 1))
        else:
            raise ValueError("unknown stream")
        records[name] = prefix+suffix
        check(sorted(records[name]), sorted(list(range(5))*20))
    return records


def generate(cfg):
    data = source(cfg)
    result = {}
    for c, cohort in enumerate(("prior", "new")):
        goods = [terms(data, name) for name in select(data, cohort)]
        check([x["g"] for x in goods], [2, 3, 4, 5, 0])
        visits = [tapes(c, i, task) for i, task in enumerate(goods)]
        result[cohort] = {"tasks": goods, "visits": visits, "orders": requests(cfg, c)}
    return result


SEAL = "f68a0930f24ed6a56ccbee1cfc0dfab6877aa677f3e9fba1079172f0536e9108"


def sealed(cfg):
    raw = gzip.decompress((ROOT/"experiments/m71_tapes.json.gz").read_bytes())
    check(sha256(raw).hexdigest(), SEAL)
    recorded = generate(cfg)
    if raw != canonical(recorded):
        raise ArithmeticError("changed calibration or request tape")
    return recorded

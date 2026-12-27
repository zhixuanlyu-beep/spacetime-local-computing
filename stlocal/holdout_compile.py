"""Frozen M48 lowerers. No measurements, optical settings or reference tables."""
from dataclasses import replace
from fractions import Fraction
from hashlib import sha256

import numpy as np

from .evidence import canonical
from .rail_compile import check_deposit
from .rail_recode import variants
from .signed_basis import Bound, Q, closure, discover, encoding, orbits, split, walsh
from .signed_checks import validate
from .signed_circuit import compile_graph
from .signed_support import Bound as ReadoutBound

METHODS = ("unsplit", "split", "recoded")


def unsplit(model, limits):
    actions = tuple(Q.from_forms(matrix) for matrix in model["moves"])
    bins = len(model["output"])
    pieces = split(Q(walsh(bins)) @ Q.from_forms(model["output"]), (), limits["pieces"])
    rows, moves, recovery = closure(pieces, actions, limits["orbit"])
    initial = np.array(model["initial"], dtype=object)
    values = [Fraction(row.a @ initial, row.d*model["scale"]) for row in rows]
    return {"rank": len(initial), "bins": bins, "moves": moves,
            "initial": [(v.numerator, v.denominator) for v in values],
            "blocks": encoding(values, orbits(moves)), "rows": [q.form() for q in rows],
            "pieces": recovery}


def digest(graph):
    p = graph.program
    return sha256(canonical([p.width, p.scratch, [g.as_list() for g in p.gates]])).hexdigest()


def lower(trial, denominator, limits, support_limits, roles):
    """Return public guesses and the corresponding ephemeral graph objects."""
    if "limit" in trial or trial["training_errors"]:
        return {name: {"status": "no_fit"} for name in METHODS}, {}
    model = trial["model"]
    if max(model["scale"], denominator).bit_length() > limits["numerator_bits"]:
        return {name: {"status": "precision", "scale": model["scale"]} for name in METHODS}, {}
    records, ready = {}, {}
    for name, builder in (("unsplit", unsplit), ("split", discover)):
        kinds = ("unsplit",) if name == "unsplit" else ("split", "recoded")
        try:
            basis = builder(model, limits)
        except Bound as stop:
            for key in kinds:
                records[key] = {"status": str(stop)}
            continue
        validate(model, basis)
        width = max(x["bits"] for x in basis["blocks"])
        certificate = {"basis": sha256(canonical(basis)).hexdigest(),
                       "rows": len(basis["rows"]), "bits": width, "pieces": len(basis["pieces"])}
        for key in kinds:
            if width > limits["numerator_bits"]:
                records[key] = {**certificate, "status": "numerators"}
                continue
            if key == "recoded":
                try:
                    option = variants(basis, denominator, "reachable", support_limits, roles)["same"]
                except ReadoutBound as stop:
                    records[key] = {**certificate, "status": str(stop)}
                    continue
                check_deposit(option, option.outer())
                device = replace(option.graph, scale=model["scale"])
            else:
                device = compile_graph(basis, model["scale"], denominator, roles)
            stats = dict(certificate, wires=device.program.width, gates=len(device.program.gates))
            if stats["gates"] > limits["events"] or stats["wires"] > limits["wires"]:
                records[key] = {**stats, "status": "budget"}
                continue
            records[key] = dict(stats, graph=digest(device), status="lowered")
            ready[key] = (device, basis)
    return records, ready

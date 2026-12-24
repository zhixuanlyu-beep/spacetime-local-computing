"""A path qubit, a four-level clock and one environment qubit.

Amplitudes are never summed over scheduling permutations. The graph itself is
a shared classical control and does not obtain a copy of the occupied path.
"""
from itertools import combinations
import math

import numpy as np

from .protocol import protocol

SHAPE = (2, 4, 2)
TOLERANCE = protocol()["quantum"]["tolerance"]
PHASES = (1, 1j, -1, -1j)


def schedules(a, b):
    for positions in combinations(range(a + b), a):
        yield "".join("A" if i in positions else "B" for i in range(a + b))


def split(psi):
    """Balanced beamsplitter, equal to its inverse."""
    return np.stack((psi[0] + psi[1], psi[0] - psi[1])) / math.sqrt(2)


def prepare(clock="zero"):
    state = np.zeros(SHAPE, dtype=np.complex128)
    if clock == "zero":
        state[0, 0, 0] = 1
    elif clock == "eigen":
        state[0, :, 0] = np.array([1, -1j, -1, 1j]) / 2
    elif clock == "partial":
        state[0, 0, 0] = math.cos(math.pi / 12)
        state[0, 2, 0] = math.sin(math.pi / 12)
    else:
        raise ValueError("unknown clock state")
    return split(state)


def evolve(psi, events, inverse=False):
    """Only the slice named by the event changes. The caller supplies the legal order."""
    if (psi.shape[:3] != SHAPE or not np.iscomplexobj(psi)
            or psi.ndim not in (3, 4) or type(inverse) is not bool):
        raise ValueError("expected complex amplitudes on path x clock x environment")
    result = psi.copy()
    for op in events:
        if op in ("A", "B"):
            path = int(op == "B")
            result[path] = np.roll(result[path], -1 if inverse else 1, axis=0)
        elif op == "M":
            # Path-controlled NOT. The mark is undone by exactly the same unitary.
            result[1] = result[1, :, ::-1].copy()
        else:
            raise ValueError("unknown event")
    return result


def path_density(psi):
    arms = psi.reshape(2, 8)
    return arms @ arms.conj().T


def probability(psi, phase):
    if not np.isfinite(phase) or abs(abs(phase) - 1) > TOLERANCE:
        raise ValueError("phase must be on the unit circle")
    z = psi.copy()
    z[1] *= phase
    measured = split(z)
    return float(np.vdot(measured[0], measured[0]).real)


def close(a, b, context):
    if not np.allclose(a, b, rtol=0.0, atol=TOLERANCE):
        raise ValueError(f"failed numerical check: {context}")


def rounded(x):
    # Reports store stable quadratures. All tolerances are checked before rounding.
    return round(float(x), 13) + 0.0


def observe(psi):
    if psi.shape != SHAPE or not np.iscomplexobj(psi) or not np.isfinite(psi).all():
        raise ValueError("invalid state")
    close(np.vdot(psi, psi), 1, "normalization")
    probs = [probability(psi, ph) for ph in PHASES]
    visibility = math.hypot(probs[0] - probs[2], probs[1] - probs[3])
    rho = path_density(psi)
    close(visibility, 2 * abs(rho[0, 1]), "visibility vs reduced state")
    close(probs[0] + probs[2], 1, "opposite phase")
    close(probs[1] + probs[3], 1, "quadrature phase")
    purity = float(np.trace(rho @ rho).real)
    return {"probabilities": list(map(rounded, probs)), "visibility": rounded(visibility),
            "off_diagonal": [rounded(rho[0, 1].real), rounded(rho[0, 1].imag)],
            "path_purity": rounded(purity)}


def inverse_matrix_audit(orders):
    """One column per basis vector. Include both preparation and output mixers."""
    orders = tuple(orders)
    if not orders or len(set(orders)) != len(orders):
        raise ValueError("expected distinct schedules")
    identity = np.eye(16, dtype=np.complex128)
    basis = identity.reshape(*SHAPE, 16)
    worst, unitarity, pairs = 0.0, 0.0, 0
    for mark in ("", "M"):
        representative = None
        for order in orders:
            out = split(evolve(split(basis), order + mark))
            if representative is None:
                representative = out
            close(out, representative, "schedule independence of the whole unitary")
            matrix = out.reshape(16, 16)
            err = float(np.max(np.abs(matrix.conj().T @ matrix - identity)))
            unitarity = max(unitarity, err)
            for other in orders:
                restored = split(evolve(split(out), mark + other, inverse=True))
                worst = max(worst, float(np.max(np.abs(restored - basis))))
                pairs += 16
    close(worst, 0, "inverse")
    close(unitarity, 0, "unitarity")
    return {"basis_round_trips": pairs, "mixers_included": True,
            "max_amplitude_error": worst, "max_unitarity_error": unitarity}

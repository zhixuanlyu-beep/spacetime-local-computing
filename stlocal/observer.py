"""Finite observer with a path socket, one record cell and a neighboring sink.

Command eligibility depends only on the two cells' availability labels.
The host can audit the resulting amplitudes, but no controller reads them.
"""
from dataclasses import dataclass
from functools import lru_cache
from math import cos, sin

import numpy as np

PORTS = ("path", "clock", "observer", "environment")
SHAPE = (2, 4, 2, 2)
LINKS = {"W": (0, 2), "U": (0, 2), "S": (2, 3), "C": (2, 3)}
# These classical availability labels are conservative. A residual record can
# remain entangled after U. An accidentally clean amplitude does not free a slot.
SLOTS = {"ready": (0, 0), "live": (1, 0), "moved": (0, 1),
         "both": (1, 1), "residual": (1, 1)}
FLOW = {"W": {"ready": "live"}, "U": {"live": "ready", "both": "residual"},
        "C": {"live": "both", "both": "live"},
        "S": {"live": "moved", "moved": "live"}}


@dataclass(frozen=True)
class Response:
    label: str
    completed: str
    refusal: str | None

    def rollback(self):
        label = self.label
        for action in self.completed[::-1]:
            rev = {out: src for src, out in FLOW[action].items()}
            label = rev[label]
        return label


def authorize(word, capacity):
    if len(capacity) != 2 or any(type(q) is not int or q not in (0, 1) for q in capacity):
        raise ValueError("expected availability of two bits")
    if set(word) - LINKS.keys():
        raise ValueError("unconnected port")
    label = "ready"
    for j, op in enumerate(word):
        if not capacity[0]:
            return Response(label, word[:j], "no_observer")
        if op in "SC" and not capacity[1]:
            return Response(label, word[:j], "no_environment")
        if label not in FLOW[op]:
            return Response(label, word[:j], "occupied" if op == "W" else "missing_record")
        label = FLOW[op][label]
    return Response(label, word, None)


@lru_cache(maxsize=64)
def gate(op, theta):
    if op not in LINKS or not np.isfinite(theta):
        raise ValueError("bad local operation")
    matrix = np.eye(4, dtype=complex)
    if op == "S":
        matrix[[1, 2]] = matrix[[2, 1]]
    elif op == "C":
        matrix[[2, 3]] = matrix[[3, 2]]
    else:
        t = theta if op == "W" else -theta
        matrix[2:, 2:] = [[cos(t), -sin(t)], [sin(t), cos(t)]]
    matrix.setflags(write=False)
    return matrix


def execute(state, word, theta, inverse=False):
    """Apply adjacent 4×4 matrices. Optional trailing axis batches input columns."""
    if state.shape[:4] != SHAPE or state.ndim not in (4, 5):
        raise ValueError("expected path, clock, observer and environment")
    result = state.copy()
    for op in (reversed(word) if inverse else word):
        local = gate(op, theta)
        axes = LINKS[op]
        view = np.moveaxis(result, axes, (0, 1))
        matrix = local.conj().T if inverse else local
        out = (matrix @ view.reshape(4, -1)).reshape(view.shape)
        result = np.moveaxis(out, (0, 1), axes)
    return result


def reduced(state, axes):
    """Partial trace of a pure state onto the named axes, without renormalizing."""
    if len(set(axes)) != len(axes) or not set(axes) <= set(range(state.ndim)):
        raise ValueError("invalid subsystem")
    size = int(np.prod([state.shape[k] for k in axes]))
    rows = np.moveaxis(state, axes, range(len(axes))).reshape(size, -1)
    return rows @ rows.conj().T


def distinguish(state, axes):
    # Inputs are balanced, so each conditional path state has squared norm 1/2.
    if 0 in axes or not axes:
        raise ValueError("expected hidden ports")
    a, b = (2 * reduced(branch, tuple(k-1 for k in axes)) for branch in state)
    return float(np.sum(np.abs(np.linalg.eigvalsh(a-b))) / 2)


def support(unitary, output, tol):
    """Input factors on which the output qubit's Pauli algebra actually depends."""
    if output not in (2, 3):
        raise ValueError("record port required")
    active = set()
    identity = np.eye(32).reshape(*SHAPE, 32)
    for pauli in (np.array([[0, 1], [1, 0]]), np.diag([1, -1])):
        view = np.moveaxis(identity, output, 0)
        full = np.moveaxis((pauli @ view.reshape(2, -1)).reshape(view.shape), 0, output)
        op = unitary.conj().T @ full.reshape(32, 32) @ unitary
        for idx, size in enumerate(SHAPE):
            if idx in active:
                continue
            blocks = np.moveaxis(op.reshape(*SHAPE, *SHAPE), (idx, idx+4), (0, 1))
            # Independent of a factor iff op equals I_factor tensor another operator.
            factored = np.einsum("ij,...->ij...", np.eye(size), blocks[0, 0])
            if np.max(np.abs(blocks - factored)) > tol:
                active.add(idx)
    return [PORTS[k] for k in sorted(active)]

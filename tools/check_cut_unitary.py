"""Independent dense/Kronecker cross-check of all M24 optical factors (optional)."""
from itertools import product
import os
from pathlib import Path
import sys

for variable in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[variable] = "1"

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from stlocal.cut_unitary import BASIS, Layout, columns
from stlocal.m19 import archive


def layer(entry):
    return Layout(tuple(entry["first"]), tuple(map(tuple, entry["second"])), tuple(entry["active"]))


def single(table, quarter):
    hadamard = np.kron([[1, 1], [1, -1]], np.eye(8))
    shift = np.eye(16)[:, table]
    phase = np.diag([1]*8 + [1j**quarter]*8)
    return hadamard @ phase @ shift @ hadamard


def dense(layout, quarter, marker):
    # Project an outgoing value onto each arm of the *first* packet.
    # Stack those rows, retaining the full second packet and marker factors.
    first = single(layout.first, quarter)
    rows = []
    for port in (0, 1):
        gate = np.eye(2)
        if marker and layout.active[port]:
            gate = gate[::-1]
        second = np.kron(single(layout.second[port], 0), gate)
        rows.append(np.kron(first[8*port:8*(port+1)], second))
    return np.vstack(rows)


def materialize(sparse):
    index = {x: j for j, x in enumerate(BASIS)}
    matrix = np.zeros((512, 512), dtype=complex)
    for a, col in sparse.items():
        for b, z in col.items():
            matrix[index[b], index[a]] = z
    return matrix


def displacement(word):
    # Compute directly on clock labels, independent of the event-wise permutation.
    return tuple(8*path+2*((clock+word.count(1 if path else -2)) % 4)+tag
                 for path, clock, tag in product(range(2), range(4), range(2)))


def moves(paths, layout):
    for path, perm in zip(paths, [layout.first, *layout.second], strict=True):
        for key in ("socket_word", "alternate_sockets", "undo_sockets"):
            if displacement(path[key]) != perm:
                raise ValueError("stored clocks disagree with firing positions")


def main():
    data = archive("M24-images.json.gz")
    library = data["layouts"]
    for primary in data["primary"]["rows"]:
        for i, block in enumerate(primary["blocks"]):
            paths = primary["paths"]
            moves(paths if i == 0 else [paths[0], paths[1], paths[1]], layer(library[block]["forward"]))
    for row in data["incidents"]:
        run = row["trials"][-1]
        if run["status"] == "complete":
            moves(run["paths"], layer(library[run["block"]]["forward"]))
    checked = 0
    for item in library:
        direct, reverse = layer(item["forward"]), layer(item["reverse"])
        for q, marked in product(map(int, item["quarters"]), (False, True)):
            matrix = dense(direct, q, marked)
            adjoint = matrix.conj().T
            for left, right in ((matrix, materialize(columns(direct, q, marked))),
                                (adjoint, materialize(columns(reverse, q, marked, True))),
                                (matrix @ adjoint, 16*np.eye(512)),
                                (adjoint @ matrix, 16*np.eye(512))):
                if not np.array_equal(left, right):
                    raise ValueError("dense optical check failed")
            checked += 1
    print(checked, "dense operators, 512 columns each. Both adjoint products are exact.")


if __name__ == "__main__":
    main()

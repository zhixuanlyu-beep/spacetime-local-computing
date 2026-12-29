"""A physical first-write witness for moving, tracing and coherently undoing a record."""
from dataclasses import replace

from .chamber import Ring
from .chamber_field import Setting
from .coherent_pulse import weight
from .local_issuer import Issuer
from .record_effects import reduced
from .record_fifo import data_bit, mark, move, transfer
from .record_service import issue, unwrite
from .record_station import D, apply, coherent, fraction, inner


def inspect(packet, index, flags):
    # This example has support entirely on the two edges at the detector.
    # rho[left,right] = <right rest | left rest>.
    cols = [{}, {}]
    local = remote = 0
    total = weight(packet)
    for s, field in packet.items():
        left, right = s.material[index:index+2]
        if left+right != 1:
            raise ArithmeticError("witness outside detector")
        rest = replace(s, material=s.material[:index]+(0, 0)+s.material[index+2:])
        cols[right][rest] = field
        for v, (a, b) in field.items():
            n = a*a+b*b
            local += n*bool(v & D)
            remote += n*bool(v & data_bit(1))
    rho = reduced([weight(cols[0]), weight(cols[1]), *inner(cols[1], cols[0]), total])
    return {"flags": flags, "rho": rho, "D": fraction(local, total),
            "external": fraction(remote, total)}


def witness():
    ring, mode, x = Ring(2, 4), Setting(0), 7
    service = issue(Issuer(ring, 0), 0, x, 1, "low", 1)
    start = coherent(ring, 0, "z", 0)
    packet = start
    for pulse in service.events:
        packet, _ = apply(ring, packet, pulse, 0, mode, x, True)
    index = ring.swaps[x]
    flags = mark(0)
    written = inspect(packet, index, flags)
    free, external = move(flags, 0, 1), transfer(packet, 0)
    stored = inspect(external, index, free)
    if any(bool(state.material[index]) != bool(v & data_bit(1)) or v & D
           for state, field in external.items() for v in field):
        raise ArithmeticError("lost the exported outcome")
    # Discarding external degrees of freedom means stopping at this reduced
    # state. The remaining calculations use a separate run retaining the slot.
    returned = transfer(external, 0)
    if returned != packet or move(free, 0, 1, True) != flags:
        raise ArithmeticError("failed to return record")
    clean = unwrite(returned, index)
    restored = inspect(clean, index, mark(flags, True))
    if (stored["rho"] != written["rho"] or stored["D"] != [0, 1]
            or stored["rho"] != [1, 1, 0, 0, 2] or restored["rho"] != [1, 1, 1, 0, 2]):
        raise ArithmeticError("witness coherence")
    current = unwrite(clean, index)
    for pulse in service.undo:
        current, _ = apply(ring, current, pulse, 0, mode, x, True, True)
    if current != start:
        raise ArithmeticError("coherence witness inverse")
    return {"written": written, "exported": stored, "returned": inspect(returned, index, flags),
            "discarded_rho_only": stored["rho"], "unwritten": restored,
            "inverse_with_all_qubits": True}

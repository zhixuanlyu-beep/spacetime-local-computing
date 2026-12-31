"""M67. A locally triggered, reversible, tape-controlled read/use/return service."""
from .edition import spec
from .evidence import canonical
from .reader_bank import library, primary, banks
from .reader_dynamics import trials as cycles
from .reader_packets import certify, check_body
from .reader_ring import trials as apparatus

ARCHIVE = "M67-station.json.gz"


def artifacts():
    cfg = spec("M67")
    lib, data = library(), primary()
    bank = banks(lib, data)
    corpus, counts = certify(lib, data)
    hardware = {}
    for name, device in bank.items():
        calendar = [1+j for j in range(24) if any(slot >> j & 1 for slot in device.table)]
        check_body(device, calendar)
        hardware[name] = {"slots": calendar, "front_bits": device.table,
                          "paths": device.lanes, "costs": device.costs()}
    history, performance = cycles(cfg["logical"], bank)
    physical, field = apparatus(cfg["physical"], bank)
    report = {"compiled": counts, "physical": field, "logical": performance,
              "banks": {name: v["costs"] for name, v in hardware.items()},
              "limits": ["The caller supplies the tape, its initial alignment, zero scratch, c and z.",
                         "A reader serializes its marked operation locally. No geometric embedding.",
                         "Logical cycles and two physical priorities are checked separately.",
                         "Squared Hilbert-Schmidt distances and reference fidelity are external diagnostics.",
                         "Accumulated output is a parity; not a persistent history of answers."]}
    return report, {ARCHIVE: canonical({"compiled": corpus, "banks": hardware,
                                      "logical": history, "physical": physical})}

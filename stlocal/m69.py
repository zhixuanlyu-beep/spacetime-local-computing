"""M69. Distinguish fresh leakage, reversible return and limited access."""
from .edition import spec
from .evidence import canonical
from .record_access import trials as access_trials
from .record_courier import trials as delivery_trials
from .tag_rail import rail_trials
from .weak_records import fresh

ARCHIVE = "M69-records.json.gz"


def artifacts():
    cfg = spec("M69")
    channels, summaries = fresh(cfg["overlaps"], cfg["phases"])
    rail, finite = rail_trials(cfg, channels)
    access, distances = access_trials()
    deliveries, checks = delivery_trials()
    costs = {k: row["price"] for k, row in deliveries.items()}
    limits = [
        "The local return map and its count word come from the selected M68 sector.",
        "The channel and moment limits require fresh independent records at every return.",
        "On a finite rail inverse transport reverses all couplings, including second passes.",
        "Access subsets include the final particle and a coherent uncrossed count word.",
        "A traced subsystem is not a projective read, a reset or a destroyed environment.",
        "The courier runs after a chosen stop. Its program and path length depend on n.",
        "The transfer factors out the source qubit. Cleaning the rest needs more work.",
    ]
    return ({"fresh": summaries, "rail": finite, "access": distances,
             "delivery": {"checks": checks, "prices": costs}, "scope": limits},
            {ARCHIVE: canonical({"fresh": channels, "rail": rail, "access": access,
                                 "delivery": deliveries})})

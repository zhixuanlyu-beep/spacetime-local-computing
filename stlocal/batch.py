"""Optional dependency-aware host parallelism, independent of simulated time."""
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from multiprocessing import get_context
from time import monotonic

from .evidence import STAGES, verify, write

# Prerequisites are the archived stages consumed by a run, including through
# verification of earlier reports. Other sources are immutable experiment files.
REQUIRES = {
    3: (2,), 4: (2,), 5: (2, 3), 7: (6,), 8: tuple(range(1, 8)), 9: (2, 4),
    14: (2,), 15: (2,), 16: (2, 15), 17: (2,), 19: tuple(range(1, 19)),
    20: (2, 17), 21: (2,), 22: (2,), 24: (23,), 25: tuple(range(1, 25)),
    26: (2, 21), 28: (23,), 30: (29,), 31: tuple(range(1, 31)),
    35: (27,), 36: (2, 21, 26), 37: (2, 34), 38: (2,), 39: (2,), 40: (2, 39), 41: (2, 40),
    42: (2, 39, 41), 44: tuple(range(1, 44)),
    47: (2, 42), 48: (2, 38, 41), 50: (36,), 51: tuple(range(1, 51)), 53: (52,),
    57: (2, 21, 26, 36), 58: tuple(range(1, 58)), 63: (2,), 65: tuple(range(1, 65)),
    67: (66,), 71: (70,),
}


def prerequisites(stage):
    return {f"M{i}" for i in REQUIRES.get(int(stage[1:]), ())}


def task(mode, stage):
    start = monotonic()
    if mode == "run":
        write(stage)
    else:
        verify(stage)
    return f"{mode} {stage} OK ({monotonic()-start:.2f}s)"


def batch(mode, stages, workers):
    if (mode not in ("run", "verify") or any(s not in STAGES for s in stages)
            or type(workers) is not int or workers < 1):
        raise ValueError("invalid experiment batch")
    if workers == 1 or len(stages) <= 1 or len(set(stages)) != len(stages):
        for stage in stages:
            print(task(mode, stage), flush=True)
        return
    # Start long independent branches early. No timing enters any evidence.
    order = tuple(dict.fromkeys(("M2", "M39", "M40", "M41", "M42", "M27", "M35", "M49", "M23",
                                "M38", "M29", "M28", "M17", "M20", "M21",
                                "M52", "M53", "M54", "M55", "M56", "M57", *stages)))
    pending = {s for s in stages}
    active = {}
    with ProcessPoolExecutor(max_workers=min(workers, len(stages)),
                             mp_context=get_context("spawn")) as pool:
        while pending:
            for stage in order:
                if len(active) >= workers:
                    break
                if stage in pending and stage not in active.values() and not prerequisites(stage) & pending:
                    active[pool.submit(task, mode, stage)] = stage
            if not active:
                raise ValueError("cyclic stage dependencies")
            done, _ = wait(active, return_when=FIRST_COMPLETED)
            for job in done:
                print(job.result(), flush=True)
                pending.remove(active.pop(job))

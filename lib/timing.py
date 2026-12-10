"""Where the seconds go in a ./cad run.

Off by default. ``./cad --timing <cmd>`` or ``PRINTCAD_TIMING=1`` turns it on;
the flag sets the environment variable so a build123d part.py running in its
own process reports through the same switch. Every stage is recorded either
way — recording costs nothing — and only the report is gated.

Before this existed the only timing figure in the codebase was a 600 s
subprocess timeout, and a 9.4 s build of a 0.11 s OpenSCAD render was found
by hand with perf_counter in a scratchpad. The next slowdown should take one
run to locate, not an afternoon.
"""

from __future__ import annotations

import contextlib
import os
import time

_stages: list[tuple[str, float]] = []


def enabled() -> bool:
    return os.environ.get("PRINTCAD_TIMING") == "1"


@contextlib.contextmanager
def stage(name: str):
    """Time a block. Nested stages are fine; each reports its own wall time."""
    t0 = time.perf_counter()
    try:
        yield
    finally:
        _stages.append((name, time.perf_counter() - t0))


def report() -> None:
    """Print the recorded stages, longest first, if timing is on."""
    if not enabled() or not _stages:
        return
    total = sum(s for _, s in _stages)
    print("  timing:")
    for name, secs in sorted(_stages, key=lambda x: -x[1]):
        print(f"    {secs:7.2f}s  {name}")
    print(f"    {total:7.2f}s  (sum of stages; nested stages count twice)")

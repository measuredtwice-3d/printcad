"""Which OpenSCAD to run.

`shutil.which("openscad")` alone is not enough. setup.sh installs a development
snapshot at ~/.local/bin/openscad, but a non-login shell (`wsl -- ./cad ...`,
an IDE task, cron) often lacks ~/.local/bin on PATH. It then finds Ubuntu's
/usr/bin/openscad 2021.01, which has no manifold backend, and a heavy part
like dragon_egg takes many minutes in CGAL instead of seconds.

So $PRINTCAD_OPENSCAD, if set, is used as given. Otherwise take the first
OpenSCAD that has manifold, looking in this order:

  1. ~/.local/bin/openscad (where setup.sh puts it)
  2. openscad / openscad-nogui on PATH

If none has manifold, return the first one found and say so. The caller warns,
so a slow build is never silent.
"""

from __future__ import annotations

import functools
import os
import shutil
import subprocess
from pathlib import Path


@functools.lru_cache(maxsize=8)
def supports_manifold(exe: str) -> bool:
    try:
        r = subprocess.run([exe, "--help"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return False
    # Snapshots print "'CGAL' (old/slow) or 'Manifold' (new/fast) [default]":
    # capital M, so compare case-insensitively. 2021.01 has no --backend at all.
    return "manifold" in (r.stdout + r.stderr).lower()


def _candidates() -> list[str]:
    found: list[str] = []
    local = Path.home() / ".local" / "bin" / "openscad"
    if local.exists() and os.access(local, os.X_OK):
        found.append(str(local))
    for name in ("openscad", "openscad-nogui"):
        p = shutil.which(name)
        if p:
            found.append(p)
    seen: set[str] = set()
    out = []
    for p in found:
        key = os.path.realpath(p)
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


@functools.lru_cache(maxsize=1)
def find_openscad() -> tuple[str | None, bool]:
    """(path, has_manifold). path is None when no OpenSCAD is installed."""
    env = os.environ.get("PRINTCAD_OPENSCAD")
    if env:
        return env, supports_manifold(env)
    cands = _candidates()
    for c in cands:
        if supports_manifold(c):
            return c, True
    return (cands[0], False) if cands else (None, False)


_warned = False


def warn_slow_once(exe: str) -> None:
    """Print SLOW_WARNING once per process, not once per object in a part."""
    global _warned
    if not _warned:
        _warned = True
        print("  " + SLOW_WARNING.format(exe=exe), flush=True)


SLOW_WARNING = (
    "WARNING: {exe} has no manifold backend. This build will use CGAL and can\n"
    "  take minutes instead of seconds. Run ./setup.sh to install the snapshot\n"
    "  at ~/.local/bin/openscad, or set PRINTCAD_OPENSCAD to a newer OpenSCAD."
)

"""Files a fresh clone runs directly must be executable in git itself.

setup.sh, install.sh and scripts/studio-watch.sh were once committed 644 after
being written from Windows, which would have failed every new user's first
command with "Permission denied". The working copy's bit doesn't count: only
what git records reaches a clone.
"""
import subprocess
from pathlib import Path

import pytest

PROJ = Path(__file__).resolve().parents[1]


def _index():
    r = subprocess.run(["git", "-C", str(PROJ), "ls-files", "-s"], capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip("not a git checkout")
    out = {}
    for line in r.stdout.splitlines():
        meta, path = line.split("\t", 1)
        out[path] = meta.split()[0]
    return out


def test_every_tracked_script_with_a_shebang_is_executable():
    idx = _index()
    bad = []
    for path, mode in idx.items():
        if mode != "100644" or path.startswith(("libs/", "parts/")):
            continue
        f = PROJ / path
        if f.is_file() and f.read_bytes()[:2] == b"#!":
            bad.append(path)
    assert not bad, f"committed without +x (git update-index --chmod=+x): {bad}"


def test_the_entry_points_exist_and_are_executable():
    idx = _index()
    for path in ("cad", "setup.sh"):
        assert idx.get(path) == "100755", path

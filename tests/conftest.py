"""Shared test setup.

lib/ goes on sys.path here, once, so every test file imports the modules the
same way the pipeline does (`import inspect_mesh`, `import build`) rather
than each file inserting the path itself and some reaching for
`from lib import ...` — which imports a second copy of the module, and a
monkeypatch on one copy does not reach code running in the other.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

PROJ = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(PROJ / "lib"))


@pytest.fixture
def proj() -> Path:
    return PROJ


@pytest.fixture
def openscad() -> str:
    """Skip a test that needs a real OpenSCAD build when none is installed."""
    exe = shutil.which("openscad") or shutil.which("openscad-nogui")
    if exe is None:
        pytest.skip("openscad not installed")
    return exe


def require_studio_profiles() -> None:
    """Skip a test that reads Bambu Studio's preset files when none are installed.

    Without Studio printcad still builds (geometry-only 3MFs), so ./cad test
    must skip these, not fail them: 14 failed on a machine with no Studio.
    """
    import print_profile

    if print_profile.profiles_dir() is None:
        pytest.skip("needs Bambu Studio's preset files; none installed (see ./cad doctor)")


@pytest.fixture
def studio_profiles() -> None:
    require_studio_profiles()


@pytest.fixture
def tmp_parts(tmp_path, monkeypatch) -> Path:
    """A scratch copy of tests/fixtures/parts with build.PARTS / build.OUT
    pointed at it, the viewer off, and print settings not attached (the
    Studio round trip is not what these tests are about). Returns the parts
    directory."""
    import build

    parts = tmp_path / "parts"
    shutil.copytree(FIXTURES / "parts", parts)
    monkeypatch.setattr(build, "PARTS", parts)
    monkeypatch.setattr(build, "OUT", tmp_path / "out")
    monkeypatch.setattr(build, "_attach_settings", lambda name, threemf: None)
    monkeypatch.setenv("PRINTCAD_NOVIEW", "1")
    return parts

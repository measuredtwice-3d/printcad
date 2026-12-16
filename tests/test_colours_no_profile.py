"""A 3MF without print settings WARNs in the colour check instead of crashing.

Studio installed but the profile export failed leaves a geometry-only 3MF.
colours.check read Metadata/project_settings.config unguarded, so ./cad check
died with a KeyError, and so did setup.sh's self-test on a fresh clone.
"""
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))

import build  # noqa: E402
import colours  # noqa: E402
import inspect_mesh  # noqa: E402
import print_profile  # noqa: E402


class Report:
    def __init__(self):
        self.checks = []

    def check(self, name, status, detail):
        self.checks.append((name, status, detail))


def test_geometry_only_3mf_warns(tmp_path, monkeypatch):
    threemf = tmp_path / "part.3mf"
    with zipfile.ZipFile(threemf, "w") as z:
        z.writestr("3D/3dmodel.model", "<model/>")
    monkeypatch.setattr(build, "config_of", lambda name: {})
    monkeypatch.setattr(build, "part_dir", lambda name: tmp_path)
    monkeypatch.setattr(colours, "load", lambda d, objects: object())
    monkeypatch.setattr(print_profile, "studio_root", lambda: tmp_path)

    def no_slice(*a, **k):
        raise AssertionError("must not slice a 3MF with no settings")

    monkeypatch.setattr(colours, "slice_with_studio", no_slice)
    r = Report()
    colours.check(r, threemf, "part")
    assert len(r.checks) == 1
    name, status, detail = r.checks[0]
    assert (name, status) == ("colours", inspect_mesh.WARN)
    assert "no print settings" in detail

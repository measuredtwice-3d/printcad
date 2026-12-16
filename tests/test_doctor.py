"""./cad doctor and ./cad --version.

doctor is what a person or an AI agent loops on during setup, so its exit code
is the contract: 1 while anything required is missing, 0 once it is all there.
"""
import importlib.metadata
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))

import doctor  # noqa: E402
import version  # noqa: E402


def _only(monkeypatch, *checks):
    monkeypatch.setattr(doctor, "CHECKS", checks)


def test_a_missing_python_package_is_required_and_fails(monkeypatch, capsys):
    real = importlib.metadata.version

    def fake(name):
        if name == "build123d":
            raise importlib.metadata.PackageNotFoundError(name)
        return real(name)

    monkeypatch.setattr(importlib.metadata, "version", fake)
    _only(monkeypatch, doctor.check_python)
    assert doctor.report(doctor.collect()) == 1
    out = capsys.readouterr().out
    assert "[MISS] python env" in out and "build123d" in out and "fix: ./setup.sh" in out


def test_missing_openscad_says_how_to_fix_it(monkeypatch, capsys):
    import scad_exe
    monkeypatch.setattr(scad_exe, "find_openscad", lambda: (None, False))
    _only(monkeypatch, doctor.check_openscad)
    assert doctor.report(doctor.collect()) == 1
    assert "fix: ./setup.sh" in capsys.readouterr().out


def test_openscad_without_manifold_warns(monkeypatch, capsys):
    # Ubuntu's 2021.01 package: it builds, but CGAL takes minutes on a heavy
    # part. A warning, not a failure, so setup can still finish.
    import scad_exe
    monkeypatch.setattr(scad_exe, "find_openscad", lambda: ("/usr/bin/openscad", False))
    _only(monkeypatch, doctor.check_openscad)
    assert doctor.report(doctor.collect()) == 0
    out = capsys.readouterr().out
    assert "[WARN] OpenSCAD" in out and "no manifold" in out


def test_manifold_detected_in_snapshot_help_text(monkeypatch):
    # Snapshots spell it 'Manifold'; a lowercase-only match missed it.
    import scad_exe

    class R:
        stdout = "  --backend arg   'CGAL' (old/slow) or 'Manifold' (new/fast) [default]"
        stderr = ""

    scad_exe.supports_manifold.cache_clear()
    monkeypatch.setattr(scad_exe.subprocess, "run", lambda *a, **k: R())
    assert scad_exe.supports_manifold("/fake/openscad")
    scad_exe.supports_manifold.cache_clear()


def test_optional_warnings_do_not_fail(monkeypatch, capsys):
    monkeypatch.setattr(doctor.shutil, "which", lambda name: None)
    _only(monkeypatch, doctor.check_node, doctor.check_claude)
    assert doctor.report(doctor.collect()) == 0
    out = capsys.readouterr().out
    assert "[WARN] Node.js" in out and "./cad fins only" in out


def test_old_node_is_flagged(monkeypatch):
    monkeypatch.setattr(doctor.shutil, "which", lambda name: "/usr/bin/node")
    monkeypatch.setattr(doctor, "_run", lambda cmd, timeout=30, cwd=None: type("R", (), {"stdout": "v12.22.9", "returncode": 0})())
    r = doctor.check_node()
    assert r.status == doctor.WARN and "older" in r.detail


def test_no_studio_is_a_warning_not_a_failure(monkeypatch):
    import print_profile

    monkeypatch.setattr(print_profile, "find_studio", lambda: None)
    monkeypatch.setattr(print_profile, "WIN_STUDIO", Path("/nonexistent"))
    (r,) = doctor.check_studio()
    assert r.status == doctor.WARN and not r.required and "geometry only" in r.detail


def test_an_untested_studio_version_warns(monkeypatch, tmp_path):
    import print_profile

    monkeypatch.setattr(print_profile, "find_studio",
                        lambda: print_profile.Studio(tmp_path, "windows", "02.99.00.00"))
    monkeypatch.setattr(print_profile, "WIN_STUDIO", Path("/nonexistent"))
    monkeypatch.setattr(print_profile, "_win_visible_tmp", lambda: str(tmp_path))
    first = doctor.check_studio()[0]
    assert first.status == doctor.WARN and "NOT a tested version" in first.detail


def _settings_3mf(path, studio_version):
    import json
    import zipfile

    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Metadata/project_settings.config", json.dumps({"version": studio_version}))
    return path


def test_a_3mf_from_an_untested_studio_warns_and_a_tested_one_is_silent(tmp_path):
    import inspect_mesh

    old = inspect_mesh.Report()
    version.check_tested_studio(old, _settings_3mf(tmp_path / "old.3mf", "02.07.01.62"))
    assert [c["status"] for c in old.checks] == [inspect_mesh.WARN]
    assert "02.07.01.62" in old.checks[0]["detail"]

    ok = inspect_mesh.Report()
    version.check_tested_studio(ok, _settings_3mf(tmp_path / "ok.3mf", version.TESTED_STUDIO[-1]))
    assert ok.checks == []


def test_a_3mf_records_what_built_it_without_changing_its_content_hash(tmp_path):
    f = _settings_3mf(tmp_path / "part.3mf", version.TESTED_STUDIO[-1])
    before = version.content_hash(f)
    version.stamp_3mf(f)
    stamp = version.read_stamp(f)
    assert stamp["built_by"] == version.build_stamp()
    assert stamp["printcad"] == version.printcad_version()
    assert version.content_hash(f) == before, "the colour slice cache must survive a new commit"
    version.stamp_3mf(f)                      # re-stamping replaces, never duplicates
    import zipfile
    assert zipfile.ZipFile(f).namelist().count(version.STAMP_MEMBER) == 1


def test_build_stamp_names_version_and_commit():
    stamp = version.build_stamp()
    assert re.match(r"printcad \d+\.\d+\.\d+( \(.+\))?$", stamp), stamp
    assert version.TESTED_STUDIO and all(re.fullmatch(r"\d\d\.\d\d\.\d\d\.\d+", v)
                                         for v in version.TESTED_STUDIO)

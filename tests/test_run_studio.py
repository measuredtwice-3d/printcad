"""Which Bambu Studio printcad drives, and how it starts it.

Two kinds: a Linux engine (Studio's AppImage, extracted, run headless) and
Windows Studio reached from WSL through cmd.exe and a .bat. The Windows route
broke twice on things between printcad and Studio: cmd.exe was handed the .bat
by its bare name, and with NoDefaultCurrentDirectoryInExePath set (Claude Code
on Windows sets it, and WSL passes it on) cmd never searched the current
directory, so every uncached profile became a geometry-only 3MF.
"""
import json

import pytest

from lib import print_profile as pp


def _fake_run(monkeypatch):
    seen = {}

    def run(argv, **kw):
        seen["argv"], seen["cwd"], seen["env"] = argv, kw.get("cwd"), kw.get("env")
        return None

    monkeypatch.setattr(pp.subprocess, "run", run)
    return seen


def test_windows_bat_is_named_by_full_windows_path(tmp_path, monkeypatch):
    root = tmp_path / "studio"
    root.mkdir()
    (root / "bambu-studio.exe").write_text("")
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(pp, "find_studio", lambda: pp.Studio(root, "windows"))
    seen = _fake_run(monkeypatch)
    pp._run_studio(["--export-settings", "out.json", "seed.stl"], work)
    bat = work / "_printcad_studio.bat"
    assert seen["argv"][:2] == ["cmd.exe", "/c"]
    assert seen["argv"][2] == pp._win_path(bat), "bare .bat names break under NoDefaultCurrentDirectoryInExePath"
    assert bat.exists()


def test_linux_engine_runs_apprun_directly_with_no_display(tmp_path, monkeypatch):
    root = tmp_path / "bambustudio-02.09.02.65"
    root.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(pp, "find_studio", lambda: pp.Studio(root, "linux", "02.09.02.65"))
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    seen = _fake_run(monkeypatch)
    pp._run_studio(["--export-settings", "out.json", "seed.stl"], work)
    assert seen["argv"] == [str(root / "AppRun"), "--export-settings", "out.json", "seed.stl"]
    assert seen["cwd"] == work
    assert "DISPLAY" not in seen["env"] and "WAYLAND_DISPLAY" not in seen["env"]
    assert not (work / "_printcad_studio.bat").exists()


def test_paths_and_workdir_follow_the_engine(tmp_path):
    p = pp.Path("/mnt/c/printcad-scratch/a.json")
    assert pp.studio_path(p, pp.Studio(tmp_path, "linux")) == str(p)
    assert pp.studio_path(p, pp.Studio(tmp_path, "windows")) == r"C:\printcad-scratch\a.json"
    assert not pp.studio_workdir(pp.Studio(tmp_path, "linux")).startswith("/mnt/")


@pytest.fixture
def installs(tmp_path, monkeypatch):
    """Two Linux engines and a Windows Studio, all fake, and no env overrides."""
    opt = tmp_path / "opt"
    for v in ("02.08.02.61", "02.09.02.65"):
        d = opt / f"bambustudio-{v}"
        (d / "resources" / "profiles" / "BBL").mkdir(parents=True)
        (d / "AppRun").write_text("")
    win = tmp_path / "win"
    win.mkdir()
    (win / "bambu-studio.exe").write_text("")
    monkeypatch.setattr(pp, "LINUX_STUDIO_DIR", opt)
    monkeypatch.setattr(pp, "WIN_STUDIO", win)
    for k in ("PRINTCAD_BAMBU_STUDIO", "PRINTCAD_STUDIO_ENGINE"):
        monkeypatch.delenv(k, raising=False)
    return opt, win


def _win_version(monkeypatch, v):
    monkeypatch.setattr(pp, "windows_studio_version", lambda: v)


def test_linux_engine_matching_the_windows_version_is_preferred(installs, monkeypatch):
    opt, _ = installs
    _win_version(monkeypatch, "02.08.02.61")
    s = pp.find_studio()
    assert (s.kind, s.version, s.root) == ("linux", "02.08.02.61", opt / "bambustudio-02.08.02.61")


def test_windows_is_used_when_no_engine_matches_its_version(installs, monkeypatch):
    """A 3MF should come from the Studio version the user opens it in."""
    _, win = installs
    _win_version(monkeypatch, "02.10.00.10")
    s = pp.find_studio()
    assert (s.kind, s.root) == ("windows", win)


def test_without_windows_the_newest_engine(installs, monkeypatch, tmp_path):
    monkeypatch.setattr(pp, "WIN_STUDIO", tmp_path / "nowhere")
    s = pp.find_studio()
    assert (s.kind, s.version) == ("linux", "02.09.02.65")


def test_engine_choice_can_be_forced(installs, monkeypatch):
    _win_version(monkeypatch, "02.10.00.10")
    monkeypatch.setenv("PRINTCAD_STUDIO_ENGINE", "linux")
    assert pp.find_studio().kind == "linux"
    monkeypatch.setenv("PRINTCAD_STUDIO_ENGINE", "windows")
    assert pp.find_studio().kind == "windows"


def test_bambu_studio_env_names_either_kind(installs, monkeypatch):
    opt, win = installs
    monkeypatch.setenv("PRINTCAD_BAMBU_STUDIO", str(opt / "bambustudio-02.08.02.61"))
    assert pp.find_studio() == pp.Studio(opt / "bambustudio-02.08.02.61", "linux", "02.08.02.61")
    monkeypatch.setenv("PRINTCAD_BAMBU_STUDIO", str(win))
    assert pp.find_studio().kind == "windows"


def test_no_studio_at_all(tmp_path, monkeypatch):
    monkeypatch.setattr(pp, "LINUX_STUDIO_DIR", tmp_path / "none")
    monkeypatch.setattr(pp, "WIN_STUDIO", tmp_path / "none")
    for k in ("PRINTCAD_BAMBU_STUDIO", "PRINTCAD_STUDIO_ENGINE"):
        monkeypatch.delenv(k, raising=False)
    assert pp.find_studio() is None and pp.studio_root() is None


def test_windows_version_comes_from_studios_own_conf(tmp_path, monkeypatch):
    conf = tmp_path / "BambuStudio.conf"
    conf.write_text(json.dumps({"app": {"version": "02.09.02.65"}}) + "\n# MD5 checksum 00\n")
    monkeypatch.setattr(pp, "STUDIO_CONF", conf)
    assert pp.windows_studio_version() == "02.09.02.65"

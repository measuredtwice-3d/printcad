"""How printcad starts Bambu Studio from WSL.

cmd.exe was handed the .bat by its bare name. With
NoDefaultCurrentDirectoryInExePath set (Claude Code on Windows sets it, and
WSL passes it on) cmd does not search the current directory, so Studio never
ran and every uncached profile became a geometry-only 3MF. The working copies
never noticed: their profiles were cached. A fresh clone did.
"""
from lib import print_profile as pp


def test_bat_is_named_by_full_windows_path(tmp_path, monkeypatch):
    root = tmp_path / "studio"
    root.mkdir()
    (root / "bambu-studio.exe").write_text("")
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(pp, "studio_root", lambda: root)
    seen = {}

    def fake_run(argv, **kw):
        seen["argv"], seen["cwd"] = argv, kw.get("cwd")
        return None

    monkeypatch.setattr(pp.subprocess, "run", fake_run)
    pp._run_studio(["--export-settings", "out.json", "seed.stl"], work)
    bat = work / "_printcad_studio.bat"
    assert seen["argv"][:2] == ["cmd.exe", "/c"]
    assert seen["argv"][2] == pp._win_path(bat), "bare .bat names break under NoDefaultCurrentDirectoryInExePath"
    assert bat.exists()

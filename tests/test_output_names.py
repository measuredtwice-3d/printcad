"""Build outputs are named after the part, not "part".

Fifty out/ directories each holding a part.3mf made a file search useless,
and Bambu Studio's recent-projects list showed a column of identical "part"
entries; a part made before printcad existed could not be told from one made
in it. These pin the name, the clean-up of the old one, and the fallback
that keeps an unrebuilt out/ directory readable.
"""

import build
import cli


def test_build_writes_a_part_named_3mf(tmp_parts):
    out = build.build("cube_scad")
    assert out == build.OUT / "cube_scad" / "cube_scad.3mf"
    assert out.exists()
    assert not (build.OUT / "cube_scad" / "part.3mf").exists()
    assert not (build.OUT / "cube_scad" / "cube_scad.stl").exists()


def test_rebuild_removes_a_legacy_part_3mf(tmp_parts):
    legacy = build.OUT / "cube_scad" / "part.3mf"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(b"stale")
    build.build("cube_scad")
    assert not legacy.exists()


def test_readers_fall_back_to_a_legacy_build(tmp_parts):
    legacy = build.OUT / "cube_scad" / "part.3mf"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(b"old build")
    assert cli._built_output("cube_scad") == legacy
    assert build.built("cube_scad") == legacy


def test_part_named_file_wins_over_legacy(tmp_parts):
    build.build("cube_scad")
    (build.OUT / "cube_scad" / "part.3mf").write_bytes(b"left behind")
    assert build.built("cube_scad") == build.OUT / "cube_scad" / "cube_scad.3mf"


def test_nothing_built_points_at_the_new_name(tmp_parts):
    assert build.built("cube_scad") is None
    assert cli._built_output("cube_scad") == build.OUT / "cube_scad" / "cube_scad.3mf"

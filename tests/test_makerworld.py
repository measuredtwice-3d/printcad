"""./cad makerworld: files MakerWorld accepts, for the P2S and the P1S.

What it refuses was learned uploading the dragon egg on 2026-12-28: a filament
or printer preset that isn't Bambu's own by name.
"""

from __future__ import annotations

import argparse
import json
import zipfile

import pytest
import trimesh

import makerworld
import print_profile as pp
from test_checks import REAL_ATTACH_SETTINGS


def _members(tmp_path, *at):
    """20 mm cubes centred at `at`, in plate coordinates."""
    scene = trimesh.Scene()
    for i, (x, y) in enumerate(at):
        b = trimesh.creation.box((20, 20, 20))
        b.apply_translation((x, y, 10))
        scene.add_geometry(b, node_name=f"c{i}", geom_name=f"c{i}")
    scene.export(tmp_path / "m.3mf")
    with zipfile.ZipFile(tmp_path / "m.3mf") as z:
        return {n: z.read(n) for n in z.namelist()}


P1S_BED = {"bed_exclude_area": ["0x0", "18x0", "18x28", "0x28"]}


def test_a_layout_over_the_corner_is_turned(tmp_path):
    m = _members(tmp_path, (20, 20), (236, 236))
    note = makerworld.clear_corner(m, dict(P1S_BED), 1, False)
    assert "turned" in note
    boxes, _ = makerworld._boxes(m, 1)
    centres = sorted((round((b[0] + b[2]) / 2), round((b[1] + b[3]) / 2)) for b in boxes.values())
    assert centres == [(20, 236), (236, 20)], "the other diagonal, still on the bed"


def test_a_clear_layout_and_a_bed_with_no_corner_are_left_alone(tmp_path):
    m = _members(tmp_path, (128, 128))
    before = m[makerworld.MODEL]
    assert makerworld.clear_corner(m, dict(P1S_BED), 1, False) is None
    m2 = _members(tmp_path, (20, 20))
    assert makerworld.clear_corner(m2, {"bed_exclude_area": []}, 1, False) is None
    assert m[makerworld.MODEL] == before


def test_a_layout_with_no_way_round_is_refused(tmp_path):
    m = _members(tmp_path, (20, 20), (236, 20), (20, 236), (236, 236))
    with pytest.raises(SystemExit, match="whichever way"):
        makerworld.clear_corner(m, dict(P1S_BED), 1, False)


def test_a_prime_tower_in_the_corner_moves_back(tmp_path):
    """Far enough for its brim and ribs, which print about 5 mm outside its x/y:
    colour_knobs' tower, moved to 2 mm past the corner, still printed in it. The
    second tower starts beside the corner and only its brim reaches in."""
    cfg = dict(P1S_BED, wipe_tower_x=["15", "20", "200"], wipe_tower_y=["15", "15", "15"])
    makerworld.clear_corner(_members(tmp_path, (128, 128)), cfg, 1, True)
    assert cfg["wipe_tower_y"] == ["36", "36", "15"]


def test_both_printers_from_print_json_to_a_slice(tmp_parts, tmp_path, monkeypatch, openscad):
    if pp.studio_root() is None:
        pytest.skip("needs Bambu Studio; none installed (see ./cad doctor)")
    import build

    monkeypatch.setattr(build, "_attach_settings", REAL_ATTACH_SETTINGS)
    monkeypatch.setattr(pp, "CACHE", tmp_path / "profiles")
    monkeypatch.setenv("PRINTCAD_NOZZLE_VOLUME", "high flow")
    (tmp_parts / "cube_scad" / "print.json").write_text(json.dumps({
        "process": "0.24mm Standard @BBL P2S",
        "overrides": {"layer_height": "0.24", "outer_wall_speed": ["60", "60"]},
        "filament_overrides": {"textured_plate_temp": ["60"]},
        "height_ranges": {"cube_scad": [{"from": 2, "to": 5, "set": {"wall_loops": "6"}}]}}))
    args = argparse.Namespace(part="cube_scad", printer=None, filament=None, no_build=False)
    assert makerworld.run(args) == 0
    import os
    assert os.environ["PRINTCAD_NOZZLE_VOLUME"] == "high flow", "put back as it was"

    for model, process, filament in (
            ("P2S", "0.24mm Standard @BBL P2S", "Bambu PLA Basic @BBL P2S"),
            ("P1S", "0.24mm Draft @BBL X1C", "Bambu PLA Basic @BBL P1S 0.4 nozzle")):
        with zipfile.ZipFile(build.OUT / "cube_scad" / f"cube_scad_makerworld_{model}.3mf") as z:
            assert "Metadata/printcad.json" not in z.namelist()
            assert "Metadata/layer_config_ranges.xml" in z.namelist(), "the range comes along"
            text = z.read(makerworld.SETTINGS).decode()
        cfg = json.loads(text)
        assert "- printcad" not in text
        assert cfg["print_settings_id"] == process and cfg["filament_settings_id"] == [filament]
        assert cfg["printer_model"] == f"Bambu Lab {model}"
        assert cfg["nozzle_volume_type"] == ["Standard"], "for everyone's printer, not the user's"
        proc, fil, printer = cfg["different_settings_to_system"]
        assert {"outer_wall_speed", "sparse_infill_pattern", "wall_generator"} <= set(proc.split(";"))
        assert "line_width" not in proc.split(";"), "Bambu's own value is not a change"
        assert fil == "textured_plate_temp" and printer == ""
        assert set(cfg["outer_wall_speed"]) == {"60"}
        assert "G28" in cfg["machine_start_gcode"] and len(cfg["machine_start_gcode"]) > 2000


def test_a_filament_needs_one_printer():
    args = argparse.Namespace(part="x", printer=None, filament="SUNLU Silk PLA+", no_build=True)
    with pytest.raises(SystemExit, match="one --printer"):
        makerworld.run(args)

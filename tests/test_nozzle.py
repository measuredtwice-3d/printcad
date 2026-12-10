"""A part on another nozzle: {"nozzle": 0.2} in print.json.

Everything here was 0.4-only until 2026-11-02, when a 0.2 mm nozzle arrived
for the Klbkch bookmark. Two of these would have shipped a bad file:

* Studio's --export-settings resolves only the preset file it is handed, not
  what that file inherits. A 0.2 process keeps its line widths, layer heights,
  shells and walls in a base of its own, and the 0.2 printer inherits the 0.4
  printer's speeds and accelerations, so exported as given a 0.2 part came
  back with 0.4 mm lines, a 0.2 mm first layer over a 0.14 mm maximum, and
  the machine at 500 mm/s and 1000 mm/s2.
* A 0.4 filament preset on a 0.2 machine asks for 22 mm3/s from a hotend
  that melts 2.

And the checks held every part to a 0.4 nozzle's 0.8 mm walls and 0.45 mm
gaps, which is the detail a 0.2 nozzle exists to print.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest
import trimesh

import inspect_mesh
import print_intent
import print_profile
from test_checks import (REAL_ATTACH_SETTINGS, _engraved_plate, _project_settings,
                         _slab_with_fin, _status)

PROJ = Path(__file__).resolve().parent.parent


@pytest.fixture
def bambu():
    if print_profile.profiles_dir() is None:
        pytest.skip("Bambu Studio profiles not installed")
    return print_profile.profiles_dir()


# ---- the checks scale with the nozzle --------------------------------------

def test_a_wall_too_thin_for_0_4_is_fine_for_0_2():
    """0.6 mm is under two 0.4 lines and over two 0.2 lines."""
    r = inspect_mesh.Report()
    inspect_mesh._check_thickness(r, _slab_with_fin(0.6), None)
    assert _status(r, "wall thickness") == inspect_mesh.WARN
    r = inspect_mesh.Report()
    inspect_mesh._check_thickness(r, _slab_with_fin(0.6), None, nozzle=0.2)
    assert _status(r, "wall thickness") == inspect_mesh.PASS
    r = inspect_mesh.Report()
    inspect_mesh._check_thickness(r, _slab_with_fin(0.3), None, nozzle=0.2)
    assert _status(r, "wall thickness") == inspect_mesh.WARN, "0.3 is under 2 x 0.2"


def test_an_engraving_a_0_4_closes_stays_open_on_a_0_2():
    """0.3 mm strokes: shut at 0.4 (limit 0.45), open at 0.2 (limit 0.25)."""
    part = _engraved_plate([(8 + 3 * i, 10, 0.3, 6.0) for i in range(8)])
    r = inspect_mesh.Report()
    inspect_mesh._check_narrow_openings(r, part, None)
    assert _status(r, "narrow openings") == inspect_mesh.WARN
    r = inspect_mesh.Report()
    inspect_mesh._check_narrow_openings(r, part, None, nozzle=0.2)
    assert _status(r, "narrow openings") == inspect_mesh.PASS
    detail = next(c for c in r.checks if c["name"] == "narrow openings")["detail"]
    assert "0.25 mm" in detail, "the limit stated must be the 0.2 nozzle's"


def test_the_checks_read_the_nozzle_from_the_3mf(tmp_path):
    """The file is what prints, so the file says which nozzle to judge for."""
    part = _engraved_plate([(8 + 3 * i, 10, 0.3, 6.0) for i in range(8)])
    f = tmp_path / "part.3mf"
    part.export(f)
    assert inspect_mesh.nozzle_of(f) == inspect_mesh.NOZZLE, "no settings: the stock nozzle"
    with zipfile.ZipFile(f, "a") as z:
        z.writestr("Metadata/project_settings.config",
                   json.dumps({"nozzle_diameter": ["0.2"]}))
    assert inspect_mesh.nozzle_of(f) == 0.2
    report = inspect_mesh.inspect(f)
    assert report.metrics["nozzle_mm"] == 0.2
    assert _status(report, "narrow openings") == inspect_mesh.PASS


# ---- intents and the clamp -------------------------------------------------

def test_every_intent_exists_for_every_nozzle():
    for d, noz in print_intent.NOZZLES.items():
        assert set(noz.presets) == set(print_intent.INTENTS), d
        for intent, p in noz.presets.items():
            lh = float(p["layer_height"])
            assert noz.min_layer <= lh <= noz.max_layer, (d, intent, lh)


def test_the_0_2_intents_keep_the_0_4_shell_thickness():
    """"standard" is the same part whichever nozzle prints it: walls and
    top/bottom shells within a line of the 0.4's millimetres."""
    for intent in print_intent.INTENTS:
        a, b = print_intent.PRESETS[intent], print_intent.PRESETS_02[intent]
        walls_a = int(a["wall_loops"]) * 0.4
        walls_b = int(b["wall_loops"]) * 0.22
        assert abs(walls_a - walls_b) <= 0.22, (intent, walls_a, walls_b)
        for k in ("top_shell_layers", "bottom_shell_layers"):
            ta = int(a[k]) * float(a["layer_height"])
            tb = int(b[k]) * float(b["layer_height"])
            assert abs(ta - tb) <= float(b["layer_height"]), (intent, k, ta, tb)


def test_clamp_uses_the_nozzles_own_limits():
    s, notes = print_intent.clamp_to_machine({"layer_height": "0.2"}, nozzle=0.2)
    assert s["layer_height"] == "0.14" and notes, "0.2 is over a 0.2 nozzle's 0.14"
    s, _ = print_intent.clamp_to_machine({"layer_height": "0.2"})
    assert s["layer_height"] == "0.2", "and still fine at 0.4"
    # 2 mm3/s through a 0.22 x 0.08 line is 113 mm/s.
    s, _ = print_intent.clamp_to_machine(
        {"layer_height": "0.08", "outer_wall_speed": "200"}, volumetric=2.0, nozzle=0.2)
    assert float(s["outer_wall_speed"]) == pytest.approx(2.0 / (0.22 * 0.08), abs=1)


def test_an_unknown_nozzle_is_refused(tmp_parts):
    (tmp_parts / "cube_scad" / "print.json").write_text(json.dumps({"nozzle": 0.3}))
    with pytest.raises(SystemExit, match="0.3 mm nozzle"):
        print_intent.nozzle_of("cube_scad")


# ---- presets ---------------------------------------------------------------

def test_filament_for_picks_the_nozzle_variant(bambu):
    f = print_profile.filament_for
    assert f("Bambu PLA Matte @BBL P2S", 0.4) == "Bambu PLA Matte @BBL P2S"
    assert f("Bambu PLA Matte @BBL P2S", 0.2) == "Bambu PLA Matte @BBL P2S 0.2 nozzle"
    assert f("Bambu PLA Matte @BBL P2S 0.2 nozzle", 0.2) == \
        "Bambu PLA Matte @BBL P2S 0.2 nozzle", "already the variant: unchanged"
    assert f("Bambu PETG HF @BBL P2S 0.4 nozzle", 0.2) == \
        "Bambu PETG HF @BBL P2S 0.2 nozzle", "a 0.4-suffixed name is swapped, not stacked"
    with pytest.raises(print_profile.ProfileUnavailable, match="0.2 mm nozzle variant"):
        f("Bambu PLA Basic @BBL P2S Imaginary", 0.2)


def test_a_0_4_preset_is_handed_to_studio_untouched(bambu, tmp_path):
    """The flattening must be a no-op on every part that already printed."""
    for kind, name in (("machine", print_profile.PRINTER_SETTINGS_ID),
                       ("process", "0.12mm High Quality @BBL P2S")):
        assert print_profile._flatten_nozzle_chain(kind, name, tmp_path) == \
            bambu / kind / f"{name}.json"


def test_a_0_2_preset_carries_its_nozzle_base(bambu, tmp_path):
    proc = json.loads(print_profile._flatten_nozzle_chain(
        "process", "0.08mm High Quality @BBL P2S 0.2 nozzle", tmp_path).read_text())
    assert proc["line_width"] == "0.22" and proc["outer_wall_line_width"] == "0.22"
    assert proc["layer_height"] == "0.08" and proc["initial_layer_print_height"] == "0.1"
    assert proc["outer_wall_speed"][0] == "60", "the leaf still wins over its base"
    assert proc["inherits"] == "fdm_process_single_common", "shared bases stay as at 0.4"

    mach = json.loads(print_profile._flatten_nozzle_chain(
        "machine", print_profile.PRINTERS[0.2], tmp_path).read_text())
    assert mach["nozzle_diameter"] == ["0.2"] and mach["max_layer_height"] == ["0.14"]
    assert "machine_max_speed_x" in mach, "the 0.4 printer file's speeds come along"
    assert mach["inherits"] == "fdm_bbl_3dp_001_common"
    assert "include" not in mach


def test_with_machine_gcode_finds_the_templates_a_0_2_inherits(bambu):
    """No "Bambu Lab P2S 0.2 nozzle template *.json" exists; the 0.2 machine
    includes the 0.4's through its parent."""
    import colours

    cfg = colours.with_machine_gcode({"printer_settings_id": print_profile.PRINTERS[0.2],
                                      "change_filament_gcode": ""})
    assert "M620" in cfg["change_filament_gcode"]
    assert cfg["machine_start_gcode"].strip()


def test_pipeline_end_to_end_on_a_0_2_nozzle(tmp_parts, tmp_path, monkeypatch, openscad, bambu):
    """print.json {"nozzle": 0.2} reaches the file: the 0.2 printer, the 0.2
    process for the intent, and every filament's 0.2 variant."""
    import build

    monkeypatch.setattr(build, "_attach_settings", REAL_ATTACH_SETTINGS)
    (tmp_parts / "cube_scad" / "print.json").write_text(json.dumps(
        {"intent": "quality", "nozzle": 0.2, "filament": "Bambu PLA Matte @BBL P2S"}))
    exported = json.loads((PROJ / "tests" / "fixtures" / "exported_settings.json").read_text())
    seen = {}

    def _export(process, filament, filament2=None, extra=(), printer=None):
        seen.update(process=process, filament=filament, printer=printer)
        cfg = print_profile._corrections(dict(exported))
        cfg["filament_settings_id"] = [filament]
        cfg["nozzle_diameter"] = ["0.2"]
        return cfg

    monkeypatch.setattr(print_profile, "_export_from_studio", _export)
    monkeypatch.setattr(print_profile, "CACHE", tmp_path / "profiles")
    monkeypatch.setattr(print_profile, "studio_fingerprint", lambda: "fp-test")
    threemf = build.build("cube_scad")
    cfg = _project_settings(threemf)

    assert seen["printer"] == "Bambu Lab P2S 0.2 nozzle"
    assert seen["filament"] == "Bambu PLA Matte @BBL P2S 0.2 nozzle"
    assert cfg["printer_settings_id"] == "Bambu Lab P2S 0.2 nozzle"
    assert cfg["print_settings_id"] == \
        "0.08mm High Quality @BBL P2S 0.2 nozzle" + print_profile.PRESET_SUFFIX
    assert cfg["filament_settings_id"] == \
        ["Bambu PLA Matte @BBL P2S 0.2 nozzle" + print_profile.PRESET_SUFFIX]
    assert cfg["layer_height"] == "0.08" and cfg["wall_loops"] == "5"
    assert inspect_mesh.inspect(threemf).metrics["nozzle_mm"] == 0.2


def test_a_long_colour_plan_still_has_a_cache_file_name(tmp_path, monkeypatch, bambu):
    """The Klbkch bookmark's seven 0.2 nozzle presets named a 297-byte cache
    file, and the build died in os.stat: Errno 36, file name too long."""
    calls = []

    def _export(process, filament, filament2=None, extra=(), printer=None):
        calls.append(1)
        return {"filament_settings_id": [filament, *extra]}

    monkeypatch.setattr(print_profile, "_export_from_studio", _export)
    monkeypatch.setattr(print_profile, "CACHE", tmp_path)
    monkeypatch.setattr(print_profile, "studio_fingerprint", lambda: "fp")
    many = ("Bambu PLA Silk+ @BBL P2S", "Bambu PLA Silk @BBL P2S", "Bambu PLA Matte @BBL P2S",
            "Bambu PLA Matte @BBL P2S", "Bambu PLA Basic @BBL P2S", "Bambu PLA Matte @BBL P2S")
    args = ("0.08mm High Quality @BBL P2S 0.2 nozzle", "Bambu PLA Matte @BBL P2S")
    print_profile.base_profile(*args, extra=many, nozzle=0.2)
    print_profile.base_profile(*args, extra=many, nozzle=0.2)
    print_profile.base_profile(*args, extra=many[:-1], nozzle=0.2)
    assert len(calls) == 2, "the same plan hits its cache; a different one does not"
    assert all(len(f.name) <= 255 for f in tmp_path.iterdir())

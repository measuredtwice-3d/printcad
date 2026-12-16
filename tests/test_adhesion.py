"""A part that lifts off the plate: {"adhesion": ...} in print.json.

Three groups, each opt-in because each costs something: fans (Bambu's own
first-layer cooling for PETG, ABS and PAHT-CF, applied to any filament),
first_layer (Bambu's own first-layer line and wall speed, which the export
loses) and brim (outer, at Bambu's own gap, which the export also loses).

The Studio slice runs only with PRINTCAD_STUDIO_TESTS=1.
"""

from __future__ import annotations

import json
import os
import re

import pytest
import trimesh

import inspect_mesh
import print_intent
import print_profile
from test_checks import _pipeline, _project_settings, _status, _write_minimal_3mf


@pytest.fixture
def profiles():
    if print_profile.profiles_dir() is None:
        pytest.skip("Bambu Studio profiles not installed")
    return print_profile.profiles_dir()


def _resolve(tmp_parts, intent: dict):
    (tmp_parts / "cube_scad" / "print.json").write_text(json.dumps(intent))
    return print_intent.resolve("cube_scad")


def test_adhesion_true_is_fans_and_first_layer(tmp_parts, profiles):
    _, overrides, notes, *_ = _resolve(tmp_parts, {"adhesion": True})

    for k, v in print_intent.ADHESION_FANS.items():
        assert overrides[k] == v
    # Bambu's own P2S 0.4 chain; the export carries 0.4 and 105. One speed per
    # extruder variant: two on Studio 2.7, three on 2.9 (E3D High Flow).
    assert overrides["initial_layer_line_width"] == "0.5"
    assert set(overrides["initial_layer_infill_speed"]) == {"50"}
    # 2.9 split first-layer infill into its own width; the export says 0.
    if "initial_layer_infill_line_width" in print_profile.process_preset(print_profile.DEFAULT_PROCESS):
        assert overrides["initial_layer_infill_line_width"] == "0.5"
    assert "brim_type" not in overrides, "a brim has to be cut off; it is asked for by name"
    assert any(n.startswith("adhesion:") for n in notes)


def test_first_layer_follows_the_nozzle(tmp_parts, profiles):
    """A 0.5 mm first-layer line is the 0.4's. Bambu's 0.2 chain draws 0.25."""
    _, overrides, *_ = _resolve(tmp_parts, {"nozzle": 0.2, "adhesion": {"first_layer": True}})

    assert overrides["initial_layer_line_width"] == "0.25"
    assert set(overrides["initial_layer_infill_speed"]) == {"40"}
    assert "close_fan_the_first_x_layers" not in overrides


def test_brim_is_outer_at_bambus_gap(tmp_parts, profiles):
    """The export carries brim_object_gap 0, which fuses a brim to the part."""
    _, wide, *_ = _resolve(tmp_parts, {"adhesion": {"brim": 8}})
    _, default, *_ = _resolve(tmp_parts, {"adhesion": {"brim": True}})

    assert (wide["brim_type"], wide["brim_width"], wide["brim_object_gap"]) == \
        ("outer_only", "8", "0.1")
    assert default["brim_width"] == "5"
    assert print_intent.bad_override_values(wide) == [], "Studio must accept every value"


def test_unknown_groups_and_brim_ears_are_refused(tmp_parts, profiles):
    """Studio's brim_ears draws ears only at hand-placed points, so asking for
    it from a file prints no brim at all -- refused, not passed through."""
    with pytest.raises(SystemExit, match="fanz"):
        _resolve(tmp_parts, {"adhesion": {"fanz": True}})
    with pytest.raises(SystemExit, match="width in mm"):
        _resolve(tmp_parts, {"adhesion": {"brim": "ears"}})


def test_a_parts_own_override_wins_over_adhesion(tmp_parts, profiles):
    _, overrides, *_ = _resolve(tmp_parts, {
        "adhesion": True, "overrides": {"close_fan_the_first_x_layers": ["2"]}})

    assert overrides["close_fan_the_first_x_layers"] == ["2"]


def test_merge_gives_every_slot_a_one_entry_value():
    """A one-entry override is one value for every slot it replaces. Written as
    given on a three-filament part it left slots 2 and 3 short, which is the
    defect that made slot 2 print only at top surfaces."""
    base = {"per_slot": ["1", "1", "1"], "variants": ["50", "50"], "scalar": "a"}
    out = print_intent.merge(base, {
        "per_slot": ["3"], "variants": ["20", "30"], "scalar": "b", "new": ["x"]})

    assert out["per_slot"] == ["3", "3", "3"]
    assert out["variants"] == ["20", "30"], "a list of another length is the part's own"
    assert out["scalar"] == "b" and out["new"] == ["x"]
    assert base["per_slot"] == ["1", "1", "1"], "merge must not write through"


def test_merge_pads_a_two_variant_override_for_studio_29():
    """Studio 2.9 added a third P2S extruder variant (E3D High Flow). A part's
    ["20", "25"] written for 2.7's Standard/High Flow pair would land one entry
    short; it is padded with its last (High Flow) value, as Bambu's presets do.
    A list as long as or longer than the one it replaces is left alone."""
    base = {"speed": ["50", "60", "60"], "pair": ["1", "2"]}
    out = print_intent.merge(base, {"speed": ["20", "25"], "pair": ["3", "4", "5"]})

    assert out["speed"] == ["20", "25", "25"]
    assert out["pair"] == ["3", "4", "5"]


def test_adhesion_reaches_the_file(tmp_parts, tmp_path, monkeypatch, openscad, profiles):
    (tmp_parts / "cube_scad" / "print.json").write_text(json.dumps(
        {"adhesion": {"fans": True, "first_layer": True, "brim": 5}}))

    cfg = _project_settings(_pipeline(tmp_parts, monkeypatch, tmp_path))

    assert cfg["close_fan_the_first_x_layers"] == ["3"]
    assert cfg["first_x_layer_fan_speed"] == ["0"]
    assert cfg["initial_layer_line_width"] == "0.5"
    if "initial_layer_infill_line_width" in cfg:
        assert cfg["initial_layer_infill_line_width"] == "0.5"
    assert (cfg["brim_type"], cfg["brim_width"], cfg["brim_object_gap"]) == \
        ("outer_only", "5", "0.1")


def test_a_declared_outer_brim_settles_the_bed_adhesion_warn(tmp_path):
    """The WARN names a brim as its remedy; a part that has taken it should not
    warn on every check. Studio's auto_brim is its own decision, not a brim."""
    def report():
        r = inspect_mesh.Report()
        r.metrics["bed_contact_mm2"] = 60.0
        r.check("bed adhesion", inspect_mesh.WARN, "only 60 mm2 touches the plate")
        return r

    held = report()
    inspect_mesh.check_brim(held, _write_minimal_3mf(
        tmp_path / "brim.3mf", {"brim_type": "outer_only", "brim_width": "5"}), "post")
    assert _status(held, "bed adhesion") == inspect_mesh.PASS
    detail = next(c for c in held.checks if c["name"] == "bed adhesion")["detail"]
    assert "5 mm outer brim" in detail and "post" in detail

    auto = report()
    inspect_mesh.check_brim(auto, _write_minimal_3mf(
        tmp_path / "auto.3mf", {"brim_type": "auto_brim", "brim_width": "5"}), "post")
    assert _status(auto, "bed adhesion") == inspect_mesh.WARN


def _fans_by_layer(gcode: str) -> dict[int, dict[str, int]]:
    """The part fan and the left aux fan (P10) in force at the end of each
    layer, 1-based, from the first layer change to the end routine."""
    body = gcode.split("; MACHINE_START_GCODE_END", 1)[-1]
    body = body.split("; MACHINE_END_GCODE_START", 1)[0]
    fans, layer, out = {"part": 0, "P10": 0}, 0, {}
    for line in body.splitlines():
        line = line.strip()
        if line.startswith("; CHANGE_LAYER"):
            layer += 1
        m = re.match(r"M106 (?:P1 )?S(\d+(?:\.\d+)?)", line)
        if m:
            fans["part"] = round(float(m.group(1)))
        m = re.match(r"M106 P10 S(\d+(?:\.\d+)?)", line)
        if m:
            fans["P10"] = round(float(m.group(1)))
        if layer:
            out[layer] = dict(fans)
    return out


@pytest.mark.skipif(os.environ.get("PRINTCAD_STUDIO_TESTS") != "1",
                    reason="slices with the Bambu Studio CLI; set PRINTCAD_STUDIO_TESTS=1")
def test_studio_holds_both_fans_off_for_three_layers_in_every_filament(tmp_path):
    """The proof the fans group works: on a two-filament part split at 0.5 mm,
    so the second filament prints from layer 3, the part fan and the left aux
    fan stay off through layer 3 and come on at layer 4, and the first layer is
    drawn in Bambu's 0.5 mm line. The P2S runs its aux fans from its own
    layer_change template, indexed by filament, so slot 2 needs its entry."""
    import colours

    path = tmp_path / "slab.3mf"
    scene = trimesh.Scene()
    scene.add_geometry(trimesh.creation.box(bounds=[[0, 0, 0], [30, 30, 1.6]]),
                       node_name="slab", geom_name="slab")
    scene.export(str(path))
    plan = colours.parse({"filaments": {"grey": "#8E9089", "black": "#161616"},
                          "splits": [{"object": "slab", "above": 0.5, "to": "black"}]},
                         ["slab"])
    adhesion, _ = print_intent._apply_adhesion(
        "slab", True, print_profile.DEFAULT_PROCESS, {})
    cfg = print_intent.merge(
        print_profile.base_profile(extra=(print_profile.DEFAULT_FILAMENT,)), adhesion)
    cfg = colours.widen(cfg, plan)
    assert cfg["close_additional_fan_first_x_layers"] == ["3", "3"]
    print_profile.write_settings(path, cfg)
    colours.apply(path, plan, cfg)

    result, gcode = colours.slice_gcode(path)
    assert result.get("return_code") == 0, result.get("error_string")

    fans = _fans_by_layer(gcode[1])
    for layer in (1, 2, 3):
        assert fans[layer] == {"part": 0, "P10": 0}, f"layer {layer}: {fans[layer]}"
    assert fans[4]["part"] > 0 and fans[4]["P10"] > 0, f"layer 4: {fans[4]}"
    # Without the group, layer 1 is drawn in 0.4 mm lines with one 0.5 among
    # them, so "a 0.5 line exists" would pass either way: no line may be 0.4.
    layer1 = gcode[1].split("; CHANGE_LAYER")[1]
    widths = [float(w) for w in re.findall(r"^; LINE_WIDTH: ([\d.]+)", layer1, re.M)]
    assert widths and min(widths) > 0.49, f"first layer widths {sorted(set(widths))}"

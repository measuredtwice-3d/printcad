"""The settings in a 3MF are Bambu's own, except where printcad says otherwise.

Studio's --export-settings reads only the preset file it is handed, not what it
inherits. Until 2026-12-28 that left about 40 process values in every 0.4 part
at Studio's compiled-in defaults (0.4 mm lines for 0.42 and 0.45, a 0.6 mm top
for 1.0). Nothing caught it, because the values were only ever compared
with our own files.

So these compare with files Studio saved: fixtures/studio_saved/*.json are the
printer and process values of untouched projects saved by the Studio app.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import print_intent
import print_profile as pp

SAVED = Path(__file__).resolve().parent / "fixtures" / "studio_saved"


@pytest.fixture(scope="module")
def real(tmp_path_factory):
    """base_profile through the real Studio, with a cache of its own."""
    if pp.studio_root() is None:
        pytest.skip("needs Bambu Studio; none installed (see ./cad doctor)")
    mp = pytest.MonkeyPatch()
    mp.setattr(pp, "CACHE", tmp_path_factory.mktemp("profiles"))
    mp.setenv("PRINTCAD_NOZZLE_VOLUME", "standard")
    yield pp.base_profile
    mp.undo()


@pytest.mark.parametrize("name", sorted(p.stem for p in SAVED.glob("*.json")))
def test_every_printer_and_process_value_is_the_one_studio_saves(real, name):
    saved = json.loads((SAVED / f"{name}.json").read_text())
    cfg = real(process=saved["print_settings_id"])
    values = {k: v for k, v in saved.items() if not k.endswith("_settings_id")}
    assert len(values) > 250, "the snapshot has lost its values"

    def same(a, b):
        a, b = (v if isinstance(v, list) else [v] for v in (a, b))
        return len(a) == len(b) and all(map(pp._same, a, b))
    wrong = {k: (cfg.get(k), v) for k, v in values.items() if not same(cfg.get(k), v)}
    assert not wrong


def test_line_widths_and_top_thickness_are_bambus(real):
    cfg = real()
    assert (cfg["outer_wall_line_width"], cfg["inner_wall_line_width"]) == ("0.42", "0.45")
    assert float(cfg["top_shell_thickness"]) == 1.0
    assert cfg["initial_layer_line_width"] == "0.5"


def test_a_0_2_part_gets_its_nozzles_values_and_the_shared_ones(real):
    """What _flatten_nozzle_chain was for, now done by the one overlay."""
    cfg = real(process="0.08mm High Quality @BBL P2S 0.2 nozzle", nozzle=0.2)
    assert cfg["line_width"] == "0.22" and cfg["outer_wall_line_width"] == "0.22"
    assert cfg["initial_layer_print_height"] == "0.1"
    assert cfg["outer_wall_speed"][0] == "60", "the leaf still wins over its base"
    assert cfg["max_layer_height"] == ["0.14"]
    assert float(cfg["machine_max_speed_x"][0]) > 500, "the 0.4 printer file's speeds come along"
    assert cfg["brim_object_gap"] == "0.1", "a value only the shared base sets"


def test_the_file_carries_the_printers_own_gcode(real):
    """MakerWorld slices what the file says; the export's start routine is "G28"."""
    cfg = real()
    assert "M620" in cfg["change_filament_gcode"]
    assert len(cfg["machine_start_gcode"]) > 2000


def test_line_width_is_bambus_not_our_own_files(studio_profiles):
    for intent in print_intent.PRESETS.values():
        assert float(pp.process_preset(intent["_process"])["outer_wall_line_width"]) == \
            print_intent.LINE_WIDTH
    for intent in print_intent.PRESETS_02.values():
        assert float(pp.process_preset(intent["_process"])["outer_wall_line_width"]) == \
            print_intent.NOZZLES[0.2].line_width


def test_arachne_is_a_choice_a_part_can_undo(tmp_parts):
    f = tmp_parts / "cube_scad" / "print.json"
    f.write_text("{}")
    assert print_intent.resolve("cube_scad")[1]["wall_generator"] == "arachne"
    f.write_text(json.dumps({"overrides": {"wall_generator": "classic"}}))
    assert print_intent.resolve("cube_scad")[1]["wall_generator"] == "classic"


def test_same_knows_studios_spellings():
    assert pp._same("1.0", "1") and pp._same("0X0", "0x0") and pp._same("0.5x0.5", "0.5,0.5")
    assert not pp._same("0.4", "0.42") and not pp._same("grid", "gyroid")


def test_an_overlay_keeps_shape_and_studios_spelling(monkeypatch):
    monkeypatch.setattr(pp, "machine_preset", lambda n: {"max_layer_height": "0.28", "retired": "1"})
    monkeypatch.setattr(pp, "process_preset", lambda n: {
        "line_width": "0.42", "depth": "2.0", "pct": "45.0", "gap": "50%", "name": "x"})
    raw = {"max_layer_height": ["0"], "line_width": "0.4", "depth": "2", "pct": "45%",
           "gap": "50", "untouched": "7"}
    out = pp._apply_bases(raw, "m", "p")
    assert out == {"max_layer_height": ["0.28"], "line_width": "0.42", "depth": "2",
                   "pct": "45%", "gap": "50%", "untouched": "7"}
    assert raw["line_width"] == "0.4", "must not change its input"


# ---- third-party filaments and the P1S -------------------------------------

def test_third_party_presets_are_found_in_their_folders(studio_profiles):
    f = pp.preset_file("filament", "SUNLU Silk PLA+ @BBL X1C")
    assert f is not None and f.parent.name == "SUNLU"
    assert pp.filament_preset("SUNLU Silk PLA+ @BBL X1C")["filament_max_volumetric_speed"]
    assert pp.preset_file("filament", "No Such Filament") is None


def test_a_filament_for_another_printer_is_refused(real):
    """Studio would swap it for one of its own when the file is opened."""
    with pytest.raises(pp.ProfileUnavailable, match="not made for Bambu Lab P2S"):
        real(filament="SUNLU Silk PLA+ @BBL X1C")


@pytest.mark.parametrize("want, got", [
    ("0.20mm Standard @BBL P2S", "0.20mm Standard @BBL X1C"),
    ("0.12mm High Quality @BBL P2S", "0.12mm High Quality @BBL X1C"),
    ("0.24mm Standard @BBL P2S", "0.24mm Draft @BBL X1C"),
])
def test_the_p1s_process_for_a_p2s_one(studio_profiles, want, got):
    assert pp.process_on(want, "Bambu Lab P1S 0.4 nozzle") == got


def test_every_intent_has_a_p1s_process_of_its_layer_height(studio_profiles):
    for d, noz in print_intent.NOZZLES.items():
        for intent in noz.presets.values():
            p = pp.process_on(intent["_process"], pp.printer_preset("P1S", d))
            assert float(pp.process_preset(p)["layer_height"]) == float(intent["layer_height"])


def test_the_p1s_filament_is_the_one_made_for_it(studio_profiles):
    on = lambda n: pp.filament_on(n, "Bambu Lab P1S 0.4 nozzle")  # noqa: E731
    assert on("Bambu PLA Basic @BBL P2S") == "Bambu PLA Basic @BBL P1S 0.4 nozzle"
    assert on("SUNLU Silk PLA+") == "SUNLU Silk PLA+ @BBL X1C"
    with pytest.raises(pp.ProfileUnavailable, match="ships no"):
        on("Unobtainium @BBL P2S")


def test_a_p1s_profile_is_a_p1s_throughout(real):
    cfg = real(process="0.24mm Standard @BBL P2S", filament="SUNLU Silk PLA+", model="P1S")
    assert cfg["printer_model"] == "Bambu Lab P1S"
    assert cfg["printer_settings_id"] == "Bambu Lab P1S 0.4 nozzle"
    assert cfg["printable_height"] == "250"
    assert cfg["bed_exclude_area"] == ["0x0", "18x0", "18x28", "0x28"]
    assert cfg["nozzle_temperature"] == ["230"]
    assert "P1S" in cfg["machine_start_gcode"]

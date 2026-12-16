"""Regression tests for lib/colours.py: multi-colour parts written into the 3MF.

Every rule here was learned by slicing printcad-built 3MFs with the Bambu
Studio CLI and reading the G-code (parts/spirit_box/NOTES.md). Most failures
on the way were silent -- a file that sliced, in the wrong colours -- so each
rule gets a test that pins it.

The Studio round trip itself is slow (a minute or two) and needs Studio
installed; it runs only with PRINTCAD_STUDIO_TESTS=1.
"""

from __future__ import annotations

import json
import os
import re
import zipfile

import numpy as np
import pytest
import trimesh

import colours
from test_checks import _pipeline


# ---- formats read off Bambu's own files ------------------------------------

def test_paint_codes_match_bambus_files():
    """The spirit box download carries "4", "8" and "0C" on whole triangles;
    blender-3mf-repair decodes "0C", "1C", ... as filaments 3, 4, ..."""
    assert [colours.paint_code(s) for s in (1, 2, 3, 4, 5)] == ["4", "8", "0C", "1C", "2C"]


def test_plate_grid_matches_a_five_plate_project():
    """tarot_cards_70x131.3mf: five plates, three columns, a fifth of a bed
    apart; every object in it lands inside the plate this predicts."""
    want = {1: (0, 0), 2: (307.2, 0), 3: (614.4, 0), 4: (0, -307.2), 5: (307.2, -307.2)}
    for p, (x, y) in want.items():
        assert colours.plate_origin(p, 5, 256, 256) == pytest.approx((x, y))
    # Three plates are two columns wide: the third goes under the first.
    assert colours.plate_origin(3, 3, 256, 256) == pytest.approx((0, -307.2))


# ---- the plan --------------------------------------------------------------

OBJECTS = ["front", "dial", "bar"]
GOOD = {"filaments": {"grey": "#8E9089", "orange": "#F98C36", "black": "#161616"},
        "objects": {"bar": "orange"}, "plates": {"dial": 2, "bar": 3},
        "splits": [{"object": "dial", "above": 2.2, "to": "black"}]}


def test_a_good_plan_parses():
    plan = colours.parse(GOOD, OBJECTS)
    assert plan.n == 3 and plan.n_plates == 3
    assert plan.objects == {"bar": 2}
    assert plan.splits == [{"object": "dial", "above": 2.2, "slot": 3}]
    assert colours.mixes(plan)


@pytest.mark.parametrize("change, message", [
    ({"filaments": {f"f{i}": "#000000" for i in range(17)}}, "at most 16"),
    # Five filaments on one plate: more than one AMS holds.
    ({"filaments": {"grey": "#8E9089", "orange": "#F98C36", "black": "#161616",
                    "red": "#C12E1F", "green": "#61C680"},
      "objects": {"dial": "green", "bar": "red"}, "plates": {},
      "splits": [{"object": "dial", "above": 2.2, "to": "black"}],
      "paint": [{"object": "front", "filament": "orange", "boxes": [[0, 0, 0, 1, 1, 1]]}]},
     "one AMS holds 4"),
    ({"assemble": {"front": ["dial", "bar"]}}, "already an object"),
    ({"assemble": {"g": ["dial"]}}, "two or more"),
    ({"assemble": {"g": ["front", "bar"]}}, "different plates"),
    ({"assemble": {"g": ["front", "dial"]}}, "also split"),
    ({"filaments": {"grey": "grey"}}, "#RRGGBB"),
    ({"objects": {"bar": "purple"}}, "no filament named"),
    ({"objects": {"lid": "orange"}}, "not one of"),
    ({"plates": {"dial": 3, "bar": 3}}, "numbered 1..n"),
    ({"splits": [{"object": "dial", "above": 0, "to": "black"}]}, "above the bed"),
    ({"splits": [{"object": "dial", "above": 1, "to": "black"},
                 {"object": "dial", "above": 2, "to": "orange"}]}, "split twice"),
    ({"changes": [{"object": "dial", "above": 2.2, "to": "black"}]}, "not supported"),
    ({"paint": [{"object": "dial", "filament": "orange", "boxes": [[0, 0, 0, 1, 1, 1]]}]},
     "both split and painted"),
])
def test_a_bad_plan_says_what_is_wrong(change, message):
    block = {**GOOD, **change}
    with pytest.raises(SystemExit, match=message):
        colours.parse(block, OBJECTS)


def test_more_than_four_filaments_across_plates_is_fine():
    """Four per plate is the AMS; a project may name more, swapped between plates."""
    plan = colours.parse({
        "filaments": {"grey": "#8E9089", "orange": "#F98C36", "black": "#161616",
                      "red": "#C12E1F", "green": "#61C680"},
        "objects": {"dial": "red", "bar": "green"}, "plates": {"dial": 2, "bar": 3}},
        OBJECTS)
    assert plan.n == 5
    assert plan.plate_slots() == {1: {1}, 2: {4}, 3: {5}}


def test_a_filament_can_name_its_own_preset():
    plan = colours.parse({"filaments": {
        "black": "#000000",
        "gold": {"colour": "#F4A925", "preset": "Bambu PLA Silk+ @BBL P2S"}}}, OBJECTS)
    assert plan.colours == ["#000000", "#F4A925"]
    assert plan.preset_list("Bambu PLA Matte @BBL P2S") == [
        "Bambu PLA Matte @BBL P2S", "Bambu PLA Silk+ @BBL P2S"]


def test_per_layer_changes_are_refused_with_the_reason():
    """Bambu applies a per-layer change only to plates whose objects each print
    in one filament, and to everything on the plate: a painted or split object
    loses it (the painted spirit box dial printed no black at all). The plan
    refuses them and points at splits, which colour one object by geometry."""
    with pytest.raises(SystemExit, match="use 'splits'"):
        colours.parse({**GOOD, "changes": []}, OBJECTS)


# ---- the settings ----------------------------------------------------------

def _export_like(n_slots_resolved: int) -> dict:
    """The shape of a Studio export: some per-filament keys resolved for every
    slot, most left one entry long; per-hotend-variant keys two long."""
    return {
        "filament_settings_id": ["PLA - printcad"] * n_slots_resolved,
        "nozzle_temperature": ["220"] * n_slots_resolved,
        "hot_plate_temp": ["45"],                 # per filament, left short
        "filament_printable": ["3"],              # newer than any reference project
        "fan_max_speed": ["100"],                 # per filament, left short
        "filament_self_index": [str(i + 1) for i in range(n_slots_resolved)],
        "nozzle_diameter": ["0.4"],               # per NOZZLE: must stay one long
        "outer_wall_speed": ["200", "500"],       # per hotend variant
        "flush_volumes_matrix": ["0", "280"] * 8,  # Studio's fixed 4 x 4
        "wipe_tower_x": ["15"], "wipe_tower_y": ["220"],
        "enable_prime_tower": "0",
    }


def test_widen_says_n_filaments_everywhere_studio_reads_per_filament():
    """A three-slot project whose per-filament keys were one entry long did not
    slice at all ("Failed slicing the model")."""
    plan = colours.parse(GOOD, OBJECTS)
    cfg = colours.widen(_export_like(3), plan)
    for k in ("filament_settings_id", "nozzle_temperature", "hot_plate_temp", "fan_max_speed",
              "filament_printable"):
        assert len(cfg[k]) == 3, k
    assert cfg["filament_self_index"] == ["1", "2", "3"], "Studio's own per-slot values kept"
    assert cfg["nozzle_diameter"] == ["0.4"], "a per-nozzle key widened declares nozzles"
    assert cfg["outer_wall_speed"] == ["200", "500"]
    assert cfg["filament_colour"] == ["#8E9089", "#F98C36", "#161616"]
    assert cfg["filament_map"] == ["1", "1", "1"], "a P2S has one nozzle"
    m = cfg["flush_volumes_matrix"]
    assert len(m) == 9 and [m[i * 3 + i] for i in range(3)] == ["0", "0", "0"]
    assert cfg["enable_prime_tower"] == "1"
    assert len(cfg["wipe_tower_x"]) == 3, "one prime tower position per plate"


# ---- the 3MF ---------------------------------------------------------------

def _three_object_3mf(tmp_path):
    a = trimesh.creation.box(bounds=[[-30, -10, 0], [-10, 10, 10]])
    b = trimesh.creation.box(bounds=[[10, -10, 0], [30, 10, 10]])
    c = trimesh.creation.box(bounds=[[-15, 30, 0], [15, 60, 3.2]])
    scene = trimesh.Scene()
    for n, m in (("A", a), ("B", b), ("C", c)):
        scene.add_geometry(m, node_name=n, geom_name=n)
    path = tmp_path / "part.3mf"
    scene.export(str(path))
    cfg = {"printable_area": ["0x0", "256x0", "256x256", "0x256"], "layer_height": "0.2",
           "initial_layer_print_height": "0.2", "prime_tower_width": "35",
           "wipe_tower_x": ["15"], "wipe_tower_y": ["220"]}
    with zipfile.ZipFile(path) as z:
        members = {n: z.read(n) for n in z.namelist()}
    members["Metadata/project_settings.config"] = json.dumps(cfg).encode()
    with zipfile.ZipFile(path, "w") as z:
        for n, d in members.items():
            z.writestr(n, d)
    plan = colours.parse({
        "filaments": {"grey": "#8E9089", "orange": "#F98C36", "black": "#161616"},
        "objects": {"B": "orange"}, "plates": {"C": 2},
        "splits": [{"object": "C", "above": 2.2, "to": "black"}],
        "paint": [{"object": "A", "filament": "orange", "facing": "up",
                   "boxes": [[-31, -11, 9.9, -9, 11, 10.1]]}]}, ["A", "B", "C"])
    return path, plan, cfg


def test_apply_writes_filaments_plates_split_and_paint(tmp_path):
    path, plan, cfg = _three_object_3mf(tmp_path)
    done = colours.apply(path, plan, cfg)
    with zipfile.ZipFile(path) as z:
        xml = z.read("3D/3dmodel.model").decode()
        ms = z.read("Metadata/model_settings.config").decode()
        settings = json.loads(z.read("Metadata/project_settings.config"))

    # each object's filament, and the plates
    assert re.search(r'value="B"/>\s*<metadata key="extruder" value="2"/>', ms)
    plates = re.findall(r"<plate>(.*?)</plate>", ms, re.S)
    assert len(plates) == 2
    assert "plater_id\" value=\"2\"" in plates[1]

    # C is now two parts of one object, the upper in black (slot 3)
    assert re.search(r'<part id="\d+" subtype="normal_part">\s*<metadata key="name" value="C black"/>'
                     r'\s*<metadata key="extruder" value="3"/>', ms)
    assert "<components>" in xml
    sc = trimesh.load(str(path), force="scene")
    lo, hi = sc.geometry["C"], sc.geometry["C black"]
    assert lo.is_watertight and hi.is_watertight
    assert lo.bounds[1][2] == pytest.approx(2.2) and hi.bounds[0][2] == pytest.approx(2.2)

    # A's top faces painted orange (slot 2 = "8"), nothing else
    assert done["painted"]["A"] == len(re.findall(r'paint_color="8"', xml)) > 0
    assert 'paint_color="0C"' not in xml

    # C's plate: its item moved to plate 2 and centred there
    items = {m.group(1): [float(v) for v in m.group(2).split()]
             for m in re.finditer(r'<item [^>]*?objectid="(\d+)"[^>]*?transform="([^"]+)"', xml)}
    c_id = re.search(r'<object id="(\d+)" name="C"[^>]*><components>', xml).group(1)
    ox, oy = colours.plate_origin(2, 2, 256, 256)
    # C's mesh is centred at (0, 45) and its item started untransformed: the
    # group's centre lands on plate 2's centre whatever frame it came in.
    assert items[c_id][9] == pytest.approx(ox + 128 - 0, abs=1e-3), "C's group centre to plate 2's centre"
    assert items[c_id][10] == pytest.approx(oy + 128 - 45, abs=1e-3)

    # one prime tower per plate, in front, clear of the objects
    assert len(settings["wipe_tower_x"]) == 2 and settings["wipe_tower_y"] == ["15", "15"]


def test_assemble_makes_one_object_of_parts(tmp_path):
    """An inlay: A and B as the parts of one object "AB", each in its own
    filament, with one build item between them. As two objects, a part laid
    on another reads to the slicer as an unsupported overhang."""
    path, _, cfg = _three_object_3mf(tmp_path)
    plan = colours.parse({
        "filaments": {"grey": "#8E9089", "orange": "#F98C36"},
        "objects": {"B": "orange"}, "plates": {"C": 2},
        "assemble": {"AB": ["A", "B"]}}, ["A", "B", "C"])
    colours.apply(path, plan, cfg)
    with zipfile.ZipFile(path) as z:
        xml = z.read("3D/3dmodel.model").decode()
        ms = z.read("Metadata/model_settings.config").decode()
    ids = dict((n, i) for i, n in re.findall(r'<object id="(\d+)" name="([^"]+)"', xml))
    group = re.search(rf'<object id="{ids["AB"]}"[^>]*><components>(.*?)</components>', xml).group(1)
    assert sorted(re.findall(r'objectid="(\d+)"', group)) == sorted([ids["A"], ids["B"]])
    items = re.findall(r'<item [^>]*?objectid="(\d+)"', xml)
    assert ids["AB"] in items and ids["A"] not in items and ids["B"] not in items
    ab = re.search(r'<object id="\d+">\s*<metadata key="name" value="AB"/>(.*?)</object>', ms, re.S)
    assert ab, "AB is listed as one object"
    assert re.search(r'value="A"/>\s*<metadata key="extruder" value="1"/>', ab.group(1))
    assert re.search(r'value="B"/>\s*<metadata key="extruder" value="2"/>', ab.group(1))
    assert 'value="A"/>' not in ms.replace(ab.group(0), "")
    sc = trimesh.load(str(path), force="scene")
    assert {"A", "B", "C"} <= set(sc.geometry)


def test_a_split_that_misses_the_object_is_refused(tmp_path):
    path, plan, cfg = _three_object_3mf(tmp_path)
    plan.splits[0]["above"] = 5.0          # C is 3.2 mm tall
    with pytest.raises(SystemExit, match="outside it"):
        colours.apply(path, plan, cfg)


def test_paint_that_selects_nothing_is_refused(tmp_path):
    path, plan, cfg = _three_object_3mf(tmp_path)
    plan.paint[0]["boxes"] = [[100, 100, 100, 101, 101, 101]]
    with pytest.raises(SystemExit, match="selected no triangles"):
        colours.apply(path, plan, cfg)


def _surface_plan(tmp_path, patch):
    stl = tmp_path / "patch.stl"
    patch.export(str(stl))
    return colours.parse({
        "filaments": {"grey": "#8E9089", "orange": "#F98C36"},
        "paint": [{"object": "A", "filament": "orange", "surface": str(stl)}]}, ["A", "B", "C"])


def test_paint_by_surface_patch_paints_exactly_the_patch(tmp_path):
    """A spot on a curved cap is no box: paint follows a patch cut from the
    part's own surface (parts/halloween_mushroom). Here, A's +X face."""
    path, _, cfg = _three_object_3mf(tmp_path)
    a = trimesh.creation.box(bounds=[[-30, -10, 0], [-10, 10, 10]])
    face = a.submesh([np.where(a.face_normals[:, 0] > 0.99)[0]], append=True)
    plan = _surface_plan(tmp_path, face)
    done = colours.apply(path, plan, cfg)
    with zipfile.ZipFile(path) as z:
        xml = z.read("3D/3dmodel.model").decode()
    block = re.search(r'<object id="\d+" name="A".*?</object>', xml, re.S).group(0)
    verts = np.array(re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', block), float)
    painted = [verts[[int(v) for v in t]] for t in
               re.findall(r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"\s+paint_color="8"', block)]
    assert done["painted"]["A"] == len(painted) == 2
    assert all(np.allclose(t[:, 0], -10) for t in painted), "only the +X face, nothing beside it"


def test_paint_by_surface_follows_a_moved_copy(tmp_path):
    """B is A moved 40 mm in x. A's +X face, offset by 40, paints B's."""
    path, _, cfg = _three_object_3mf(tmp_path)
    a = trimesh.creation.box(bounds=[[-30, -10, 0], [-10, 10, 10]])
    face = a.submesh([np.where(a.face_normals[:, 0] > 0.99)[0]], append=True)
    stl = tmp_path / "patch.stl"
    face.export(str(stl))
    plan = colours.parse({
        "filaments": {"grey": "#8E9089", "orange": "#F98C36"},
        "paint": [{"object": "B", "filament": "orange", "surface": str(stl),
                   "offset": [40, 0, 0]}]}, ["A", "B", "C"])
    done = colours.apply(path, plan, cfg)
    assert done["painted"]["B"] == 2
    plan.paint[0]["offset"] = [0, 0, 0]
    path, _, cfg = _three_object_3mf(tmp_path)
    with pytest.raises(SystemExit, match="selected no triangles"):
        colours.apply(path, plan, cfg)


def test_paint_by_a_surface_that_misses_is_refused(tmp_path):
    path, _, cfg = _three_object_3mf(tmp_path)
    plan = _surface_plan(tmp_path, trimesh.creation.box(bounds=[[100, 100, 100], [101, 101, 101]]))
    with pytest.raises(SystemExit, match="selected no triangles"):
        colours.apply(path, plan, cfg)


def test_paint_needs_boxes_or_a_surface():
    with pytest.raises(SystemExit, match="or a surface"):
        colours.parse({"filaments": {"grey": "#8E9089", "orange": "#F98C36"},
                       "paint": [{"object": "A", "filament": "orange"}]}, ["A"])


# ---- reading a slice back --------------------------------------------------

GCODE = """; total filament weight [g] : 14.06,7.33,6.41
; filament: 1,3
; model printing time: 41m 2s; total estimated time: 47m 10s
M620 S0A   ; the start routine's first load, before any layer
; Z_HEIGHT: 0.2
; Z_HEIGHT: 2.2
; Z_HEIGHT: 2.4
M620 S2A
; Z_HEIGHT: 3.2
M620 S255
"""


def test_gcode_summary_reads_a_p2s_plate():
    s = colours.gcode_summary(GCODE)
    assert s == {"used": [1, 3], "switches": [(2.4, 3)], "time": "47m 10s", "grams": 27.8}


def test_object_overrides_go_in_that_objects_block(tmp_path):
    """Per-object process values, as Bambu-saved projects carry them: scalar
    <metadata> in the object's own model_settings block (the Klbkch bookmark's
    frame prints slower than its inserts). A key the profile lacks is refused:
    Studio would drop it without a word."""
    path, _, cfg = _three_object_3mf(tmp_path)
    cfg = {**cfg, "outer_wall_speed": ["200", "200"]}
    plan = colours.parse({"filaments": {"grey": "#8E9089", "orange": "#F98C36"},
                          "objects": {"B": "orange"}, "assemble": {"AB": ["A", "B"]}},
                         ["A", "B", "C"])
    plan.settings = {"AB": {"outer_wall_speed": "25"}}
    colours.apply(path, plan, cfg)
    with zipfile.ZipFile(path) as z:
        ms = z.read("Metadata/model_settings.config").decode()
    ab = re.search(r'<object id="\d+">\s*<metadata key="name" value="AB"/>(.*?)</object>', ms, re.S)
    assert '<metadata key="outer_wall_speed" value="25"/>' in ab.group(1)
    assert ms.count("outer_wall_speed") == 1, "only AB is slowed"

    path, _, cfg = _three_object_3mf(tmp_path)
    plan.settings = {"AB": {"outer_wal_speed": "25"}}
    with pytest.raises(SystemExit, match="not a key"):
        colours.apply(path, plan, cfg)


def test_first_layer_speeds_are_refused_per_object(tmp_path):
    """Sliced: the Klbkch frame's per-object walls, top and infill speeds all
    applied, and its first layer stayed at the plate's 50/105 mm/s. Studio
    prints the first layer plate-wide, so a per-object value would be a
    setting that silently never applies."""
    part = tmp_path / "p"
    part.mkdir()
    (part / "print.json").write_text(json.dumps({
        "colours": {"filaments": {"grey": "#8E9089"}},
        "object_overrides": {"A": {"initial_layer_speed": "15"}}}))
    with pytest.raises(SystemExit, match="first-layer"):
        colours.load(part, ["A", "B"])


def test_compare_names_each_way_a_slice_can_be_wrong():
    plan = colours.parse(GOOD, OBJECTS)
    cfg = {"layer_height": "0.2", "initial_layer_print_height": "0.2"}
    good = {1: {"used": [1], "switches": []}, 2: {"used": [1, 3], "switches": [(2.4, 3)]},
            3: {"used": [2], "switches": []}}
    assert colours.compare(plan, cfg, good) == []
    late = {**good, 2: {"used": [1, 3], "switches": [(3.2, 3)]}}
    assert "at 3.2 mm, planned 2.4 mm" in colours.compare(plan, cfg, late)[0]
    dropped = {**good, 2: {"used": [1], "switches": []}}
    assert any("never switches to black" in p for p in colours.compare(plan, cfg, dropped))
    assert any("plate 3 was not sliced" in p for p in colours.compare(plan, cfg, {1: good[1], 2: good[2]}))


# ---- end to end ------------------------------------------------------------

def test_pipeline_builds_a_colour_part(studio_profiles, tmp_parts, monkeypatch, tmp_path):
    """Through build.py with only Studio stubbed: the profile is asked for
    every slot, widened, and the plan lands in the 3MF."""
    part = tmp_parts / "colour_pair"
    part.mkdir()
    (part / "base.scad").write_text("cube([20, 20, 10]);\n")
    (part / "badge.scad").write_text("translate([30, 0, 0]) cube([20, 20, 3.2]);\n")
    (part / "part.json").write_text(json.dumps({"objects": [
        {"name": "base", "source": "base.scad"}, {"name": "badge", "source": "badge.scad"}]}))
    (part / "print.json").write_text(json.dumps({"intent": "standard", "colours": {
        "filaments": {"grey": "#8E9089", "orange": "#F98C36", "black": "#161616"},
        "plates": {"badge": 2},
        "splits": [{"object": "badge", "above": 2.2, "to": "black"}]}}))
    threemf = _pipeline(tmp_parts, monkeypatch, tmp_path, name="colour_pair")
    with zipfile.ZipFile(threemf) as z:
        settings = json.loads(z.read("Metadata/project_settings.config"))
        ms = z.read("Metadata/model_settings.config").decode()
    assert len(settings["filament_settings_id"]) == 3
    assert settings["filament_colour"] == ["#8E9089", "#F98C36", "#161616"]
    assert ms.count("<plate>") == 2 and 'value="badge black"' in ms


@pytest.mark.skipif(os.environ.get("PRINTCAD_STUDIO_TESTS") != "1",
                    reason="slices with the Bambu Studio CLI; set PRINTCAD_STUDIO_TESTS=1")
def test_studio_slices_a_split_with_one_switch_at_the_split(tmp_path):
    """The proof the module exists for: Studio prints the part below a split
    in one filament and above it in another, switching once, on the first
    layer above the split."""
    import print_profile

    path = tmp_path / "split.3mf"
    slab = trimesh.creation.box(bounds=[[0, 0, 0], [30, 30, 3.2]])
    scene = trimesh.Scene()
    scene.add_geometry(slab, node_name="slab", geom_name="slab")
    scene.export(str(path))
    plan = colours.parse({"filaments": {"grey": "#8E9089", "black": "#161616"},
                          "splits": [{"object": "slab", "above": 2.2, "to": "black"}]}, ["slab"])
    cfg = colours.widen(print_profile.base_profile(extra=(print_profile.DEFAULT_FILAMENT,)), plan)
    print_profile.write_settings(path, cfg)
    colours.apply(path, plan, cfg)
    result, plates = colours.slice_with_studio(path)
    assert result.get("return_code") == 0, result.get("error_string")
    assert colours.compare(plan, cfg, plates) == []


def test_an_assembled_object_is_checked_as_one_solid(tmp_path):
    """parts/WanderingInn-bookmark-klbkch: eleven parts face to face made
    every colour boundary two coincident rings, and the checks that section
    the whole part spent 405 of 419 s nesting them. The parts of one object
    print as one solid, so that is what the whole-part checks measure."""
    import inspect_mesh

    base = trimesh.creation.box(bounds=[[0, 0, 0.44], [30, 20, 2.0]])
    inlay_a = trimesh.creation.box(bounds=[[0, 0, 0], [15, 20, 0.44]])
    inlay_b = trimesh.creation.box(bounds=[[15, 0, 0], [30, 20, 0.44]])
    other = trimesh.creation.box(bounds=[[50, 0, 0], [60, 10, 5]])
    scene = trimesh.Scene()
    for n, m in (("base", base), ("a", inlay_a), ("b", inlay_b), ("other", other)):
        scene.add_geometry(m, node_name=n, geom_name=n)
    path = tmp_path / "part.3mf"
    scene.export(str(path))
    cfg = {"printable_area": ["0x0", "256x0", "256x256", "0x256"], "layer_height": "0.2",
           "initial_layer_print_height": "0.2", "prime_tower_width": "35",
           "wipe_tower_x": ["15"], "wipe_tower_y": ["220"]}
    plan = colours.parse({"filaments": {"grey": "#8E9089", "orange": "#F98C36"},
                          "objects": {"a": "orange"},
                          "assemble": {"insert": ["base", "a", "b"]}},
                         ["base", "a", "b", "other"])
    colours.apply(path, plan, cfg)
    sc = trimesh.load(str(path))
    solids = inspect_mesh._printed_solids(path, list(sc.geometry.items()))
    assert len(solids) == 2, "the three parts merge; 'other' stays itself"
    merged = max(solids, key=lambda m: m.volume)
    assert merged.is_watertight
    assert merged.volume == pytest.approx(30 * 20 * 2.0, rel=1e-6)
    r = inspect_mesh.inspect(path)
    assert not any(c["name"] == "wall thickness" and c["status"] != inspect_mesh.PASS
                   for c in r.checks), "the 0.44 mm inlay layers are not walls"


def test_plate_groups_land_on_their_plates_whatever_the_model_frame(tmp_path):
    """A colour plan's plate moves used to assume print_profile had added
    exactly bed/2 to an origin-centred part. Once the whole part is centred by
    its bounding box (a remix sits with its corner on the origin), each group
    must still land centred on its own plate, so the move is measured from
    where the group actually is."""
    import print_profile

    a = trimesh.creation.box(bounds=[[0, 0, 0], [140, 60, 10]])        # remix-style frame
    b = trimesh.creation.box(bounds=[[150, 70, 0], [200, 120, 10]])
    scene = trimesh.Scene()
    for n, m in (("A", a), ("B", b)):
        scene.add_geometry(m, node_name=n, geom_name=n)
    path = tmp_path / "part.3mf"
    scene.export(str(path))
    cfg = {"printable_area": ["0x0", "256x0", "256x256", "0x256"], "layer_height": "0.2",
           "initial_layer_print_height": "0.2", "wipe_tower_x": ["15"], "wipe_tower_y": ["220"]}
    with zipfile.ZipFile(path) as z:
        members = {n: z.read(n) for n in z.namelist()}
    xml = members["3D/3dmodel.model"].decode()
    if 'transform="' not in xml:
        xml = re.sub(r"(<item\b[^>]*?)(/?>)", r'\1 transform="1 0 0 0 1 0 0 0 1 0 0 0"\2', xml)
    members["3D/3dmodel.model"] = print_profile._centre_on_plate(xml, 256, 256).encode()
    members["Metadata/project_settings.config"] = json.dumps(cfg).encode()
    with zipfile.ZipFile(path, "w") as z:
        for n, d in members.items():
            z.writestr(n, d)
    plan = colours.parse({"filaments": {"grey": "#8E9089", "orange": "#F98C36"},
                          "objects": {"B": "orange"}, "plates": {"B": 2}}, ["A", "B"])
    colours.apply(path, plan, cfg)
    xml = zipfile.ZipFile(path).read("3D/3dmodel.model").decode()
    ids = {n: i for i, n in re.findall(r'<object id="(\d+)" name="([^"]+)"', xml)}
    for name, plate in (("A", 1), ("B", 2)):
        ox, oy = colours.plate_origin(plate, 2, 256, 256)
        x0, x1, y0, y1 = print_profile.item_bounds(xml, {ids[name]})
        assert ox <= x0 and x1 <= ox + 256 and oy <= y0 and y1 <= oy + 256, (
            f"{name} must sit wholly on plate {plate}: x {x0:.1f}..{x1:.1f} y {y0:.1f}..{y1:.1f}")
        assert (x0 + x1) / 2 == pytest.approx(ox + 128) and (y0 + y1) / 2 == pytest.approx(oy + 128)

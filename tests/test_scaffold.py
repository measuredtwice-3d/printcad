"""Regression tests for lib/scaffold.py and lib/objectfile.py.

Every case here is a real defect that shipped. These two modules exist to stop
a measurement being retyped: a bound retyped into a part, an object's profile
retyped into a gauge and into two specs. Both cost rebuilds.

Run with:  ./cad test
"""

from __future__ import annotations

import argparse
import json

import numpy as np
import pytest
import trimesh

import build  # noqa: E402  (lib/ is on sys.path via conftest.py)
import objectfile  # noqa: E402
import scaffold  # noqa: E402


def _args(name, **kw):
    return argparse.Namespace(
        name=name, remix=kw.get("remix"), engine=kw.get("engine", "scad"),
        force=kw.get("force", False))


def _box_stl(path, size=(31.4159, 17.2, 5.5), at=(2.5, -7.25, 0.0)):
    """A box at an awkward offset with unroundable extents — the whole point is
    that its bounds do not survive being written to 2 dp."""
    mesh = trimesh.creation.box(extents=size)
    mesh.apply_translation(np.array(at) + np.array(size) / 2.0)
    mesh.export(str(path))
    return mesh


def test_scaffold_remix_writes_exact_bounds(tmp_parts, tmp_path):
    """upper_stretcher: "91.72" written for a true 91.71629333 put the clip
    planes microns off the reference's real walls, OpenSCAD bridged the sliver
    with degenerate triangles, and it cost three rebuilds. The scaffold writes
    repr(float), never a rounded number, so nobody retypes a bound again."""
    src = tmp_path / "download.stl"
    source = _box_stl(src)

    assert scaffold.run(_args("demo", remix=src)) == 0

    part = build.PARTS / "demo"
    bounds = (part / "ref_bounds.scad").read_text()
    # Against the BAKED mesh, not the in-memory one: STL stores float32, so a
    # 9.95 written out reads back as 9.949999809265137. The part imports the
    # baked file, so that is the number its clip planes have to agree with --
    # and it is exactly the kind of digit that gets rounded away by hand.
    baked = trimesh.load(str(part / "reference.stl"), force="mesh")
    (x0, y0, z0), (x1, y1, z1) = (tuple(float(v) for v in r) for r in baked.bounds)
    for value in (x0, x1, y0, y1, z0, z1):
        assert repr(value) in bounds, f"{value!r} was rounded out of ref_bounds.scad"
    # np.float64(...) is not valid OpenSCAD; float() must come first.
    assert "np.float64" not in bounds
    assert 'import("reference.stl"' in bounds

    spec = json.loads((part / "spec.json").read_text())
    assert spec["x"] == round(x1 - x0, 2)
    assert spec["y"] == round(y1 - y0, 2)
    assert spec["bodies"] == 1
    # z is deliberately absent: a remix nearly always changes the height.
    assert "z" not in spec

    # The baked STL is what the part import()s, and it must be the same object
    # that was downloaded -- an STL carries no transform, so trimesh and
    # OpenSCAD agree on where it is. A repaired 3MF can carry one.
    assert np.allclose(baked.bounds, source.bounds, atol=1e-5)
    assert (part / "source.stl").exists()


def test_scaffold_refuses_a_non_watertight_reference(tmp_parts, tmp_path):
    """A model from the wild is often open by a microscopic export artefact.
    Scaffolding on it produces a part that cannot print, and the fix is Bambu
    Studio's repair — not a cycle spent hand-patching triangles in trimesh."""
    mesh = trimesh.creation.box(extents=(10, 10, 10))
    mesh.update_faces(np.arange(len(mesh.faces)) != 0)   # punch a hole
    src = tmp_path / "broken.stl"
    mesh.export(str(src))

    assert scaffold.run(_args("demo", remix=src)) == 1
    assert not (build.PARTS / "demo").exists(), "left a half-written part behind"

    # --force is the deliberate override, for someone who knows what the hole is.
    assert scaffold.run(_args("demo", remix=src, force=True)) == 0
    assert (build.PARTS / "demo" / "reference.stl").exists()


def test_scaffold_refuses_to_overwrite_an_existing_part(tmp_parts, tmp_path):
    """Silently rewriting a part's spec and NOTES over the top of real work is
    not a recoverable mistake — out/ is disposable, parts/ is not."""
    src = tmp_path / "download.stl"
    _box_stl(src)
    (build.PARTS / "cube_scad" / "NOTES.md").write_text("hand-written\n")

    assert scaffold.run(_args("cube_scad", remix=src)) == 1
    assert (build.PARTS / "cube_scad" / "NOTES.md").read_text() == "hand-written\n"


def test_scaffold_from_scratch_writes_object_todo(tmp_parts):
    """"Don't invent dimensions for something that mates with a real object" —
    a guessed phone thickness produces a useless case. The skeleton ships a
    TODO marker instead of a plausible number, so the part keeps WARNing until
    somebody picks up the calipers."""
    assert scaffold.run(_args("demo")) == 0

    part = build.PARTS / "demo"
    obj = json.loads((part / "object.json").read_text())
    assert "TODO" in obj and "caliper" in obj["TODO"]
    assert obj["profile"] == []
    assert (part / "part.scad").exists()
    assert json.loads((part / "print.json").read_text())["intent"] == "standard"

    # A TODO file generates no object.scad and expands no spec: _check_fit then
    # says "no object dimensions declared", which is exactly the right state.
    assert objectfile.regenerate("demo") is None
    assert not (part / "object.scad").exists()
    spec = objectfile.expand_spec("demo", json.loads((part / "spec.json").read_text()))
    block = next(iter(spec["fits"].values()))
    assert isinstance(block["object"], str), "a TODO object must not expand to numbers"


def test_scaffold_py_engine_ends_in_emit(tmp_parts):
    """A build123d part that never calls emit() builds nothing and reaches
    neither out/ nor the viewer panel — and says so only by producing no file."""
    assert scaffold.run(_args("demo", engine="py")) == 0

    text = (build.PARTS / "demo" / "part.py").read_text()
    assert "emit(shape)" in text
    assert "from cadkit import emit" in text


def test_object_json_expands_into_fits_profile(tmp_parts):
    """The microscope's profile was typed four times: micro_tray/part.scad,
    micro_gauge/part.scad under "Must match", and fits.object/taper in both
    spec.json files. The v2 failure was one wrong number in that table. Typed
    once, "@object.json" expands into the checker's fits block."""
    part = build.PARTS / "widget_tray"
    part.mkdir()
    (part / "object.json").write_text(json.dumps({
        "name": "LeapFrog microscope",
        "profile": [[0.0, 121.1, 105.3], [10.0, 134.0, 118.8], [25.4, 134.4, 118.6]],
        "flare_height": 10.0, "clearance": 1.0,
    }))
    gauge = build.PARTS / "widget_gauge"
    gauge.mkdir()

    spec = objectfile.expand_spec("widget_tray", {
        "fits": {"recess": {"object": "@object.json", "depth": 12.0}}})
    block = spec["fits"]["recess"]
    # `object` is the object's MAXIMUM, not its width at the floor: the whole
    # body has to pass through the mouth on the way in. Sizing a pocket to the
    # base is the six-hour print that could not accept the microscope.
    assert block["object"] == [134.4, 118.8]
    assert block["profile"][0] == [0.0, 121.1, 105.3]
    assert block["clearance"] == 1.0
    assert block["depth"] == 12.0, "expansion must not disturb the block's own keys"

    # A gauge names the PART's file, so there is one source rather than a copy.
    gspec = objectfile.expand_spec("widget_gauge", {
        "fits": {"recess": {"object": "@../widget_tray/object.json", "depth": 12.0}}})
    assert gspec["fits"]["recess"]["profile"] == block["profile"]

    # A clearance stated in the spec wins: the file is the default, not a lock.
    tight = objectfile.expand_spec("widget_tray", {
        "fits": {"recess": {"object": "@object.json", "clearance": 0.2}}})
    assert tight["fits"]["recess"]["clearance"] == 0.2


def test_object_scad_is_regenerated_on_build(tmp_parts, openscad):
    """The generated include must follow object.json without anyone rerunning a
    script. micro_gauge's copy of the tray's constants sat under a "Must match"
    comment for two prints; the whole point is that changing the measurement
    changes the geometry on the next build."""
    part = build.PARTS / "widget"
    part.mkdir()
    (part / "object.json").write_text(json.dumps({
        "name": "widget", "profile": [[0.0, 10.0, 8.0], [4.0, 12.0, 9.0]],
        "flare_height": 4.0, "clearance": 0.5}))
    (part / "part.scad").write_text(
        "include <object.scad>\ncube([base_long_max, base_short_max, 4]);\n")
    (part / "spec.json").write_text(json.dumps({"x": 12.0, "y": 9.0, "tolerance": 0.05}))

    build.build("widget")
    first = (part / "object.scad").read_text()
    assert "base_long_max  = 12.0;" in first
    assert "recess_clear   = 0.5;" in first

    # Rebuilding without a change must not churn the file: a fresh mtime makes
    # every downstream include look newer than it is.
    stamp = (part / "object.scad").stat().st_mtime_ns
    build.build("widget")
    assert (part / "object.scad").stat().st_mtime_ns == stamp

    # Change the measurement; the include follows on the next build.
    (part / "object.json").write_text(json.dumps({
        "name": "widget", "profile": [[0.0, 10.0, 8.0], [4.0, 20.0, 9.0]],
        "flare_height": 4.0, "clearance": 0.5}))
    build.build("widget")
    assert "base_long_max  = 20.0;" in (part / "object.scad").read_text()


# --- reference-mesh directories --------------------------------------------
# parts/RUB_spool/ holds the two downloaded .3mf files that the three desiccant
# parts remix from. It has no source and never had one, so every sweep reported
# it as a permanent error: not a regression, not fixable, and standing noise in
# the one command whose value depends on every line being worth reading.


def test_sweep_skips_a_reference_directory(tmp_parts):
    """A directory declaring references.json is not a part and must not be
    swept."""
    import sweep

    (tmp_parts / "refs_only").mkdir()
    (tmp_parts / "refs_only" / "references.json").write_text(
        json.dumps({"what": "downloaded meshes", "used_by": ["cube_scad"]}))

    names = sweep.list_parts()

    assert "refs_only" not in names, "a reference directory is not a part"
    assert "cube_scad" in names, "real parts must still be swept"


def test_a_sourceless_directory_is_still_reported(tmp_parts):
    """The marker is declared, never inferred from a missing source: an
    unfinished part looks identical from the outside and SHOULD be reported."""
    import sweep

    (tmp_parts / "half_finished").mkdir()

    assert "half_finished" in sweep.list_parts()


def test_building_a_reference_directory_explains_itself(tmp_parts):
    """The generic "no part.py, no part.scad" message sent you looking for a
    missing file. There is no missing file — the directory is not a part."""
    (tmp_parts / "refs_only").mkdir()
    (tmp_parts / "refs_only" / "references.json").write_text(
        json.dumps({"used_by": ["dessicant_cartridge", "dessicant_gate"]}))

    with pytest.raises(SystemExit) as e:
        build.source_of("refs_only")

    message = str(e.value)
    assert "reference-mesh directory" in message
    assert "dessicant_cartridge" in message, "name what consumes it"


def test_reference_helpers_read_the_marker(tmp_parts):
    (tmp_parts / "refs_only").mkdir()
    (tmp_parts / "refs_only" / "references.json").write_text(
        json.dumps({"used_by": ["cube_scad"]}))

    assert build.is_reference("refs_only")
    assert not build.is_reference("cube_scad")
    assert build.reference_config("refs_only")["used_by"] == ["cube_scad"]
    assert build.reference_config("cube_scad") == {}

"""Regression tests for lib/inspect_mesh.py's checks.

Every case here is a real defect that shipped: it passed the checks of its day,
got printed or nearly printed, and cost time. A check without a test proving it
fires is a check nobody has confirmed works.

Run with:  ./cad test      (or  .venv/bin/python -m pytest tests -q)
"""

from __future__ import annotations

from pathlib import Path

import pytest
import numpy as np
import trimesh

PROJ = Path(__file__).resolve().parent.parent   # lib/ is on sys.path via conftest.py

import inspect_mesh  # noqa: E402
import build as _build  # noqa: E402

# Captured before any fixture can stub it: tests/conftest.py's tmp_parts
# replaces build._attach_settings with a no-op, and the end-to-end tests
# need the real one back.
REAL_ATTACH_SETTINGS = _build._attach_settings


def _status(report, name):
    for check in report.checks:
        if check["name"] == name:
            return check["status"]
    return None


def _tapered_ring(bottom_r, top_r, height, wall):
    """A ring whose bore tapers from bottom_r to top_r over `height`."""
    outer = trimesh.creation.cone(radius=max(bottom_r, top_r) + wall, height=height)
    steps = 48
    secs = []
    for i in range(steps + 1):
        t = i / steps
        rr = bottom_r + (top_r - bottom_r) * t
        c = trimesh.creation.cylinder(radius=rr, height=height / steps + 0.02)
        c.apply_translation([0, 0, height * t])
        secs.append(c)
    bore = trimesh.util.concatenate(secs)
    outer = trimesh.creation.cylinder(radius=max(bottom_r, top_r) + wall, height=height)
    outer.apply_translation([0, 0, height / 2])
    return trimesh.boolean.difference([outer, bore])


# --- the micro_tray failure: a pocket too small to admit its object ---------

def test_fits_fails_when_pocket_cannot_admit_object():
    """parts/micro_tray v1: a 127.3 mm opening for a 134.4 mm body.

    Every other check passed. It printed over six hours and the microscope
    could not be lowered into it.
    """
    body = trimesh.creation.box([200, 200, 20])
    body.apply_translation([0, 0, 10])
    bore = trimesh.creation.cylinder(radius=127.3 / 2, height=30)
    bore.apply_translation([0, 0, 20])
    part = trimesh.boolean.difference([body, bore])

    spec = {"fits": {"pocket": {"object": [134.4, 134.4], "clearance": 0.8,
                               "depth": 10.0}}}
    r = inspect_mesh.Report()
    inspect_mesh._check_fit(r, part, "pocket", spec["fits"]["pocket"])
    assert _status(r, "fits pocket") == inspect_mesh.FAIL


def test_fits_passes_when_pocket_admits_object():
    body = trimesh.creation.box([200, 200, 20])
    body.apply_translation([0, 0, 10])
    bore = trimesh.creation.cylinder(radius=138.0 / 2, height=30)
    bore.apply_translation([0, 0, 20])
    part = trimesh.boolean.difference([body, bore])

    r = inspect_mesh.Report()
    inspect_mesh._check_fit(r, part, "pocket",
                            {"object": [135.0, 135.0], "clearance": 1.5,
                             "depth": 10.0})
    assert _status(r, "fits pocket") == inspect_mesh.PASS


def test_fits_uses_narrowest_point_not_the_opening():
    """A mouth wide enough but a seat too tight must still fail.

    This is the shape of the original bug seen from the other side: checking
    only the rim would have passed the part that could not seat its object.
    """
    body = trimesh.creation.box([200, 200, 20])
    body.apply_translation([0, 0, 10])
    funnel = _tapered_ring(bottom_r=60.0, top_r=80.0, height=10.0, wall=20.0)
    funnel.apply_translation([0, 0, 10])
    part = trimesh.boolean.difference([body, funnel])

    r = inspect_mesh.Report()
    # Object fits the 160 mm mouth but not the 120 mm seat.
    inspect_mesh._check_fit(r, part, "pocket",
                            {"object": [140.0, 140.0], "clearance": 0.0,
                             "depth": 10.0})
    assert _status(r, "fits pocket") == inspect_mesh.FAIL


# --- the micro_gauge failure: modelled the way it is used, not printed ------

def test_orientation_flags_a_part_that_should_be_flipped():
    """parts/micro_gauge: a funnel modelled seat-down.

    The outer wall leaned outward the whole way up - 1230 mm2 of bed contact
    and 35% overhang. Flipped: 17743 mm2 and no overhang. Both numbers were in
    the report and neither failed.
    """
    # The gauge's real proportions: a 10 mm-tall funnel, seat 138 mm, mouth
    # 151 mm. A shallower test ring does not trip the threshold and is not the
    # bug being guarded against.
    part = _tapered_ring(bottom_r=69.0, top_r=75.5, height=10.0, wall=3.0)
    part.apply_transform(trimesh.transformations.rotation_matrix(
        np.pi, [1, 0, 0], part.bounds.mean(axis=0)))    # seat-down: the bug
    r = inspect_mesh.Report()
    inspect_mesh._check_orientation(r, part)
    assert _status(r, "orientation") == inspect_mesh.WARN


def test_orientation_quiet_on_a_sensibly_oriented_part():
    """A flat-bottomed box is already the right way up; no nagging."""
    part = trimesh.creation.box([60, 40, 10])
    part.apply_translation([0, 0, 5])
    r = inspect_mesh.Report()
    inspect_mesh._check_orientation(r, part)
    assert _status(r, "orientation") == inspect_mesh.PASS


# --- checks that already existed, now with tests ---------------------------

def test_section_rings_survive_a_polygon_trimesh_cannot_repair(monkeypatch):
    """parts/crucifix: a downloaded sculpt whose section at z = 5.21 has ~140
    self-intersecting rings. trimesh's polygons_full raised "unable to recover
    polygon!" and took ./cad check down with it, on the untouched download as
    much as the remix. The opening must still be found when trimesh gives up."""
    plate = trimesh.creation.box([20, 20, 4])
    bore = trimesh.creation.cylinder(radius=3, height=10)
    part = trimesh.boolean.difference([plate, bore])

    def refuse(self):
        raise ValueError("unable to recover polygon!")

    monkeypatch.setattr(trimesh.path.path.Path2D, "polygons_full", property(refuse))
    rings = inspect_mesh._section_rings(part, 0.0)
    assert len(rings) == 1
    assert rings[0].w == pytest.approx(6.0, abs=0.3)
    assert rings[0].margin == pytest.approx(7.0, abs=0.3)


def test_a_wall_exactly_at_the_limit_is_not_under_it():
    """parts/WanderingInn-bookmark-klbkch: pocket floors designed at exactly
    0.80 mm measured 0.7999 through float rounding and made a third of the
    frame's surface a thin-wall WARN. A wall at the limit is not under it."""
    plate = trimesh.creation.box([40, 40, 0.8])
    plate.apply_translation([0, 0, 0.4])
    r = inspect_mesh.Report()
    inspect_mesh._check_thickness(r, plate, None)
    assert _status(r, "wall thickness") == inspect_mesh.PASS
    thin = trimesh.creation.box([40, 40, 0.7])
    thin.apply_translation([0, 0, 0.35])
    r = inspect_mesh.Report()
    inspect_mesh._check_thickness(r, thin, None)
    assert _status(r, "wall thickness") == inspect_mesh.WARN


def test_bed_skirt_survives_a_polygon_trimesh_cannot_repair(monkeypatch):
    """parts/WanderingInn-bookmark-klbkch: eleven inlay parts sectioned
    together, face to face, gave trimesh a polygon it could not repair, and
    the bed-skirt check -- the one place still reading planar.area directly --
    took ./cad check down four minutes in. It must measure like the others."""
    part = trimesh.creation.box([30, 20, 4])
    part.apply_translation([0, 0, 2])

    def refuse(self):
        raise ValueError("unable to recover polygon!")

    monkeypatch.setattr(trimesh.path.path.Path2D, "polygons_full", property(refuse))
    monkeypatch.setattr(trimesh.path.path.Path2D, "area", property(refuse))
    r = inspect_mesh.Report()
    inspect_mesh._check_bed_skirt(r, part)
    assert r.metrics["skirt_ratio"] == pytest.approx(1.0, abs=0.01)


def _box_with_folded_top():
    """A closed, consistently wound 10 mm box whose top is a fan round a point
    in the top plane but OUTSIDE the square: one fan triangle lies over its
    neighbours facing down. Watertight, one body, and folded."""
    V = [[0, 0, 0], [10, 0, 0], [10, 10, 0], [0, 10, 0],
         [0, 0, 10], [10, 0, 10], [10, 10, 10], [0, 10, 10], [15, 5, 10]]
    F = [[0, 2, 1], [0, 3, 2],                      # bed, facing down
         [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5],
         [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7],
         [4, 5, 8], [5, 6, 8], [6, 7, 8], [7, 4, 8]]  # (5, 6, 8) is the fold
    return trimesh.Trimesh(V, F, process=False)


def test_folded_surface_fails():
    """parts/crucifix_double: the relief was meshed by stretching a refined
    extrusion onto a height map, and wall triangles turned over inside their
    own plane — 1,893 folds in a mesh that was watertight, consistently wound,
    single-bodied and on-spec. A fold makes the slice outline cross itself,
    and Bambu Studio filled one of the foot's open lobes from 1 mm up. Every
    check passed it; the user found it in the slicer preview.

    The fold is in a WALL here, as it was on the crucifix: the folded box on
    its side, so every layer through it is sliced across the fold."""
    part = _box_with_folded_top()
    part.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0]))
    part.apply_translation(-part.bounds[0])
    assert part.is_watertight and part.is_winding_consistent, "the fixture must pass the old checks"
    r = inspect_mesh.Report()
    inspect_mesh._check_integrity(r, part)
    assert _status(r, "folded surface") == inspect_mesh.FAIL
    assert r.metrics["folds"] >= 1


def test_a_fold_lying_flat_does_not_fail():
    """parts/WanderingInn-bookmark-klbkch: a flat cap with many holes was
    triangulated with needle slivers, a few of them turned over -- folds lying
    in the z = 0 and z = 0.44 faces. Slicing planes run parallel to a
    horizontal face, never through it, so no layer outline crosses such a fold
    and the slicer has nothing to fill in. Counted, not failed."""
    part = _box_with_folded_top()
    r = inspect_mesh.Report()
    inspect_mesh._check_integrity(r, part)
    assert _status(r, "folded surface") != inspect_mesh.FAIL
    assert r.metrics["folds"] == 0 and r.metrics["flat_folds"] >= 1


def test_a_sharp_crest_is_not_a_fold():
    """A 2 degree knife edge has two faces nearly facing apart, but at an
    angle, not in one plane. Decorative relief is full of these."""
    wedge = trimesh.Trimesh(
        vertices=[[0, 0, 0], [10, 0, 0], [0, 0, 10], [10, 0, 10],
                  [0, 0.35, 0], [10, 0.35, 0]],
        faces=[[0, 1, 3], [0, 3, 2], [4, 2, 3], [4, 3, 5],
               [0, 4, 5], [0, 5, 1], [0, 2, 4], [1, 5, 3]],
        process=False)
    wedge.fix_normals()
    r = inspect_mesh.Report()
    inspect_mesh._check_integrity(r, wedge)
    assert _status(r, "folded surface") is None
    assert r.metrics["folds"] == 0


def test_open_surface_fails():
    part = trimesh.creation.box([20, 20, 20])
    part.faces = part.faces[:-2]          # tear a hole
    r = inspect_mesh.Report()
    inspect_mesh._check_integrity(r, part)
    assert _status(r, "closed surface") == inspect_mesh.FAIL


def test_disconnected_bodies_flagged():
    a = trimesh.creation.box([10, 10, 10])
    b = trimesh.creation.box([10, 10, 10])
    b.apply_translation([50, 0, 0])
    r = inspect_mesh.Report()
    inspect_mesh._check_integrity(r, trimesh.util.concatenate([a, b]))
    assert _status(r, "bodies") == inspect_mesh.WARN


# --- the micro_gauge failure: a pocket shallower than the object's chamfer --

def _cradle(floor_w, rim_w, depth, block=200.0):
    """A block with a conical pocket sunk into its top face.

    Built directly rather than via _tapered_ring: that helper's outer cylinder
    reads as the "pocket" to _pocket_profile and silently makes any assertion
    about the bore meaningless.
    """
    body = trimesh.creation.box([block, block, depth * 2])
    body.apply_translation([0, 0, depth])
    steps = 40
    slices = []
    for i in range(steps):
        t0, t1 = i / steps, (i + 1) / steps
        r0 = (floor_w + (rim_w - floor_w) * t0) / 2
        c = trimesh.creation.cylinder(radius=r0, height=depth / steps + 0.05)
        c.apply_translation([0, 0, depth + depth * t0])
        slices.append(c)
    bore = trimesh.util.concatenate(slices)
    return trimesh.boolean.difference([body, bore])


def test_fits_taper_accepts_a_cradle_matched_to_a_tapered_object():
    """A pocket shaped to a tapered object is narrower than the object's
    maximum at every depth, by design. Without `taper` the check condemns a
    correct cradle for being 12 mm "short" at its floor.
    """
    # 0.25 mm of clearance absorbs the faceting of a 40-slice cone standing in
    # for a smooth taper; without it the test fails by ~0.11 mm on geometry
    # that is correct.
    part = _cradle(floor_w=123.0, rim_w=136.0, depth=12.0)
    r = inspect_mesh.Report()
    inspect_mesh._check_fit(r, part, "cradle", {
        "object": [136.0, 136.0],      # full width at the rim
        "taper": [123.0, 123.0],       # narrower at the floor
        "clearance": -0.25, "depth": 12.0,
    })
    assert _status(r, "fits cradle") == inspect_mesh.PASS


def test_fits_taper_still_fails_a_genuinely_undersized_cradle():
    """The taper form must not become a rubber stamp."""
    # Same taper shape, but 13 mm too small throughout.
    part = _cradle(floor_w=110.0, rim_w=123.0, depth=12.0)
    r = inspect_mesh.Report()
    inspect_mesh._check_fit(r, part, "cradle", {
        "object": [136.0, 136.0],
        "taper": [123.0, 123.0],
        "clearance": 0.0, "depth": 12.0,
    })
    assert _status(r, "fits cradle") == inspect_mesh.FAIL


# --- the jot_holder failures: four defects that all passed every check -----
#
# All four shipped in one session on parts/jot_holder, and every one of them
# produced a watertight, spec-passing, warning-free mesh. The user caught each
# by looking at a slicer preview. That is exactly the gap these tests close.


def test_retention_fails_when_pocket_too_shallow_to_hold_object():
    """jot_holder v4: a 5.4 mm dish for a 54 mm wheel.

    Chasing "the wells must sit flush with the gridfinity base" drove the dish
    depth down until it barely held anything — the bot lifts straight out with
    almost no resistance. Dimensionally correct, geometrically flush, useless
    as a cradle. Nothing in the checker looks at how far an object must LIFT to
    escape a locating feature, only at whether it fits in.
    """
    slab = trimesh.creation.box([120, 120, 7])
    slab.apply_translation([0, 0, 3.5])
    dish = trimesh.creation.icosphere(radius=27.0)
    # lowest point 5.4 mm below the top face -> a 5.4 mm deep dish
    dish.apply_translation([0, 0, 7 - 5.4 + 27.0])
    part = trimesh.boolean.difference([slab, dish])

    r = inspect_mesh.Report()
    inspect_mesh._check_retention(r, part, "wheel", {"min_depth": 8.0})
    assert _status(r, "retains wheel") == inspect_mesh.FAIL


def test_contacts_fails_when_support_points_not_coplanar():
    """jot_holder v3: bearing pad 3 mm proud of the wheel-contact plane.

    The bot is a tripod — two wheels and a rear ball bearing, coplanar on a
    flat table. When the wheel dishes moved but the bearing support did not,
    the bot rocked. Verified by hand this session; it should be automatic.
    """
    slab = trimesh.creation.box([120, 120, 7])
    slab.apply_translation([0, 0, 3.5])
    # A pad standing 3 mm proud of the deck at one of the three points.
    pad = trimesh.creation.box([20, 20, 3])
    pad.apply_translation([0, -40, 7 + 1.5])
    part = trimesh.boolean.union([slab, pad])
    r = inspect_mesh.Report()
    inspect_mesh._check_contacts(r, part, {"points": [[-40, 0], [40, 0], [0, -40]],
                                           "tolerance": 0.3})
    assert _status(r, "contacts") == inspect_mesh.FAIL


def test_lint_flags_mirrored_text_and_accepts_plain_cuts():
    """ws2812_gauge: the labels were mirrored into "9.1" BECAUSE the lint
    demanded a mirror() on every extrude inside a difference(). The rule is
    the other way round for a top-face cut (see the fixture test below), so
    the lint now flags the mirror, stays quiet on a plain engraving, is
    silenced by `// lint: mirror ok`, and ignores non-engraving cuts.
    """
    mirrored = """
    difference() {
        cube([10, 10, 2]);
        translate([1, 1, 1]) mirror([1, 0, 0])
            linear_extrude(height = 2) text("1.9", size = 3);
    }
    """
    assert inspect_mesh.check_engraving_handedness(mirrored), \
        "mirrored text() cut into the top face must be flagged"

    plain = mirrored.replace("mirror([1, 0, 0])", "")
    assert not inspect_mesh.check_engraving_handedness(plain), \
        "an unmirrored engraving is the correct top-face case"

    accepted = mirrored.replace('text("1.9", size = 3);',
                                'text("1.9", size = 3);  // lint: mirror ok')
    assert not inspect_mesh.check_engraving_handedness(accepted), \
        "a confirmed bed-face / traced-frame mirror is silenced by the marker"

    slot = """
    difference() {
        cube([10, 10, 2]);
        translate([0, 5, 1]) mirror([0, 1, 0]) rotate([90, 0, 90])
            linear_extrude(12) polygon([[0, 0], [1, 0], [0.5, 2]]);
    }
    """
    assert not inspect_mesh.check_engraving_handedness(slot), \
        "a mirrored non-text cut is not an engraving"


def _glyph_stem_is_left_of_arms(stl) -> bool:
    """For an 'F' cut into the top face of a 12 x 12 x 2 block at z 1.5-2:
    sample the recess at z = 1.75 from above; the bare stem (lowest quarter of
    the glyph's rows) sits LEFT of the glyph's centre when it reads forward."""
    m = trimesh.load(str(stl), force="mesh")
    xs = np.arange(0.25, 12.0, 0.25)
    ys = np.arange(0.25, 12.0, 0.25)
    pts = np.array([[x, y, 1.75] for y in ys for x in xs])
    void = ~m.contains(pts).reshape(len(ys), len(xs))
    rows = np.where(void.any(axis=1))[0]
    assert len(rows) > 8, "the engraving did not cut (nothing void at z=1.75)"
    glyph_cx = xs[np.where(void.any(axis=0))[0]].mean()
    bottom = rows[: max(1, len(rows) // 4)]
    stem_cx = np.mean([xs[void[r]].mean() for r in bottom])
    return stem_cx < glyph_cx


def test_top_face_engraving_reads_forward_without_mirror(tmp_path, openscad):
    """The geometric fact the lint rests on, proved on a real OpenSCAD build
    rather than asserted: text() extruded and subtracted from the TOP face
    reads correctly from above as written, and mirror([1,0,0]) reverses it.
    """
    import build

    forward = 'difference() { cube([12, 12, 2]); translate([2, 2, 1.5]) ' \
              'linear_extrude(1) text("F", size = 7); }'
    mirrored = 'difference() { cube([12, 12, 2]); translate([2, 2, 1.5]) ' \
               'mirror([1, 0, 0]) translate([-7, 0]) linear_extrude(1) text("F", size = 7); }'

    for name, src in (("forward", forward), ("mirrored", mirrored)):
        scad = tmp_path / f"{name}.scad"
        scad.write_text(src)
        build._build_scad(scad, tmp_path / f"{name}.stl", {})

    assert _glyph_stem_is_left_of_arms(tmp_path / "forward.stl"), \
        "an unmirrored top-face F must read forward from above"
    assert not _glyph_stem_is_left_of_arms(tmp_path / "mirrored.stl"), \
        "a mirrored top-face F must read backwards from above"


def test_build_fails_on_undefined_variable(tmp_path, openscad):
    """jot_holder v4: floor_thk referenced sink from ABOVE it in the file.

    OpenSCAD resolves file-scope variables top-to-bottom, so floor_thk and
    cradle_floor_z silently became undef — with only a warning on stderr — and
    both wheel dishes plus the bearing recess collapsed into degenerate
    geometry. The mesh was still watertight and still passed every spec check.
    A build emitting "Ignoring unknown variable" must fail, not warn.

    Run against a real OpenSCAD rather than asserted from the constant: this
    guards the whole path — that OpenSCAD still words the warning this way,
    that the stderr scan reaches it, and that a zero exit code does not let
    the build through.
    """
    import build as build_mod

    scad = tmp_path / "undefined.scad"
    # The exact shape of the real defect: floor_thk is *derived from* base,
    # which is defined below it. OpenSCAD hoists the assignments themselves,
    # so a bare forward reference from geometry is fine -- but it evaluates
    # them in file order, so base is still undef when floor_thk is computed,
    # floor_thk becomes undef, and the pocket silently vanishes.
    scad.write_text(
        "sink = 3;\n"
        "floor_thk = base - sink;\n"
        "base = 5;\n"
        "difference() {\n"
        "  cube([20, 20, 10]);\n"
        "  translate([2, 2, floor_thk]) cube([16, 16, 10]);\n"
        "}\n"
    )

    with pytest.raises(SystemExit) as e:
        build_mod._build_scad(scad, tmp_path / "undefined.stl", {})

    msg = str(e.value)
    assert "Ignoring unknown variable" in msg, \
        "the failure must quote the warning, not just say the build failed"
    assert "not what the source says" in msg


def test_degenerate_triangles_do_not_mask_an_open_surface():
    """A hole bridged by zero-area triangles must still FAIL.

    From upper_stretcher: filling a 0.5 mm top-face recess used an envelope
    clip built from *rounded* bounds (91.72 against the mesh's real
    91.71629333). The 4 micron mismatch left a sliver gap along the side wall,
    and OpenSCAD emitted degenerate triangles across it — so the exported 3MF
    reported watertight to plain trimesh while genuinely being open.

    _check_integrity drops degenerate triangles before judging integrity,
    exactly as a slicer does, which is what exposed it. That ordering is the
    behaviour under test: reverse it and the defect goes silent.
    """
    part = trimesh.creation.box([20, 20, 20])
    part.faces = part.faces[:-2]                    # tear a hole

    # Bridge the hole with zero-area triangles: real faces by index, but with
    # all three vertices collinear, so they enclose nothing.
    v = len(part.vertices)
    part.vertices = np.vstack([part.vertices,
                               [[0, 0, 0], [1, 0, 0], [2, 0, 0]]])
    part.faces = np.vstack([part.faces, [[v, v + 1, v + 2]] * 4])

    r = inspect_mesh.Report()
    inspect_mesh._check_integrity(r, part)

    assert r.metrics["degenerate_faces"] >= 4, "the sliver bridge must be seen"
    assert _status(r, "closed surface") == inspect_mesh.FAIL, (
        "degenerate triangles must not be allowed to mask an open surface"
    )


def test_open_surface_reports_where_the_hole_is():
    """The FAIL must name the hole's location, not just count edges.

    From upper_stretcher: a bare "6 boundary edges" sent two rebuilds at the
    feature that had just changed (the fill) when the fault was elsewhere (the
    envelope clip). The coordinates identify the culprit face immediately.
    """
    part = trimesh.creation.box([20, 20, 20])
    part.apply_translation([50, 60, 10])       # away from the origin
    part.faces = part.faces[:-2]               # tear a hole in one wall

    r = inspect_mesh.Report()
    inspect_mesh._check_integrity(r, part)

    lo, hi = r.metrics["open_edge_bounds"]
    assert lo[0] == hi[0] == 60.0, "the hole is in the x=60 wall"

    detail = next(c for c in r.checks if c["name"] == "closed surface")["detail"]
    assert "around x[" in detail, "the FAIL message must carry the location"


def test_slots_fails_when_a_channel_is_narrower_than_designed():
    """A slot can be the wrong SIZE while the mesh is beyond reproach.

    From ws2812_jig. A V-slot was built with its overshoot inside the taper, so
    the profile reached full width 5 mm above the part instead of at the top
    face. The slot measured 0.64 mm where 1.60 mm was asked for — a 2.5x error
    on the one dimension the part exists to provide.

    Nothing caught it. The mesh was watertight, one body, correct footprint,
    zero steep overhang: every check green on a part whose cable would not fit.
    That is the same class of defect as a pocket too small for its object, and
    `fits` guards that; this guards it for a feature measured across the part.
    """
    plate = trimesh.creation.box([40, 20, 4])
    plate.apply_translation([20, 10, 2])
    cut = trimesh.creation.box([50, 0.6, 4])          # far too narrow
    cut.apply_translation([20, 10, 3.5])
    part = trimesh.boolean.difference([plate, cut])

    r = inspect_mesh.Report()
    inspect_mesh._check_slots(
        r, part, "wire channel",
        {"count": 1, "width": 1.6, "at_z": 3.5, "along": "x", "at": 8.0,
         "tolerance": 0.15},
    )

    assert _status(r, "slots wire channel") == inspect_mesh.FAIL, (
        "a slot 1.0 mm narrower than designed must fail"
    )
    assert "not the size it was designed to be" in \
        next(c for c in r.checks if c["name"] == "slots wire channel")["detail"]


def test_slots_fails_when_the_cut_missed_the_material_entirely():
    """Zero slots is the other half of the same defect.

    Also ws2812_jig: after `rotate([0,90,0])` the extruded profile's first
    coordinate is world Z, not world Y. Writing the polygon the other way round
    put every slot cut outside the fin bank, leaving it solid. The part was
    watertight, one body and on-spec with no slots in it at all.

    The count is checked before the width for exactly this reason — "found 0"
    is a clearer report than a width comparison against nothing.
    """
    part = trimesh.creation.box([40, 20, 4])          # no slots cut at all
    part.apply_translation([20, 10, 2])

    r = inspect_mesh.Report()
    inspect_mesh._check_slots(
        r, part, "wire channel",
        {"count": 4, "width": 1.6, "at_z": 3.5, "along": "x", "at": 8.0},
    )

    assert _status(r, "slots wire channel") == inspect_mesh.FAIL
    detail = next(c for c in r.checks
                  if c["name"] == "slots wire channel")["detail"]
    assert "found 0 slots" in detail, "must say none were found, not compare widths"


def test_slots_passes_a_correctly_sized_channel():
    """The guard must not fire on the part it is meant to approve.

    A check with no test proving it passes a good part is a check that will be
    tuned away the first time it cries wolf.
    """
    plate = trimesh.creation.box([40, 20, 4])
    plate.apply_translation([20, 10, 2])
    cut = trimesh.creation.box([50, 1.6, 4])
    cut.apply_translation([20, 10, 3.5])
    part = trimesh.boolean.difference([plate, cut])

    r = inspect_mesh.Report()
    inspect_mesh._check_slots(
        r, part, "wire channel",
        {"count": 1, "width": 1.6, "at_z": 3.5, "along": "x", "at": 8.0,
         "tolerance": 0.15},
    )

    assert _status(r, "slots wire channel") == inspect_mesh.PASS


def test_export_settings_zeroes_are_corrected():
    """Studio's --export-settings drops values it should inherit.

    `printable_area` and `curr_bed_type` were already known bad. A third joined
    them: `elefant_foot_compensation` exports as 0 when every P2S process
    inherits 0.15 through fdm_process_single_0.NN.

    This one hid for longer than the other two because zero is a *plausible*
    number rather than an obviously wrong one — a 200x200 bed on a 256 machine
    looks wrong at a glance, but "no elephant's foot compensation" reads like a
    deliberate choice. It squashes the first layer outward on every part built
    here, which matters most where the bottom is a reference face that seats
    against something.

    The corrections are asserted as a group: the failure mode is a future key
    joining the list and being applied inconsistently.
    """
    import print_profile

    exported = {
        "printable_area": ["0x0", "200x0", "200x200", "0x200"],
        "curr_bed_type": "Cool Plate",
        "elefant_foot_compensation": "0",
        "layer_height": "0.12",
    }
    fixed = print_profile._corrections(exported)

    assert fixed["elefant_foot_compensation"] == "0.15", (
        "every P2S process inherits 0.15; the CLI exports 0"
    )
    assert fixed["printable_area"][2] == "256x256", "the P2S bed is 256x256"
    assert fixed["curr_bed_type"] != "Cool Plate", (
        "the P2S does not support the Cool Plate"
    )
    assert fixed["layer_height"] == "0.12", (
        "corrections must not disturb settings that exported correctly"
    )
    assert exported["elefant_foot_compensation"] == "0", (
        "_corrections must not mutate its input"
    )


def test_quality_intent_keeps_bambus_slow_outer_wall():
    """Quality's mechanism is slow outer walls, not just thin layers.

    Bambu's 0.12 High Quality profile runs the outer wall at 60 mm/s against
    Standard's 200. This preset overrode it to 120, which discarded most of
    where the surface finish actually comes from while still paying the full
    per-layer time cost of 0.12 mm layers — the worst of both.
    """
    import print_intent

    quality = print_intent.PRESETS["quality"]
    assert quality["outer_wall_speed"] == "60", (
        "quality must keep Bambu's own 60 mm/s outer wall, not speed it up"
    )

    standard = print_intent.PRESETS["standard"]
    assert "outer_wall_speed" not in standard or \
        int(standard["outer_wall_speed"]) > 60, (
            "standard should not be slowed to quality's wall speed"
        )


# --- Phase 1: stop shipping known-bad output --------------------------------

def _cube_with_a_stitched_t_junction():
    """A unit cube whose top face has an extra vertex M on its front edge,
    which the front face never got: a T-junction, closed the way OpenSCAD's
    cap triangulation closed one on the Klbkch bookmark, by a zero-area
    triangle A-M-B."""
    v = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
                  [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1], [0.5, 0, 1]], float)
    f = [[0, 2, 1], [0, 3, 2],                       # bottom
         [4, 8, 7], [8, 6, 7], [8, 5, 6],            # top, with M (8) on the front edge 4-5
         [0, 1, 5], [0, 5, 4],                       # front: edge 4-5 without M
         [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]]
    for stitch in ([4, 5, 8], [5, 4, 8]):            # whichever winding closes it
        m = trimesh.Trimesh(v, f + [stitch], process=False)
        if m.is_watertight and m.is_winding_consistent:
            return m
    raise AssertionError("fixture: no stitch winding closes the cube")


def test_a_zero_area_stitch_is_split_not_dropped():
    """WanderingInn-bookmark-klbkch, 2026-11-02: OpenSCAD wrote the latte layer
    closed, with two zero-area triangles stitching T-junctions along a pixel
    row. clean_mesh dropped them and opened it, the assembled figure stopped
    merging into one solid, and ./cad check ran ten minutes and segfaulted.
    The real triangle across the stitch is split at its middle corner first."""
    raw = _cube_with_a_stitched_t_junction()
    assert raw.is_watertight

    mesh, dropped = inspect_mesh.clean_mesh(raw)

    assert dropped == 1
    assert mesh.is_watertight and mesh.is_winding_consistent
    assert abs(mesh.volume - 1.0) < 1e-9
    assert (mesh.area_faces > inspect_mesh.DEGENERATE_AREA).all()


def test_a_chain_of_zero_area_stitches_is_split_too():
    """WanderingInn-bookmark-klbkch, 2026-11-13: relc_brown came out with TWO
    extra vertices on one straight edge, stitched by two zero-area triangles,
    the second lying on an edge of the first (A-C-M1, then M1-C-M2). Once
    the first was split, the second's long edge had two other triangles on
    it, the first stitch and the new real one, so it was taken for a gap and
    dropped: 6 boundary edges along 2.3 mm. A stitch already dealt with no
    longer counts as a neighbour."""
    v = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
                  [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1],
                  [0.3, 0, 1], [0.6, 0, 1]], float)
    f = [[0, 2, 1], [0, 3, 2],                              # bottom
         [4, 8, 7], [8, 9, 7], [9, 6, 7], [9, 5, 6],        # top, with M1 (8) and M2 (9) on edge 4-5
         [0, 1, 5], [0, 5, 4],                              # front: edge 4-5 without them
         [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7],
         [4, 5, 8], [8, 5, 9]]                              # the stitches
    raw = trimesh.Trimesh(v, f, process=False)
    assert raw.is_watertight and raw.is_winding_consistent, "fixture"

    mesh, dropped = inspect_mesh.clean_mesh(raw)

    assert dropped == 2
    assert mesh.is_watertight and mesh.is_winding_consistent
    assert abs(mesh.volume - 1.0) < 1e-9
    assert (mesh.area_faces > inspect_mesh.DEGENERATE_AREA).all()


def _cube_with_a_needle_corner(d):
    """A unit cube whose top-front-right corner (5) has a twin N a distance d
    inside the top face, fanned in: (4,5,N) is a real triangle, (5,6,N) and
    (6,...) are needles of near-zero area with one edge 5-N of length ~d.
    The shape fm1cover's domes left where they cut the designer's dense mesh
    (2026-12-11): OpenSCAD wrote it closed, at full precision."""
    v = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
                  [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1],
                  [1 - d, d, 1]], float)
    f = [[0, 2, 1], [0, 3, 2],                       # bottom
         [4, 8, 7], [8, 6, 7],                       # top, fanned round N (8)
         [4, 5, 8], [5, 6, 8],                       # the needles' side: 5-N is ~d long
         [0, 1, 5], [0, 5, 4],
         [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]]
    m = trimesh.Trimesh(v, f, process=False)
    if not m.is_winding_consistent:
        m.faces = np.asarray(f)[:, ::-1]
    return m


def test_a_needle_triangle_is_collapsed_not_dropped():
    """fm1cover, 2026-12-11: the domes added to chilln.'s FM-1 cover cut a
    3-million-face reference, and OpenSCAD wrote the result watertight. Three
    needle triangles (short edges of 0.24 to 23 nm, area under 1e-9 mm2) were
    then DROPPED by clean_mesh, which opened the surface and failed the part
    on 3 boundary edges, a different spot on every rebuild. A degenerate
    triangle whose shortest edge is far below anything printable is closed by
    merging that edge's ends, not by deleting the triangle."""
    raw = _cube_with_a_needle_corner(4e-10)
    assert raw.is_watertight and raw.is_winding_consistent, "fixture"
    assert (raw.area_faces <= inspect_mesh.DEGENERATE_AREA).sum() >= 1, "fixture"

    mesh, dropped = inspect_mesh.clean_mesh(raw)

    assert dropped >= 1
    assert mesh.is_watertight and mesh.is_winding_consistent
    assert abs(mesh.volume - 1.0) < 1e-6
    assert (mesh.area_faces > inspect_mesh.DEGENERATE_AREA).all()


def test_3mf_carries_no_degenerate_faces(tmp_path):
    """upper_stretcher: eight zero-area triangles with a repeated vertex index.

    ./cad check dropped them before judging and called the part clean; the
    3MF still carried them, and lib3mf refused the whole file ("Invalid Model
    Coordinate Indices"), so ./cad show and the viewer push crashed on a part
    the checker had passed. build.py now runs clean_mesh before export.
    """
    box = trimesh.creation.box([10, 10, 10])
    v = len(box.vertices)
    verts = np.vstack([box.vertices, [[0, 0, 0], [1, 0, 0], [2, 0, 0]]])
    faces = np.vstack([
        box.faces,
        [[v, v + 1, v + 2]] * 2,   # collinear: zero area
        [[0, 0, 1]],               # repeated index
        [[v, v, v + 1]],           # repeated index, and collinear
    ])
    raw = trimesh.Trimesh(verts, faces, process=False)

    mesh, dropped = inspect_mesh.clean_mesh(raw)

    assert dropped == 4
    assert (mesh.area_faces > inspect_mesh.DEGENERATE_AREA).all()
    f = mesh.faces
    assert not ((f[:, 0] == f[:, 1]) | (f[:, 1] == f[:, 2]) | (f[:, 0] == f[:, 2])).any()
    assert len(raw.faces) == len(faces), "clean_mesh must not mutate its input"

    out = tmp_path / "part.3mf"
    scene = trimesh.Scene()
    scene.add_geometry(mesh, node_name="p", geom_name="p")
    scene.export(str(out))
    from build123d import Mesher   # the consumer that refused the real file

    shape = Mesher().read(str(out))[0]
    assert abs(shape.volume - 1000.0) < 1.0


def test_profile_cache_expires_when_printcad_changes(studio_profiles, tmp_path, monkeypatch):
    """elefant_foot_compensation was added to _corrections and the cached
    profile kept serving 0 until out/.profiles was deleted by hand: the
    fingerprint covered Bambu Studio's version and nothing of ours.
    """
    import print_profile

    monkeypatch.setattr(print_profile, "_code_hash", lambda: "code-A")
    fp_a = print_profile.studio_fingerprint()
    monkeypatch.setattr(print_profile, "_code_hash", lambda: "code-B")
    fp_b = print_profile.studio_fingerprint()
    assert fp_a != fp_b, "editing printcad's profile code must change the fingerprint"

    # And a changed fingerprint must actually regenerate, not just be recorded.
    monkeypatch.setattr(print_profile, "CACHE", tmp_path)
    calls: list[str] = []

    def fake_export(process, filament, filament2=None, extra=(), printer=None):
        calls.append(process)
        return {"layer_height": "0.2"}

    monkeypatch.setattr(print_profile, "_export_from_studio", fake_export)
    monkeypatch.setattr(print_profile, "studio_fingerprint", lambda: "fp-1")
    first = print_profile.base_profile("0.20mm Standard @BBL P2S")
    print_profile.base_profile("0.20mm Standard @BBL P2S")
    assert calls == ["0.20mm Standard @BBL P2S"], "second call must hit the cache"
    assert first["print_settings_id"].endswith(print_profile.PRESET_SUFFIX)
    assert first["_printcad_fingerprint"] == "fp-1"

    monkeypatch.setattr(print_profile, "studio_fingerprint", lambda: "fp-2")
    again = print_profile.base_profile("0.20mm Standard @BBL P2S")
    assert len(calls) == 2, "a new fingerprint must regenerate the profile"
    assert again["_printcad_fingerprint"] == "fp-2"


def test_contacts_fail_names_the_point():
    """jot_gauge: `fail contacts — a declared contact point has no surface
    beneath it` sat in report.json unactioned, because it did not say which
    of three points, or where it had landed. With coordinates the fix is a
    one-line read.
    """
    slab = trimesh.creation.box([40, 40, 5])
    slab.apply_translation([0, 0, 2.5])

    r = inspect_mesh.Report()
    inspect_mesh._check_contacts(
        r, slab, {"points": [[0, 0], [10, 0], [100, 100]], "tolerance": 0.2},
    )

    assert _status(r, "contacts") == inspect_mesh.FAIL
    detail = next(c for c in r.checks if c["name"] == "contacts")["detail"]
    assert "point 3" in detail
    assert "(100.00, 100.00)" in detail
    assert "point 1" not in detail, "only the missing point is named"


# --- Phase 2: the sweep -----------------------------------------------------

def test_sweep_smoke(tmp_parts, openscad):
    """Four pipeline defects hit every part before anyone noticed, and a fix
    made in ws2812_jig shipped again in ws2812_gauge. The sweep is the one
    command that applies a change to every part and says what moved; this
    proves it builds, records, and flags a regression.
    """
    import copy

    import sweep

    current = sweep.sweep(parts=["cube_scad", "slab_scad"], build_it=True, progress=False)

    assert set(current) == {"cube_scad", "slab_scad"}
    for name, row in current.items():
        assert row["status"] in ("pass", "warn"), f"{name}: {row}"
        assert row["checks"]["closed surface"] == "pass"
        assert row["checks"]["spec x"] == "pass"
        assert row["metrics"]["bodies"] == 1
    assert current["cube_scad"]["metrics"]["bbox_mm"] == [10.0, 10.0, 10.0]

    # Same state twice: nothing to say.
    lines, regressed = sweep.diff(current, current)
    assert lines == [] and not regressed

    # A check that used to pass and now fails is a regression, by name.
    broken = copy.deepcopy(current)
    broken["cube_scad"]["checks"]["spec x"] = "fail"
    broken["cube_scad"]["status"] = "fail"
    lines, regressed = sweep.diff(broken, current)
    assert regressed
    assert any("cube_scad: check 'spec x' pass -> fail" == line for line in lines)

    # A WARN appearing is reported but is not a regression: it is the
    # review list, not a failure.
    warned = copy.deepcopy(current)
    warned["slab_scad"]["checks"]["wall thickness"] = "warn"
    lines, regressed = sweep.diff(warned, current)
    assert not regressed
    assert any("slab_scad: check 'wall thickness' pass -> warn" == line
               or "slab_scad: new check 'wall thickness' = warn" == line for line in lines)


# --- Phase 4: model coordinates and declarative verification -----------------

def test_inspect_measures_in_model_coordinates(tmp_path):
    """jot_gauge: `fail contacts` for weeks. A single-object 3MF was loaded
    with force="mesh", which applied the plate-centring <item transform>, so
    the part was measured at x+128, y+128 while its spec was written in the
    part's own coordinates. Multi-object parts never had the offset.
    """
    import print_profile

    box = trimesh.creation.box([10, 20, 5])
    box.apply_translation([5, 10, 2.5])            # min corner at the origin
    out = tmp_path / "part.3mf"
    scene = trimesh.Scene()
    scene.add_geometry(box, node_name="p", geom_name="p")
    scene.export(str(out))
    print_profile.write_settings(out, {
        "printable_area": ["0x0", "256x0", "256x256", "0x256"],
        "print_settings_id": "x - printcad",
    })
    plated = trimesh.load(str(out), force="mesh")
    assert plated.bounds[0][0] > 100, "the fixture must really carry a plate offset"

    r = inspect_mesh.inspect(out, {"x": 10, "y": 20, "z": 5})
    assert r.metrics["bbox_min"] == [0.0, 0.0, 0.0]
    assert _status(r, "spec x") == inspect_mesh.PASS


def test_points_fails_on_a_solid_where_void_declared():
    """ws2812_gauge shipped with zero slots: watertight, one body, on spec.
    A declared void where the slot should be is the one-line FAIL it lacked.
    """
    slab = trimesh.creation.box([40, 20, 6])
    slab.apply_translation([20, 10, 3])
    r = inspect_mesh.Report()
    inspect_mesh._check_points(r, slab, {
        "slot open": [[20, 10, 5.5], "void"],
        "plate solid": [[20, 10, 1.0], "solid"],
    })
    assert _status(r, "points") == inspect_mesh.FAIL
    detail = next(c for c in r.checks if c["name"] == "points")["detail"]
    assert "'slot open'" in detail and "is solid, expected void" in detail
    assert "plate solid" not in detail, "only the failing point is named"


def test_points_passes_the_jig_pattern():
    slab = trimesh.creation.box([40, 20, 6])
    slab.apply_translation([20, 10, 3])
    groove = trimesh.creation.box([50, 1.6, 3])
    groove.apply_translation([20, 10, 5.5])
    part = trimesh.boolean.difference([slab, groove])
    r = inspect_mesh.Report()
    inspect_mesh._check_points(r, part, {
        "slot open": [[20, 10, 5.5], "void"],
        "plate solid": [[20, 10, 1.0], "solid"],
        "fin solid": [[20, 13, 5.5], "solid"],
    })
    assert _status(r, "points") == inspect_mesh.PASS


def test_bodies_declared_count_passes_and_off_by_one_fails():
    """switch_case_logo (17 glyphs) and D13_case (4) were permanent WARNs a
    person re-read every build; a boolean breaking 4 -> 5 looked identical.
    """
    parts = [trimesh.creation.box([5, 5, 5]) for _ in range(3)]
    for i, b in enumerate(parts):
        b.apply_translation([i * 20, 0, 0])
    mesh = trimesh.util.concatenate(parts)

    r = inspect_mesh.Report()
    inspect_mesh._check_integrity(r, mesh, expect=3)
    assert _status(r, "bodies") == inspect_mesh.PASS

    r = inspect_mesh.Report()
    inspect_mesh._check_integrity(r, mesh, expect=2)
    assert _status(r, "bodies") == inspect_mesh.FAIL

    r = inspect_mesh.Report()
    inspect_mesh._check_integrity(r, mesh)          # undeclared: the old WARN
    assert _status(r, "bodies") == inspect_mesh.WARN


def test_openings_counts_rings_and_checks_size():
    """micro_gauge: a 0.1 mm membrane across the funnel mouth at z=0 — one
    interior ring expected, none present — was explained away as a sampling
    artefact. Counting rings at the height does not have an opinion.
    """
    plate = trimesh.creation.box([60, 40, 6])
    plate.apply_translation([30, 20, 3])
    b1 = trimesh.creation.cylinder(radius=5, height=10)
    b1.apply_translation([15, 20, 3])
    b2 = trimesh.creation.cylinder(radius=3, height=10)
    b2.apply_translation([45, 20, 3])
    part = trimesh.boolean.difference([plate, b1, b2])

    r = inspect_mesh.Report()
    inspect_mesh._check_openings(r, part, "bores", {"z": 3.0, "count": 2})
    assert _status(r, "openings bores") == inspect_mesh.PASS

    r = inspect_mesh.Report()
    inspect_mesh._check_openings(r, part, "bores", {"z": 3.0, "count": 1})
    assert _status(r, "openings bores") == inspect_mesh.FAIL

    r = inspect_mesh.Report()
    inspect_mesh._check_openings(r, part, "big", {"z": 3.0, "count": 2, "min": [9.8, 9.8]})
    assert _status(r, "openings big") == inspect_mesh.PASS
    r = inspect_mesh.Report()
    inspect_mesh._check_openings(r, part, "big", {"z": 3.0, "count": 2, "min": [12.0, 12.0]})
    assert _status(r, "openings big") == inspect_mesh.FAIL

    # A range: through-bores show at every level; a membrane at the bottom
    # would not.
    r = inspect_mesh.Report()
    inspect_mesh._check_openings(r, part, "through", {"z": [0.05, 5.95], "count": 2})
    assert _status(r, "openings through") == inspect_mesh.PASS
    skinned = trimesh.util.concatenate([part, _skin(60, 40)])
    r = inspect_mesh.Report()
    inspect_mesh._check_openings(r, skinned, "through", {"z": [0.05, 5.95], "count": 2})
    assert _status(r, "openings through") == inspect_mesh.FAIL


def _skin(x, y):
    """A 0.1 mm plate over the bed face: the micro_gauge membrane."""
    s = trimesh.creation.box([x, y, 0.1])
    s.apply_translation([x / 2, y / 2, 0.05])
    return s


def test_contacts_model_origin():
    """The jot_gauge fix: points written in the part's own coordinates."""
    slab = trimesh.creation.box([100, 40, 5])
    slab.apply_translation([0, 0, 2.5])           # centred on the origin
    pad = trimesh.creation.box([20, 20, 5])
    pad.apply_translation([0, -40, 2.5])          # a rib to the rear, top at z=5
    part = trimesh.util.concatenate([slab, pad])

    r = inspect_mesh.Report()
    inspect_mesh._check_contacts(r, part, {
        "origin": "model", "points": [[-30, 0], [30, 0], [0, -40]], "tolerance": 0.2})
    assert _status(r, "contacts") == inspect_mesh.PASS

    r = inspect_mesh.Report()
    inspect_mesh._check_contacts(r, part, {
        "origin": "model", "points": [[-30, 0], [30, 0], [0, -60]], "tolerance": 0.2})
    assert _status(r, "contacts") == inspect_mesh.FAIL
    assert "point 3" in next(c for c in r.checks if c["name"] == "contacts")["detail"]


def test_fits_profile_walks_a_measured_table():
    """micro_tray v2: the chamfer between two known widths was guessed at
    14.7 deg and was really 32.8 deg. A measured profile at three heights is
    what `taper`'s straight line cannot express.
    """
    part = _cradle(floor_w=123.0, rim_w=136.0, depth=12.0)   # a straight taper
    straight = [[0.0, 123.0, 123.0], [12.0, 136.0, 136.0]]
    bulged = [[0.0, 123.0, 123.0], [6.0, 140.0, 140.0], [12.0, 136.0, 136.0]]

    r = inspect_mesh.Report()
    inspect_mesh._check_fit(r, part, "cradle", {
        "object": [136.0, 136.0], "profile": straight, "clearance": -0.25, "depth": 12.0})
    assert _status(r, "fits cradle") == inspect_mesh.PASS

    r = inspect_mesh.Report()
    inspect_mesh._check_fit(r, part, "cradle", {
        "object": [136.0, 136.0], "profile": bulged, "clearance": -0.25, "depth": 12.0})
    assert _status(r, "fits cradle") == inspect_mesh.FAIL, \
        "an object wider mid-height than the straight taper allows must not fit"


def test_spec_nudge_only_when_nothing_is_declared():
    box = trimesh.creation.box([10, 10, 10])
    box.apply_translation([5, 5, 5])
    r = inspect_mesh.Report()
    inspect_mesh._inspect_size_material_orientation(r, box, None, watertight=True)
    assert _status(r, "spec") == inspect_mesh.WARN

    r = inspect_mesh.Report()
    inspect_mesh._inspect_size_material_orientation(
        r, box, {"retains": {"x": {"min_depth": 1}}}, watertight=True)
    assert _status(r, "spec") is None, "a gauge that declares a feature has chosen"


# --- Phase 5: the thickness check says where, and ignores edges --------------

def _chamfered_socket():
    """A block with a round pocket whose rim carries a 45 deg chamfer: the
    gridfinity socket shape that put ~10% 'thin' on every baseplate."""
    block = trimesh.creation.box([40, 40, 10])
    block.apply_translation([0, 0, 5])
    pocket = trimesh.creation.cylinder(radius=10, height=8)
    pocket.apply_translation([0, 0, 6])            # z 2..10
    cone = trimesh.creation.cone(radius=12, height=12)   # base r=12 at z=0, apex z=12
    cone.apply_transform(trimesh.transformations.rotation_matrix(np.pi, [1, 0, 0]))
    cone.apply_translation([0, 0, 10])              # base r=12 at z=10, r=10 at z=8
    return trimesh.boolean.difference([block, pocket, cone])


def _slab_with_fin(fin_w=0.4):
    slab = trimesh.creation.box([40, 20, 3])
    slab.apply_translation([0, 0, 1.5])
    fin = trimesh.creation.box([20, fin_w, 5])
    fin.apply_translation([0, 0, 5.5])              # z 3..8, on the slab
    return trimesh.boolean.union([slab, fin])


def test_thickness_quiet_on_chamfered_socket():
    """nook_plate_4x4: thin_fraction 0.109 from socket chamfer knife-edges.
    A ray into a chamfer face leaves through the adjacent face a fraction of
    a millimetre away; the two faces are 45 deg apart, not looking at each
    other. That is an edge, not a wall."""
    r = inspect_mesh.Report()
    inspect_mesh._check_thickness(r, _chamfered_socket(), None)
    assert _status(r, "wall thickness") == inspect_mesh.PASS, \
        next(c for c in r.checks if c["name"] == "wall thickness")["detail"]


def test_thickness_loud_on_a_0p4_fin_and_says_where():
    """ws2812_jig: 0.42 mm fins between slots, caught by the user reasoning
    because the WARN was buried under gridfinity noise. It must fire, and it
    must say the fin is where the thin material is."""
    r = inspect_mesh.Report()
    inspect_mesh._check_thickness(r, _slab_with_fin(0.4), None)
    assert _status(r, "wall thickness") == inspect_mesh.WARN
    lo, hi = r.metrics["thin_bounds"]
    assert lo[2] >= 2.9, "thin material is on the fin, above the slab"
    assert hi[1] - lo[1] < 1.0, "thin material is the 0.4 mm fin, not the slab"
    assert "z[" in next(c for c in r.checks if c["name"] == "wall thickness")["detail"]


def test_thickness_loud_on_a_tapered_fin():
    """A V-slot fin with 15 deg flanks is 30 deg off antiparallel and is
    still a wall — guards the 40 deg tolerance from being tightened."""
    from shapely.geometry import Polygon

    wedge = trimesh.creation.extrude_polygon(Polygon([(-1, 0), (1, 0), (0, 3.732)]), 20)
    wedge.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))
    wedge.apply_translation([0, 10, 3])             # tip up, on the slab
    slab = trimesh.creation.box([40, 20, 3])
    slab.apply_translation([0, 0, 1.5])
    part = trimesh.util.concatenate([slab, wedge])
    r = inspect_mesh.Report()
    inspect_mesh._check_thickness(r, part, None)
    assert _status(r, "wall thickness") == inspect_mesh.WARN
    lo, hi = r.metrics["thin_bounds"]
    assert lo[2] > 5.0, "only the tip of the wedge is under 0.8 mm"


def test_thickness_ignores_a_neighbouring_body():
    a = trimesh.creation.box([10, 10, 10])
    b = trimesh.creation.box([10, 10, 10])
    b.apply_translation([10.3, 0, 0])               # 0.3 mm gap
    r = inspect_mesh.Report()
    inspect_mesh._check_thickness(r, trimesh.util.concatenate([a, b]), None)
    assert _status(r, "wall thickness") == inspect_mesh.PASS


def test_thickness_reports_a_membrane_at_z0():
    """micro_gauge: a 0.1 mm skin across the funnel mouth, explained away as
    'rays cast down the opening register as near-zero thickness'. A ray into
    open air returns nothing; 0.1 mm is a face 0.1 mm away. The WARN must
    carry the location so it cannot be waved off as a statistic."""
    ring = trimesh.creation.annulus(r_min=20, r_max=25, height=10)
    ring.apply_translation([0, 0, 5])
    part = trimesh.util.concatenate([ring, _skin(50, 50)])
    r = inspect_mesh.Report()
    inspect_mesh._check_thickness(r, part, None)
    assert _status(r, "wall thickness") == inspect_mesh.WARN
    lo, hi = r.metrics["thin_bounds"]
    assert hi[2] <= 0.15, "the thin material is the skin at the bed"


def test_min_wall_declared_makes_a_breach_fail():
    r = inspect_mesh.Report()
    inspect_mesh._check_thickness(r, _slab_with_fin(0.4), {"min_wall": 0.8})
    assert _status(r, "wall thickness") == inspect_mesh.FAIL
    r = inspect_mesh.Report()
    inspect_mesh._check_thickness(r, _slab_with_fin(1.2), {"min_wall": 0.8})
    assert _status(r, "wall thickness") == inspect_mesh.PASS


def test_thickness_ignores_a_shell_boundary_buried_in_solid():
    """D13_case: a 0.25 mm fill slab unioned face-to-face under the crate
    floor. Its top face is a real face in the mesh, 0.25 mm from its bottom,
    but there is 3 mm of solid beyond it, not air — the slicer merges the
    touching shells. A wall has air on the far side."""
    body = trimesh.creation.box([40, 40, 6])
    body.apply_translation([0, 0, 3.25])            # z 0.25..6.25
    slab = trimesh.creation.box([40, 40, 0.25])
    slab.apply_translation([0, 0, 0.125])           # z 0..0.25, touching
    r = inspect_mesh.Report()
    inspect_mesh._check_thickness(r, trimesh.util.concatenate([body, slab]), None)
    assert _status(r, "wall thickness") == inspect_mesh.PASS, \
        next(c for c in r.checks if c["name"] == "wall thickness")["detail"]


# --- Phase 6: material around a hole; a lip above the bed --------------------

def _stretcher(bore_y, countersink=False):
    """104 x 38 x 7.85 plate with a 5.5 mm bore at (72.5, bore_y): the
    upper_stretcher reference (y 13 mm off centre) or the fix (centred)."""
    plate = trimesh.creation.box([104, 38, 7.85])
    plate.apply_translation([72.5, 72.72, 7.85 / 2])
    bore = trimesh.creation.cylinder(radius=2.75, height=12, sections=48)
    bore.apply_translation([72.5, bore_y, 7.85 / 2])
    cutters = [bore]
    if countersink:
        cone = trimesh.creation.cone(radius=4.75, height=2.6 * 4.75 / 2.0, sections=48)
        cone.apply_translation([72.5, bore_y, 0])       # r 4.75 at z=0 -> 2.75 at z=2.6
        cutters.append(cone)
    return trimesh.boolean.difference([plate, *cutters])


def test_hole_margin_warns_on_the_stretcher_geometry():
    """upper_stretcher's reference: 5.5 mm bore, 3.25 mm from the edge,
    countersink coring the bottom 2.6 mm. The one part that cracked in
    service; nobody would have declared that hole in a spec."""
    r = inspect_mesh.Report()
    inspect_mesh._check_hole_margins(r, _stretcher(bore_y=59.72))
    assert _status(r, "hole margins") == inspect_mesh.WARN
    h = r.metrics["holes"][0]
    assert abs(h["dia"] - 5.5) < 0.2 and abs(h["min_wall"] - 3.25) < 0.2

    r = inspect_mesh.Report()
    inspect_mesh._check_hole_margins(r, _stretcher(bore_y=59.72, countersink=True))
    assert _status(r, "hole margins") == inspect_mesh.WARN
    assert r.metrics["holes"][0]["min_wall"] < 1.6, "the countersink level is the thinnest"


def test_hole_margin_quiet_when_centred():
    r = inspect_mesh.Report()
    inspect_mesh._check_hole_margins(r, _stretcher(bore_y=72.72))
    assert _status(r, "hole margins") == inspect_mesh.PASS
    assert abs(r.metrics["holes"][0]["min_wall"] - 16.25) < 0.2


def test_hole_margin_ignores_square_pockets_and_slots():
    """ws2812_jig's LED pocket is 10.2 x 9.9 and 2 mm from nothing; a square
    is not a screw hole and must not be reported as one."""
    plate = trimesh.creation.box([60, 20, 6])
    plate.apply_translation([30, 10, 3])
    square = trimesh.creation.box([8, 8, 10])
    square.apply_translation([6, 10, 3])              # 2 mm from the x=0 edge
    slot = trimesh.creation.box([2, 12, 10])
    slot.apply_translation([50, 10, 3])
    part = trimesh.boolean.difference([plate, square, slot])
    r = inspect_mesh.Report()
    inspect_mesh._check_hole_margins(r, part)
    assert _status(r, "hole margins") != inspect_mesh.WARN
    assert all(h["roundness"] < 0.85 for h in r.metrics["holes"])


def test_bed_skirt_warns_on_a_lip_above_the_plate():
    """micro_gauge: a foot ring the funnel overhung at the bed. The inner
    opening was sectioned and correct; the outside was never checked."""
    foot = trimesh.creation.cylinder(radius=15, height=0.5)
    foot.apply_translation([0, 0, 0.25])
    body = trimesh.creation.cylinder(radius=20, height=9.5)
    body.apply_translation([0, 0, 0.5 + 4.75])
    r = inspect_mesh.Report()
    inspect_mesh._check_bed_skirt(r, trimesh.util.concatenate([foot, body]))
    assert _status(r, "bed skirt") == inspect_mesh.WARN


def test_bed_skirt_quiet_on_a_chamfered_base_and_a_stepped_foot():
    # 1 mm 45 deg chamfer at the bed: grows one mm a side over the first mm.
    lo = [[x, y, 0] for x in (-19, 19) for y in (-19, 19)]
    hi = [[x, y, z] for x in (-20, 20) for y in (-20, 20) for z in (1, 10)]
    chamfered = trimesh.convex.convex_hull(np.array(lo + hi))
    r = inspect_mesh.Report()
    inspect_mesh._check_bed_skirt(r, chamfered)
    assert _status(r, "bed skirt") is None

    # A gridfinity-style foot: 35.6 -> 37.2 mm over 0.8 mm, body far above.
    lo = [[x, y, 0] for x in (-17.8, 17.8) for y in (-17.8, 17.8)]
    mid = [[x, y, z] for x in (-18.6, 18.6) for y in (-18.6, 18.6) for z in (0.8, 5)]
    foot = trimesh.convex.convex_hull(np.array(lo + mid))
    r = inspect_mesh.Report()
    inspect_mesh._check_bed_skirt(r, foot)
    assert _status(r, "bed skirt") is None


# --- Phase 8: the pipeline itself, end to end -------------------------------

def _write_minimal_3mf(path: Path, settings: dict) -> Path:
    """A ZIP with just the member check_support_agreement reads."""
    import json as _json
    import zipfile

    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Metadata/project_settings.config", _json.dumps(settings))
    return path


def test_support_agreement_warns_when_geometry_and_settings_disagree(tmp_path):
    """D13_case and solar_visor both shipped a 3MF whose geometry asked for
    supports and whose settings said enable_support=0.

    Two places express the same judgement — the overhang measurement and the
    print settings written into the file — and nothing made them agree, so a
    part could arrive at the slicer confidently telling it not to support a
    genuinely steep wall. The check does not decide which side is right; it
    says they disagree, which is the part a person has to settle.

    It lived in cli.py, reachable only by running ./cad check, which is why it
    had no test until now.
    """
    report = inspect_mesh.Report()
    report.metrics["overhang_wall_mm2"] = 400.0
    report.metrics["overhang_mm2"] = 500.0

    off = _write_minimal_3mf(tmp_path / "off.3mf", {"enable_support": "0"})
    inspect_mesh.check_support_agreement(report, off, "d13_case")
    assert _status(report, "support agreement") == inspect_mesh.WARN
    detail = next(c for c in report.checks if c["name"] == "support agreement")["detail"]
    assert "400 mm2" in detail
    assert "80%" in detail, "the wall share of flagged overhang tells you if it is real"
    assert "d13_case" in detail, "the fix goes in this part's print.json"

    # Settings that already ask for supports: the two agree, so say nothing.
    on_report = inspect_mesh.Report()
    on_report.metrics.update(report.metrics)
    on = _write_minimal_3mf(tmp_path / "on.3mf", {"enable_support": "1"})
    inspect_mesh.check_support_agreement(on_report, on, "d13_case")
    assert _status(on_report, "support agreement") is None

    # An old out/ directory holding a part.stl carries no settings to disagree
    # with, and must not be reported as if it did.
    stl_report = inspect_mesh.Report()
    stl_report.metrics.update(report.metrics)
    inspect_mesh.check_support_agreement(stl_report, tmp_path / "part.stl", "d13_case")
    assert _status(stl_report, "support agreement") is None

    # Bridge-only overhang is the gridfinity-base pattern; flagging it would
    # make this warning noise, so no wall area means no check at all.
    bridge = inspect_mesh.Report()
    bridge.metrics["overhang_wall_mm2"] = 0.0
    bridge.metrics["overhang_mm2"] = 500.0
    inspect_mesh.check_support_agreement(bridge, off, "d13_case")
    assert _status(bridge, "support agreement") is None


def _project_settings(threemf: Path) -> dict:
    import json as _json
    import zipfile

    with zipfile.ZipFile(threemf) as z:
        return _json.loads(z.read("Metadata/project_settings.config"))


def _model_xml(threemf: Path) -> str:
    import zipfile

    with zipfile.ZipFile(threemf) as z:
        return z.read("3D/3dmodel.model").decode("utf-8")


def _pipeline(tmp_parts, monkeypatch, tmp_path, name="cube_scad"):
    """Build a fixture part through the real pipeline with only Bambu Studio
    stubbed out — every correction, the suffix, the plate offset and the ZIP
    rewrite run exactly as they do for a real part."""
    from conftest import require_studio_profiles

    require_studio_profiles()
    import json as _json

    import build
    import print_profile

    # tmp_parts stubs _attach_settings out (the Studio round trip is not what
    # most tests are about); these tests are specifically about it, so put the
    # real one back. It is captured at import, before any fixture runs.
    monkeypatch.setattr(build, "_attach_settings", REAL_ATTACH_SETTINGS)

    exported = _json.loads((PROJ / "tests" / "fixtures" / "exported_settings.json").read_text())
    def _export(process, filament, filament2=None, extra=(), printer=None):
        # The real one applies the P2S corrections on its way back, so the
        # stub does too: the fixture holds Studio's *raw* wrong values. With a
        # second filament it also widens the per-slot keys, exactly as the
        # real export path does — otherwise a two-material test would assert
        # against a shape the pipeline never produces.
        cfg = print_profile._corrections(dict(exported))
        # The real export resolves the filament that was actually loaded, so
        # its id comes back in the config -- verified against the cached
        # profiles in out/.profiles/, where the PETG HF profile carries
        # ["Bambu PETG HF @BBL P2S 0.4 nozzle"]. The fixture holds a PLA id
        # because that is what it was captured from; a stub that returned it
        # whatever was asked for would make every filament test measure the
        # stub rather than the pipeline.
        ids = [filament] + ([filament2] if filament2 else []) + list(extra)
        cfg["filament_settings_id"] = ids
        if len(ids) > 1:
            cfg = print_profile._widen_filament_keys(cfg, len(ids))
        # And each slot's values come from its own preset. Without this a PETG
        # part kept the fixture's PLA temperature on a Standard hotend; High
        # Flow applies the presets again later, which hid it.
        return print_profile._apply_presets(cfg, ids)

    monkeypatch.setattr(print_profile, "_export_from_studio", _export)
    monkeypatch.setattr(print_profile, "CACHE", tmp_path / "profiles")
    monkeypatch.setattr(print_profile, "studio_fingerprint", lambda: "fp-test")
    return build.build(name)


def test_pipeline_end_to_end_writes_authoritative_settings(
        tmp_parts, tmp_path, monkeypatch, openscad):
    """Four defects reached every part built here, and none had a test,
    because the only route to the code that carries them was a real Bambu
    Studio round trip:

      * every part opened half off the plate — modelled about the origin,
        while the P2S plate's origin is its front-left corner;
      * the process was named after a stock preset, so Studio matched it,
        loaded that preset's values and silently discarded ours — the part
        said "0.12mm High Quality" and printed with Classic walls;
      * elefant_foot_compensation exported as 0 rather than the 0.15 every
        P2S process inherits, squashing the first layer of every part;
      * quality's outer wall was sped up to 120 mm/s, discarding the one
        mechanism the intent exists to provide.

    With _export_from_studio stubbed the rest of the pipeline is testable in
    under a second, so this asserts the whole way through to the bytes in the
    3MF rather than to any intermediate dict.
    """
    threemf = _pipeline(tmp_parts, monkeypatch, tmp_path)
    cfg = _project_settings(threemf)

    import print_profile

    assert cfg["print_settings_id"].endswith(print_profile.PRESET_SUFFIX), (
        "a stock preset name makes Studio load its own values and drop ours"
    )
    assert cfg["elefant_foot_compensation"] == "0.15", (
        "the correction must survive all the way into the file, not just _corrections"
    )
    assert cfg["printable_area"][2] == "256x256", "the P2S bed is 256x256, not 200x200"
    assert cfg["curr_bed_type"] == "Textured PEI Plate", (
        "the P2S explicitly does not support the Cool Plate"
    )
    assert not [k for k in cfg if k.startswith("_printcad")], (
        "cache bookkeeping must not reach the file Studio reads"
    )

    # The plate offset goes in the <item> transform, so the part arrives
    # centred without the mesh coordinates moving. The fixture is
    # cube([10,10,10]), corner on the origin: centred means its middle at the
    # bed's middle, an offset of +123, not the +128 this once asserted (which
    # left the cube at 128..138 and a 169 mm remix off the bed).
    import re

    xml = _model_xml(threemf)
    transforms = re.findall(r'transform="([^"]+)"', xml)
    assert transforms, "the 3MF must carry a build item transform"
    x0, x1, y0, y1 = print_profile.item_bounds(xml)
    assert abs((x0 + x1) / 2 - 128.0) < 1e-3 and abs((y0 + y1) / 2 - 128.0) < 1e-3, (
        f"expected the part centred on the 256 mm bed, got x {x0}..{x1} y {y0}..{y1}"
    )
    assert min(float(v) for v in re.findall(r'<vertex x="([^"]+)"', xml)) == pytest.approx(0.0), (
        "the mesh itself must stay in the model frame; only the item moves"
    )

    # ...and the checker still measures the part where it was modelled. This
    # is the pairing that broke once: the offset was applied to the mesh, so
    # ./cad check reported a part sitting at x=123..133.
    spec = {"x": 10.0, "y": 10.0, "z": 10.0, "tolerance": 0.05}
    report = inspect_mesh.inspect(threemf, spec)
    assert report.metrics["bbox_min"] == [0.0, 0.0, 0.0], (
        f"inspect must read model coordinates, got {report.metrics['bbox_min']}"
    )
    assert _status(report, "spec x") == inspect_mesh.PASS


def test_pipeline_end_to_end_honours_quality_intent(
        tmp_parts, tmp_path, monkeypatch, openscad):
    """The same build with {"intent": "quality"}: Bambu's 60 mm/s outer wall
    has to survive the preset, the clamp and the 3MF write.

    Asserting print_intent.PRESETS alone proved the preset was right and said
    nothing about whether the value reached the file — and it is the file the
    slicer reads.
    """
    import json as _json

    (tmp_parts / "cube_scad" / "print.json").write_text(_json.dumps({"intent": "quality"}))

    threemf = _pipeline(tmp_parts, monkeypatch, tmp_path)
    cfg = _project_settings(threemf)

    assert cfg["outer_wall_speed"] == "60", (
        "quality's mechanism is the slow outer wall; 120 threw it away"
    )
    assert cfg["layer_height"] == "0.12"
    assert cfg["wall_loops"] == "3"
    assert cfg["print_settings_id"] == \
        "0.12mm High Quality @BBL P2S - printcad", (
            "the process follows the intent, and still carries the suffix"
        )


@pytest.mark.parametrize("filament, want", [
    (None, "225"),                                     # PLA Basic 220 + 5
    ("Bambu PETG Basic @BBL P2S 0.4 nozzle", "255"),   # PETG Basic 250 + 5
])
def test_strength_bumps_the_loaded_filaments_own_temperature(
        tmp_parts, tmp_path, monkeypatch, openscad, filament, want):
    """strength's +5 C is over the filament loaded, not over PLA.

    It was a fixed 225 until 2026-12-19: PETG Basic strength parts (both
    wreath hangers, curtain_rod_cup) went to the printer 25 C under Bambu's
    own PETG preset -- colder, so weaker layer bonds, from the intent whose
    whole point is layer bonding.
    """
    import json as _json

    pj = {"intent": "strength"}
    if filament:
        pj["filament"] = filament
    (tmp_parts / "cube_scad" / "print.json").write_text(_json.dumps(pj))

    cfg = _project_settings(_pipeline(tmp_parts, monkeypatch, tmp_path))
    temp = cfg["nozzle_temperature"]
    assert (temp[0] if isinstance(temp, list) else temp) == want


# --- the filament side of the preset-suffix defect --------------------------
# print_settings_id was suffixed in 2026-08; filament_settings_id was not, and
# the consequence sat known-but-unfixed until a part needed a filament-side
# value. Studio resolves the bare stock name against its own installed preset
# and, on a match, loads THAT preset's values and discards the file's --
# exactly the mechanism already documented for the process side.
#
# Confirmed live on parts/upper_stretcher 2026-09-02: the strength intent wrote
# nozzle_temperature 225 into project_settings.config and Studio's filament
# dialog showed the stock 220. The file looked correct and printed wrong, which
# is the failure mode worth a test rather than a comment.


def test_filament_settings_id_carries_the_preset_suffix(
        tmp_parts, tmp_path, monkeypatch, openscad):
    """A bare stock filament name is silently overridden by Studio."""
    import json as _json

    (tmp_parts / "cube_scad" / "print.json").write_text(_json.dumps({
        "intent": "standard",
        "filament": "Generic PETG @BBL P2S",
    }))

    threemf = _pipeline(tmp_parts, monkeypatch, tmp_path)
    cfg = _project_settings(threemf)

    import print_profile

    ids = cfg["filament_settings_id"]
    assert isinstance(ids, list) and ids, "filament_settings_id must be a list"
    assert ids[0].endswith(print_profile.PRESET_SUFFIX), (
        f"filament_settings_id {ids[0]!r} is a stock preset name — Studio will "
        "match it and drop every filament value in this file"
    )


def test_filament_overrides_reach_the_file(
        tmp_parts, tmp_path, monkeypatch, openscad):
    """A third-party roll needs filament-side values the stock preset has wrong.

    The Giantarm PETG case: the label says 220-250 C and Bambu's Generic PETG
    runs 255, above the roll's own ceiling. Naming the filament cannot express
    that, so print.json carries filament_overrides -- and they are worthless
    unless they arrive in the file.
    """
    import json as _json

    (tmp_parts / "cube_scad" / "print.json").write_text(_json.dumps({
        "intent": "standard",
        "filament": "Generic PETG @BBL P2S",
        "filament_overrides": {
            "nozzle_temperature": ["240"],
            "filament_max_volumetric_speed": ["10"],
        },
    }))

    threemf = _pipeline(tmp_parts, monkeypatch, tmp_path)
    cfg = _project_settings(threemf)

    assert cfg["nozzle_temperature"] == ["240"], (
        "the roll's label caps at 250 C; the stock profile's 255 must not win"
    )
    assert cfg["filament_max_volumetric_speed"] == ["10"]


def test_giantarm_petg_recipe_reaches_the_file(
        tmp_parts, tmp_path, monkeypatch, openscad):
    """The named third-party recipe, end to end.

    test_filament_overrides_reach_the_file proves the mechanism with arbitrary
    numbers. This proves the actual recipe the desiccant family prints with,
    because a constant nobody builds from is a constant nobody has confirmed.

    The number that matters is the temperature: Generic PETG @BBL P2S runs
    255 C and this roll's own label caps at 250, so shipping the base preset
    unmodified asks the roll to run above its rated maximum.
    """
    import json as _json

    import print_intent

    (tmp_parts / "cube_scad" / "print.json").write_text(_json.dumps({
        "intent": "standard",
        "filament": print_intent.GIANTARM_PETG_BASE,
        "filament_overrides": print_intent.GIANTARM_PETG,
    }))

    threemf = _pipeline(tmp_parts, monkeypatch, tmp_path)
    cfg = _project_settings(threemf)

    assert cfg["nozzle_temperature"] == ["240"], (
        "the roll's label caps at 250 C; Generic PETG's stock 255 must not win"
    )
    assert float(cfg["nozzle_temperature"][0]) <= 250.0, (
        "never write a temperature above the spool label's stated maximum"
    )
    assert float(cfg["nozzle_temperature_initial_layer"][0]) <= 250.0

    # The bed. Studio's export flattens every plate temperature to the PLA
    # value (45) even for a PETG filament -- the same defect class as
    # filament_type coming back ["PLA"]. PETG at 45 C warps off the plate, and
    # this was found in a built 3MF that was about to be printed.
    #
    # curr_bed_type picks which family Studio reads, so assert the one in use
    # (Textured PEI) AND sweep the rest: a plate temperature left at 45 is one
    # plate-change away from being the live value.
    assert cfg["textured_plate_temp"] == ["70"], (
        "the P2S runs a Textured PEI plate; 45 C is PLA's number and PETG lifts"
    )
    assert cfg["textured_plate_temp_initial_layer"] == ["70"]
    for key, value in cfg.items():
        if key.endswith(("plate_temp", "plate_temp_initial_layer")):
            if key.startswith(("cool_plate", "supertack_plate")):
                continue  # genuinely low-temperature plates, not PETG's
            assert value == ["70"], (
                f"{key} is {value} — a PLA bed temperature left on a PETG part"
            )

    assert cfg["filament_max_volumetric_speed"] == ["10"], (
        "an unknown roll is the wrong place to chase flow"
    )
    assert cfg["filament_type"] == ["PETG"]


def test_single_filament_petg_reports_its_real_type(
        tmp_parts, tmp_path, monkeypatch, openscad):
    """filament_type was only corrected on the two-filament path, so a plain
    PETG part shipped saying PLA.

    Studio's export flattens this key. Established by comparing two real
    cached profiles for the SAME filament (out/.profiles/, PETG HF):

        one filament   filament_type ['PLA']          <- wrong
        two filaments  filament_type ['PLA', 'PETG']  <- right

    The two-material path is only correct because _widen_filament_keys
    re-derives it from filament_settings_id; nothing did that for one
    filament. Confirmed in a built 3MF: parts/dessicant_gate prints PETG and
    carries ['PLA'].

    filament_flow_ratio is NOT asserted here. It looked like the same defect
    (['1'] single, ['0.98'] dual, against 0.95 in Generic PETG @base) but
    neither exported value matches the profile chain, so the rule producing
    them is not understood. A test asserting a number whose mechanism is
    unknown pins in a guess.
    """
    import json as _json

    (tmp_parts / "cube_scad" / "print.json").write_text(_json.dumps({
        "intent": "standard",
        "filament": "Generic PETG @BBL P2S",
    }))

    threemf = _pipeline(tmp_parts, monkeypatch, tmp_path)
    cfg = _project_settings(threemf)

    assert cfg["filament_type"] == ["PETG"], (
        f"a PETG part reported {cfg['filament_type']} — the export flattens "
        "this to PLA and it was only fixed for two-material prints"
    )


# --- PETG as a support interface -------------------------------------------
# A real clog on this project: a PLA part with a PETG support interface, built
# from a profile whose prime tower was off. Every check of the day passed --
# the geometry was fine, and nothing looked at the two-material settings at
# all. These cases are the settings that make that combination safe.


def _interface_settings(**over) -> dict:
    """A minimal two-material config, safe unless a test breaks one key."""
    cfg = {
        "filament_settings_id": ["Bambu PLA Basic @BBL P2S",
                                 "Bambu PETG HF @BBL P2S 0.4 nozzle"],
        # Studio's export really does flatten this to PLA for both slots.
        "filament_type": ["PLA"],
        "support_interface_filament": "2",
        "enable_prime_tower": "1",
        "flush_into_support": "0",
        "flush_multiplier": "1",
        "flush_volumes_matrix": ["0", "280", "280", "0"],
    }
    cfg.update(over)
    return cfg


def _petg_report(tmp_path, **over):
    import json as _json
    import zipfile as _zip

    f = tmp_path / "part.3mf"
    with _zip.ZipFile(f, "w") as z:
        z.writestr("Metadata/project_settings.config",
                   _json.dumps(_interface_settings(**over)))
    report = inspect_mesh.Report()
    inspect_mesh.check_petg_interface(report, f, "petg_part")
    return report


def test_petg_interface_passes_when_settings_are_safe(tmp_path):
    report = _petg_report(tmp_path)
    assert _status(report, "petg interface") == inspect_mesh.PASS


def test_petg_interface_fails_without_a_prime_tower(tmp_path):
    """The clog. Bambu's exported P2S default is enable_prime_tower=0, so a
    part lands here unless something sets it: the filament change has nowhere
    to purge and one material sits in the melt zone at the other's
    temperature.
    """
    report = _petg_report(tmp_path, enable_prime_tower="0")

    assert _status(report, "petg interface") == inspect_mesh.FAIL
    detail = [c["detail"] for c in report.checks if c["name"] == "petg interface"][0]
    assert "prime_tower" in detail


def test_petg_interface_fails_when_flushing_into_the_support(tmp_path):
    """ON by default, and it dumps the purge into the one surface whose whole
    job is not to bond to the part."""
    report = _petg_report(tmp_path, flush_into_support="1")

    assert _status(report, "petg interface") == inspect_mesh.FAIL
    detail = [c["detail"] for c in report.checks if c["name"] == "petg interface"][0]
    assert "flush_into_support" in detail


def test_petg_interface_fails_on_too_small_a_purge(tmp_path):
    """A 0.5x multiplier is what the reported PVA/PETG jam was running: too
    short a flush leaves half-mixed material to cook at the next
    temperature."""
    report = _petg_report(tmp_path, flush_multiplier="0.5")

    assert _status(report, "petg interface") == inspect_mesh.FAIL
    detail = [c["detail"] for c in report.checks if c["name"] == "petg interface"][0]
    assert "purge volume" in detail


def test_petg_interface_reads_the_preset_id_not_the_exported_type(tmp_path):
    """Studio's export flattens filament_type to ["PLA"] even when slot 2 is
    PETG. A check reading that field would see a single-material PLA part and
    never fire, so it reads filament_settings_id instead.

    This is the same class of export defect as printable_area coming back
    200x200 on a 256 mm bed.
    """
    report = _petg_report(tmp_path, enable_prime_tower="0")
    detail = [c["detail"] for c in report.checks if c["name"] == "petg interface"][0]

    assert "PLA part with a PETG support interface" in detail, (
        f"the materials must come from the preset ids, got: {detail}"
    )


def test_petg_interface_fails_when_the_interface_slot_does_not_exist(tmp_path):
    """support_interface_filament=2 with only one filament loaded: Studio
    prints the interface in the part's own material and says nothing, which
    looks exactly like the technique working until the support welds on."""
    report = _petg_report(
        tmp_path, filament_settings_id=["Bambu PLA Basic @BBL P2S"])

    assert _status(report, "petg interface") == inspect_mesh.FAIL
    detail = [c["detail"] for c in report.checks if c["name"] == "petg interface"][0]
    assert "does not exist" in detail


def test_petg_interface_fails_on_a_same_material_interface(tmp_path):
    """The technique works *because* the two materials do not bond. PLA
    against PLA welds, and is worse than a plain support."""
    report = _petg_report(
        tmp_path,
        filament_settings_id=["Bambu PLA Basic @BBL P2S",
                              "Bambu PLA Matte @BBL P2S"])

    assert _status(report, "petg interface") == inspect_mesh.FAIL
    detail = [c["detail"] for c in report.checks if c["name"] == "petg interface"][0]
    assert "same material" in detail


def test_petg_interface_silent_on_a_single_material_part(tmp_path):
    """Every existing part is single-material; none of them should grow a new
    check result."""
    report = _petg_report(
        tmp_path, support_interface_filament="0",
        filament_settings_id=["Bambu PLA Basic @BBL P2S"])

    assert _status(report, "petg interface") is None


def test_support_interface_rejects_a_same_material_partner(tmp_parts):
    """print.json naming a PETG interface for a PETG part is caught at resolve
    time, before a profile is ever generated."""
    import json as _json

    import print_intent

    (tmp_parts / "cube_scad" / "print.json").write_text(_json.dumps({
        "intent": "standard",
        "filament": "Bambu PETG HF @BBL P2S 0.4 nozzle",
        "support_interface": "Bambu PETG HF @BBL P2S 0.4 nozzle",
    }))

    with pytest.raises(SystemExit, match="same material"):
        print_intent.resolve("cube_scad")


def test_support_interface_picks_the_partner_material(tmp_parts):
    """"support_interface": true means "the other one" -- PETG for a PLA part,
    PLA for a PETG part -- so a part does not have to name a preset string."""
    import json as _json

    import print_intent

    (tmp_parts / "cube_scad" / "print.json").write_text(_json.dumps({
        "intent": "standard", "support_interface": True}))
    _, overrides, _, _, filament2, _ = print_intent.resolve("cube_scad")

    assert filament2 == print_intent.INTERFACE_FOR["PLA"]
    assert overrides["support_interface_filament"] == "2"
    assert overrides["enable_prime_tower"] == "1"
    assert overrides["flush_into_support"] == "0"
    assert overrides["support_top_z_distance"] == "0", (
        "PLA and PETG do not weld, so the interface prints against the part"
    )

    (tmp_parts / "cube_scad" / "print.json").write_text(_json.dumps({
        "intent": "standard",
        "filament": "Bambu PETG HF @BBL P2S 0.4 nozzle",
        "support_interface": True}))
    _, _, _, _, filament2, _ = print_intent.resolve("cube_scad")
    assert filament2 == print_intent.INTERFACE_FOR["PETG"]


def test_support_interface_reaches_the_3mf(tmp_parts, tmp_path, monkeypatch, openscad):
    """The settings only matter if they arrive in the file the slicer reads --
    the lesson of four earlier defects that were correct in the preset and
    wrong in the 3MF."""
    import json as _json

    import print_profile

    (tmp_parts / "cube_scad" / "print.json").write_text(_json.dumps({
        "intent": "standard", "support_interface": True}))

    threemf = _pipeline(tmp_parts, monkeypatch, tmp_path)
    cfg = _project_settings(threemf)

    assert cfg["support_interface_filament"] == "2"
    assert cfg["enable_prime_tower"] == "1"
    assert cfg["flush_into_support"] == "0"
    # Both ids carry the preset suffix: a bare stock name lets Studio match
    # its own installed preset and discard every filament value in the file.
    assert cfg["filament_settings_id"][1] == \
        "Bambu PETG HF @BBL P2S 0.4 nozzle" + print_profile.PRESET_SUFFIX
    # Studio leaves these at length 1 however many filaments are loaded.
    assert cfg["filament_type"] == ["PLA", "PETG"], (
        "the exported type is flattened to PLA; it has to be re-derived"
    )
    assert cfg["filament_map"] == ["1", "2"], "slot 2 must be mapped to an AMS slot"
    assert len(cfg["filament_colour"]) == 2

    # ...and the part it produces passes its own check.
    report = inspect_mesh.Report()
    inspect_mesh.check_petg_interface(report, threemf, "cube_scad")
    assert _status(report, "petg interface") == inspect_mesh.PASS


# ---- narrow openings: engraved text a 0.4 mm nozzle prints shut ----------------

def _engraved_plate(strokes, depth=1.0):
    """A 40 x 20 x 3 plate with rectangular strokes [(x, y, w, l)] engraved
    `depth` into its top face, each well clear of the edges."""
    plate = trimesh.creation.box([40, 20, 3])
    plate.apply_translation([20, 10, 1.5])
    cuts = []
    for x, y, w, l in strokes:
        c = trimesh.creation.box([w, l, depth + 1])
        c.apply_translation([x, y, 3 - depth + (depth + 1) / 2])
        cuts.append(c)
    return trimesh.boolean.difference([plate] + cuts)


def test_engraved_text_too_narrow_for_the_nozzle_warns():
    """From spirit_box's tuning dial, 2026-10-18.

    The designer's dial lettering was engraved with strokes 0.3-0.4 mm wide --
    a third of the engraved area, 31 of 89 shapes narrower than 0.4 mm all
    along. Printed with a 0.4 mm nozzle the text came out partly closed. Every
    check passed: the mesh was closed, the walls were thick, nothing overhung.
    """
    part = _engraved_plate([(8 + 3 * i, 10, 0.3, 6.0) for i in range(8)])
    r = inspect_mesh.Report()
    inspect_mesh._check_narrow_openings(r, part, None)
    assert _status(r, "narrow openings") == inspect_mesh.WARN
    detail = next(c for c in r.checks if c["name"] == "narrow openings")["detail"]
    assert "print shut" in detail and "z[" in detail, "must say what happens, and where"
    assert r.metrics["narrow_shut"] == 8


def test_engraved_text_too_narrow_fails_when_min_gap_is_declared():
    """`min_gap` in spec.json turns the WARN into a FAIL, as `min_wall` does."""
    part = _engraved_plate([(8 + 3 * i, 10, 0.3, 6.0) for i in range(8)])
    r = inspect_mesh.Report()
    inspect_mesh._check_narrow_openings(r, part, {"min_gap": 0.45})
    assert _status(r, "narrow openings") == inspect_mesh.FAIL


def test_a_stroke_with_a_narrow_neck_warns():
    """Partly closed is the failure the user actually saw: a stroke wide at
    its ends and too narrow in the middle prints as two blobs. A dumbbell --
    two 1.2 mm squares joined by a 0.25 x 3 mm neck -- is not shut as a whole,
    but its neck is."""
    part = _engraved_plate([(15, 10, 1.2, 1.2), (19.1, 10, 1.2, 1.2)])
    neck = trimesh.creation.box([3.0, 0.25, 2.0])
    neck.apply_translation([17.05, 10, 3.0])
    part = trimesh.boolean.difference([part, neck])
    r = inspect_mesh.Report()
    inspect_mesh._check_narrow_openings(r, part, None)
    assert _status(r, "narrow openings") == inspect_mesh.WARN
    assert r.metrics["narrow_mm2"] > 0.5


def test_engraved_text_wide_enough_passes():
    """The same strokes at 0.6 mm print open and must pass."""
    part = _engraved_plate([(8 + 3 * i, 10, 0.6, 6.0) for i in range(8)])
    r = inspect_mesh.Report()
    inspect_mesh._check_narrow_openings(r, part, {"min_gap": 0.45})
    assert _status(r, "narrow openings") == inspect_mesh.PASS


def test_a_grille_of_small_square_holes_is_not_narrow():
    """Every shape's corners are 'narrower than the nozzle' in a literal
    sense: a bead cannot fill a sharp corner. spirit_box's grille is 265
    square 1.4 mm holes; counting their corners would flag a grille that
    prints perfectly. Corner rounding is not a narrow opening."""
    holes = [(6 + 2.25 * i, 4 + 2.25 * j, 1.4, 1.4) for i in range(13) for j in range(6)]
    part = _engraved_plate(holes, depth=2.0)
    r = inspect_mesh.Report()
    inspect_mesh._check_narrow_openings(r, part, {"min_gap": 0.45})
    assert _status(r, "narrow openings") == inspect_mesh.PASS


def test_a_speck_is_not_an_opening():
    """A 0.1 x 0.1 mm void left inside a part by a boolean is narrower than
    the nozzle, but nobody designed it as an opening and printing it shut
    changes nothing. switch_case carries two such specks (0.01 mm2)."""
    part = _engraved_plate([(20, 10, 0.1, 0.1)])
    r = inspect_mesh.Report()
    inspect_mesh._check_narrow_openings(r, part, {"min_gap": 0.45})
    assert _status(r, "narrow openings") == inspect_mesh.PASS


def test_the_point_of_a_horizontal_teardrop_is_not_narrow():
    """spirit_box's halves print standing, so their pin holes are horizontal
    teardrops. A section that happens to land just under a teardrop's point
    sees a strip 6 mm long and under 0.45 mm wide -- and an hour later the
    slicer prints that point shut, which is what a teardrop is for. A narrow
    opening that is only narrow for a sliver of height is not engraved text.
    Engravings are narrow from their floor to their face."""
    from shapely.geometry import Point
    block = trimesh.creation.box([20, 20, 20])
    block.apply_translation([10, 10, 10])
    r0 = 2.0
    tear = Point(0, 0).buffer(r0, 64).union(Point(0, r0 * 2**0.5)).convex_hull
    hole = trimesh.creation.extrude_polygon(tear, 24.0)   # along +z, profile in x-y
    hole.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0]))
    hole.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))
    hole.apply_translation([-2, 10, 10])                  # axis along x at y 10, z 10
    # Two steps put flat faces at 12.5 and 13.0, so one section lands at
    # 12.75 -- 0.08 under the point at 12.83.
    s1 = trimesh.creation.box([5, 5, 10]); s1.apply_translation([2.5, 2.5, 12.5 + 5])
    s2 = trimesh.creation.box([5, 5, 10]); s2.apply_translation([17.5, 2.5, 13.0 + 5])
    part = trimesh.boolean.difference([block, hole, s1, s2])
    assert any(abs(z - 12.75) < 0.01 for z in inspect_mesh._flat_levels(part))
    r = inspect_mesh.Report()
    inspect_mesh._check_narrow_openings(r, part, {"min_gap": 0.45})
    assert _status(r, "narrow openings") == inspect_mesh.PASS


def test_a_band_thinner_than_a_layer_or_two_is_not_flagged():
    """The second half of the spirit_box pin-hole case. The front's pin holes
    are 4.1 mm teardrops and the back's 3.9, at the same height, each with
    seam.scad's flat 0.01 mm tip; checked together, their tips make a band only
    0.14 mm tall -- and inside it the front's tip is a strip that is narrow at
    every height, so it "persists". An opening that exists over less than
    0.3 mm of height spans a layer or two at most; whether it closes cannot
    matter (engraved text wants 0.6 mm of depth)."""
    from shapely.geometry import Point, box as sbox

    def teardrop(d, x0):
        r0 = d / 2
        apex = r0 * 2**0.5
        tear = Point(0, 0).buffer(r0, 6).union(
            sbox(-0.005, apex - 0.005, 0.005, apex + 0.005)).convex_hull
        h = trimesh.creation.extrude_polygon(tear, 24.0)
        h.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0]))
        h.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))
        h.apply_translation([-2, x0, 10])
        return h

    block = trimesh.creation.box([20, 20, 20])
    block.apply_translation([10, 10, 10])
    part = trimesh.boolean.difference([block, teardrop(4.1, 6.0), teardrop(3.9, 14.0)])
    thin = [(a, b) for a, b in inspect_mesh._flat_bands(part) if b - a < 0.3 and a > 12]
    assert thin, "the construction must reproduce the thin band between the two tips"
    r = inspect_mesh.Report()
    inspect_mesh._check_narrow_openings(r, part, {"min_gap": 0.45})
    assert _status(r, "narrow openings") == inspect_mesh.PASS


def test_points_inside_objects_that_share_a_face(tmp_path):
    """spirit_box's dial is split at 2.2 mm into a grey and a black part of
    one object (lib/colours.py), so the two parts meet in a coincident pair of
    faces. Tested on the merged mesh, a ray from a point below crosses that
    pair as ONE hit and the parity flips: 'dial: body solid' read void. On a
    multi-object part each point is tested against each object, and is solid
    if any object holds it -- every object is closed, so that is reliable."""
    lower = trimesh.creation.box(bounds=[[0, 0, 0], [20, 20, 2.2]])
    upper = trimesh.creation.box(bounds=[[0, 0, 2.2], [20, 20, 3.15]])
    scene = trimesh.Scene()
    scene.add_geometry(lower, node_name="dial", geom_name="dial")
    scene.add_geometry(upper, node_name="dial black", geom_name="dial black")
    path = tmp_path / "part.3mf"
    scene.export(str(path))
    spec = {"points": {"lower": [[10, 10, 0.5], "solid"], "upper": [[10, 10, 2.7], "solid"],
                       "beside": [[25, 10, 1.0], "void"]}}
    r = inspect_mesh.inspect(path, spec)
    assert _status(r, "points") == inspect_mesh.PASS, \
        next(c for c in r.checks if c["name"] == "points")["detail"]


def test_remix_framed_part_arrives_centred_on_the_bed(tmp_path):
    """fm1_stand, 2026-12-09: a 169.4 x 94.2 mm remix arrived at x 128..297, off
    the 256 mm bed, and the Studio CLI refused to slice it ("no object fully
    inside it"). _centre_on_plate added bed/2 and assumed every part is
    modelled about the origin, but ./cad new --remix puts the reference's
    MINIMUM corner on the origin. About ten parts arrived off-centre or over
    the edge; Studio's arrange hid it with a click.
    """
    import re
    import print_profile

    box = trimesh.creation.box(bounds=[[0, 0, 0], [169.4, 94.2, 74.1]])
    path = tmp_path / "part.3mf"
    box.export(str(path))
    import zipfile
    xml = zipfile.ZipFile(path).read("3D/3dmodel.model").decode()
    if 'transform="' not in xml:   # trimesh may omit an identity transform
        xml = re.sub(r"(<item\b[^>]*?)(/?>)", r'\1 transform="1 0 0 0 1 0 0 0 1 0 0 0"\2', xml, count=1)

    out = print_profile._centre_on_plate(xml, 256.0, 256.0)
    x0, x1, y0, y1 = print_profile.item_bounds(out)
    assert 0.0 <= x0 and x1 <= 256.0 and 0.0 <= y0 and y1 <= 256.0, (
        f"the part must arrive wholly on the bed, got x {x0:.1f}..{x1:.1f} y {y0:.1f}..{y1:.1f}"
    )
    assert (x0 + x1) / 2 == pytest.approx(128.0) and (y0 + y1) / 2 == pytest.approx(128.0)
    # the mesh is untouched: only the item moved
    assert re.findall(r"<vertex [^>]*>", out) == re.findall(r"<vertex [^>]*>", xml)

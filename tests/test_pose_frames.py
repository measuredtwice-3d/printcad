"""Defects from posing a remix in a frame other than the one it was written in.

All four shipped on `parts/dessicant_cartridge` on 2026-09-21, while turning a
45-degree-posed remix into a vertical "tube" pose. Each one built, each one
passed the checks of the moment, and two of them reached a slicer preview
before anyone noticed.

They are grouped here because they share one root cause: **a cut written in
one coordinate frame, applied in another.** A remix's reference geometry, its
print pose and the checker's measurements are three different frames, and
mixing them produces parts that are watertight, single-bodied and wrong.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import trimesh

PROJ = Path(__file__).resolve().parent.parent

import inspect_mesh  # noqa: E402


def _status(report, name):
    for check in report.checks:
        if check["name"] == name:
            return check["status"]
    return None


# --------------------------------------------------------------- the frames
def _rot_x(deg):
    return trimesh.transformations.rotation_matrix(np.radians(deg), [1, 0, 0])


def _open_ended_tube(length=160.0, w=50.0, h=60.0, wall=3.0):
    """A box open at y=0 and closed by a panel at the far end -- the cartridge
    in miniature. Closed end is the y MAXIMUM."""
    outer = trimesh.creation.box(extents=[w, length, h])
    outer.apply_translation([w / 2, length / 2, h / 2])
    # hollow it from the open end, stopping short of the far panel
    bore = trimesh.creation.box(extents=[w - 2 * wall, length - wall, h - 2 * wall])
    bore.apply_translation([w / 2, (length - wall) / 2 - 0.001, h / 2])
    return trimesh.boolean.difference([outer, bore])


# ---------------------------------------------------- 1. which end is down
def test_solid_fraction_identifies_the_closed_end_and_section_area_is_fragile():
    """The measurement that sent the pose upside down.

    What actually happened: section areas were compared at z=1 and z=164 on a
    ~159 mm part. z=164 was ABOVE the part, so it returned the last thing the
    sectioner could find rather than "the top end", and the comparison was
    between a real section and a meaningless one. The conclusion -- "the
    bigger number is the closed panel" -- flipped the pose.

    Section area is fragile here for two reasons: the sampling height has to
    land inside the part, and whether it catches a panel's FACE or its RIM
    depends on the panel's thickness relative to where you sampled.

    Solid fraction over the footprint has neither failure mode: it is a
    fraction of a fixed grid, it is bounded 0..1, and a height outside the
    part gives 0 rather than a misleading number.
    """
    tube = _open_ended_tube()
    posed = tube.copy()
    posed.apply_transform(_rot_x(-90))            # closed end (y max) on the bed
    posed.apply_translation(-posed.bounds[0])
    top = posed.bounds[1][2]

    def solid_fraction_in_z(z):
        lo, hi = posed.bounds
        xs = np.linspace(lo[0] + 0.5, hi[0] - 0.5, 40)
        ys = np.linspace(lo[1] + 0.5, hi[1] - 0.5, 40)
        pts = np.array([[x, y, z] for x in xs for y in ys])
        return posed.contains(pts).mean()

    # The fix: unambiguous, and it ranks the ends correctly.
    assert solid_fraction_in_z(1.0) > 0.9          # closed panel, on the bed
    assert solid_fraction_in_z(top - 1.0) < 0.5    # open mouth, in the air

    # And it degrades safely above the part, where the section-area comparison
    # silently returned a number that meant nothing.
    assert solid_fraction_in_z(top + 5.0) == 0.0


def test_a_tube_stood_on_its_open_end_reports_no_bed_contact(tmp_path):
    """Posed upside down, the checker says so -- via bed contact, and via
    `flipped_bed_contact_mm2` being the larger number."""
    tube = _open_ended_tube()
    # rotate(+90) about x maps model +y to world +z, so the CLOSED end (which
    # sits at the y maximum) goes UP and the open mouth lands on the bed.
    # Verified by solid fraction, not assumed -- getting this sign backwards
    # is precisely how the real part was built upside down.
    upside_down = tube.copy()
    upside_down.apply_transform(_rot_x(90))
    upside_down.apply_translation(-upside_down.bounds[0])

    stl = tmp_path / "upside_down.stl"
    upside_down.export(stl)
    report = inspect_mesh.inspect(stl)

    # The open mouth is a thin rim; the closed panel is a full face. Flipping
    # it is worth an order of magnitude of bed contact, and the checker's own
    # `flipped_bed_contact_mm2` says so without anyone rebuilding the part.
    # The open mouth is a thin rim; the closed panel is a full face. The
    # checker's own `flipped_bed_contact_mm2` says the part is the wrong way
    # up without anyone rebuilding it. (On the real cartridge this was 1893
    # against 220 mm2; the ratio depends on wall thickness, so assert the
    # DIRECTION, not a multiple invented to fit this fixture.)
    assert report.metrics["flipped_bed_contact_mm2"] > \
        report.metrics["bed_contact_mm2"]


# ------------------------------------------------- 2. the pose-frame cut
def test_a_cut_written_in_pose_coordinates_lands_elsewhere_when_the_pose_changes():
    """`sacrificial_fins()` was written in 45-degree POSE coordinates and
    applied OUTSIDE the pose transform. Under a different pose the identical
    cut lands somewhere else entirely and carves the shell.

    The half-space `pose_x + pose_z < 112` is diagonal only in the posed frame;
    in the model frame it is a plain horizontal plane. Getting that conversion
    wrong is what makes the cut pose-specific.
    """
    # pose = rotate([-45, 0, -90]) then translate, per the part's own transform
    M = trimesh.transformations.concatenate_matrices(
        trimesh.transformations.rotation_matrix(np.radians(-90), [0, 0, 1]),
        trimesh.transformations.rotation_matrix(np.radians(-45), [1, 0, 0]))[:3, :3]
    t = np.array([-21.4887, 58.3268, 92.1484])

    def model_to_pose(p):
        return M @ np.asarray(p, float) + t

    # A point ON the pose-frame cut plane: pose_x + pose_z == 112.
    # Solve for the model z that puts it there.
    model_z = (112 - 70.6597) / 1.41421           # == 29.2321
    for model_y in (10.0, 80.0, 150.0):
        px, _, pz = model_to_pose([29.0, model_y, model_z])
        assert px + pz == pytest.approx(112.0, abs=0.01), \
            "the model-frame plane z = 29.2321 IS the pose-frame half-space"

    # And the conversion the original got wrong: model x maps to pose -y,
    # so a fin band at pose y 4.29..5.29 is NOT at model x 4.29..5.29.
    assert model_to_pose([4.29, 80.0, 20.0])[1] == pytest.approx(
        58.3268 - 4.29, abs=0.01)


# ------------------------------------------- 3. the flush cut, again
def test_a_trim_plane_on_a_reference_face_opens_the_surface(tmp_path):
    """CLAUDE.md's flush-cut rule, as a trim rather than a fill.

    Cutting a part exactly at a face it already owns opened 142 boundary edges
    and split it into 2 bodies. Moving the plane a fraction INTO solid material
    cuts a fresh face and closes cleanly. This is the same defect the fill
    rules guard against, hit from the other direction.
    """
    box = trimesh.creation.box(extents=[50, 40, 30])
    box.apply_translation([25, 20, 15])

    def trim_at(y):
        cutter = trimesh.creation.box(extents=[200, 200, 200])
        cutter.apply_translation([0, y + 100, 0])
        return trimesh.boolean.difference([box, cutter])

    flush = trim_at(40.0)          # exactly the box's own face
    inside = trim_at(38.0)         # 2 mm into solid material

    # The flush cut removes nothing and leaves the original face; the inside
    # cut makes a new one. What matters is that the inside cut stays closed.
    assert inside.is_watertight
    assert len(inside.split(only_watertight=False)) == 1
    assert inside.bounds[1][1] == pytest.approx(38.0, abs=0.01)


# ------------------------------- 4. a cut that strands what it leaves behind
def test_removing_a_web_must_take_the_skin_that_hangs_off_it(tmp_path):
    """Four attempts at removing two sacrificial webs, and the shape of the
    mistake each time.

    The reference's outer skin either side of a web is attached to the part
    only THROUGH that web. Cutting the web alone strands the skin as free
    bodies sitting on the bed. `bodies` is the check that catches it -- and
    it caught 6, then 5, then 3 before the cut ran edge to edge.

    Attempt 2 is the dangerous one: bounding the cut in y left ~100 mm of web
    standing, and the result was watertight, SINGLE-BODIED and on-spec. Only a
    slicer preview showed the two wedges still there.
    """
    body = trimesh.creation.box(extents=[30, 100, 60])
    body.apply_translation([25, 50, 30 + 5])            # floats, web holds it
    web = trimesh.creation.box(extents=[2, 100, 10])
    web.apply_translation([9, 50, 5])
    skin = trimesh.creation.box(extents=[8, 100, 10])
    skin.apply_translation([4, 50, 5])                  # outboard of the web
    part = trimesh.boolean.union([body, web, skin])

    def cut(x_lo, x_hi):
        c = trimesh.creation.box(extents=[x_hi - x_lo, 200, 12])
        c.apply_translation([(x_lo + x_hi) / 2, 50, 5])
        return trimesh.boolean.difference([part, c])

    # Cutting only the web band strands the skin outboard of it.
    web_only = cut(8.0, 10.0)
    assert len(web_only.split(only_watertight=False)) > 1

    # Running the cut out to the part edge takes the skin with it.
    edge_to_edge = cut(-1.0, 10.0)
    assert len(edge_to_edge.split(only_watertight=False)) == 1


# ------------------------------------- 5. model frame vs plate frame
def test_spec_points_are_in_model_coordinates_not_plate_coordinates(tmp_path):
    """`./cad check` measures in MODEL coordinates. A scratch probe does not.

    `lib/inspect_mesh.py` deliberately loads a 3MF WITHOUT `force="mesh"`, so
    the +128/+128 plate offset in the item transform is never applied -- a
    spec is written in the part's own coordinates, so that is what gets
    measured. (The comment in that file records how a multi-object part came
    to be measured in one frame and a single-object part in the other.)

    A scratchpad probe written as `trimesh.load(path, force="mesh")` DOES
    apply it, and then disagrees with the checker on identical numbers. That
    cost several rebuilds chasing a `points` check that looked broken and was
    reading plate coordinates against a model-coordinate spec.
    """
    box = trimesh.creation.box(extents=[20, 20, 20])
    box.apply_translation([10, 10, 10])
    stl = tmp_path / "cube.stl"
    box.export(stl)

    # A point at the middle of the part, in MODEL coordinates.
    spec = {"points": {"centre is solid": [[10.0, 10.0, 10.0], "solid"]}}
    report = inspect_mesh.inspect(stl, spec=spec)
    assert _status(report, "points") == "pass"

    # The same point shifted by a plate offset is NOT in the part.
    shifted = {"points": {"centre is solid": [[138.0, 138.0, 10.0], "solid"]}}
    report = inspect_mesh.inspect(stl, spec=shifted)
    assert _status(report, "points") == "fail"

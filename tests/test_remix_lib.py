"""Regression tests for libs/printcad.scad.

One case per defect the library exists to prevent. Each one shipped: the parts
that carry them are in parts/ws2812_jig and parts/ws2812_gauge, and every one
of them passed the checks of its day.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pytest
import trimesh

PROJ = Path(__file__).resolve().parent.parent
LIB = PROJ / "libs" / "printcad.scad"


def _build(tmp_path: Path, name: str, src: str) -> Path:
    """Build a .scad snippet that includes the library, by absolute path.

    The include has to be absolute: these sources are written into a tmp dir,
    where a relative ../../libs no longer resolves.
    """
    import build

    scad = tmp_path / f"{name}.scad"
    scad.write_text(f"include <{LIB}>\n\n{src}\n")
    stl = tmp_path / f"{name}.stl"
    build._build_scad(scad, stl, {})
    return stl


def test_channel_along_x_axis_mapping(tmp_path, tmp_parts, openscad):
    """ws2812_gauge shipped with ZERO slots in it.

    After rotate([0,90,0]) the extruded profile's first coordinate is world Z,
    not Y. Written the intuitive way round — profile x as the width about the
    slot centre — every cut lands outside the material and the fin bank stays
    solid. The gauge that shipped was watertight, single-body, on-spec and
    completely useless; only a section scan caught it. The same bug had
    already been found and fixed in ws2812_jig and was not carried back.

    channel_along_x owns that transposition now, so one build of one fixture
    proves the mapping for every part that uses it. The fixture's spec.json
    asserts the slot is there (`slots`), is the width it was asked for, and
    that the fins either side and the plate beneath are still solid
    (`points`) — transpose the mapping again and `slots` finds zero slots
    while the mouth point comes back solid.

    No `openings` block: this slot runs the full length of the slab, so it is
    open at both ends and never forms an interior ring at any height.
    """
    import build
    import inspect_mesh

    # tmp_parts copied the fixture out of the repo, so rewrite its include to
    # an absolute path before building.
    part = tmp_parts / "channel" / "part.scad"
    part.write_text(part.read_text().replace(
        "include <../../libs/printcad.scad>", f"include <{LIB}>"))

    out = build.build("channel")
    spec = json.loads((tmp_parts / "channel" / "spec.json").read_text())
    report = inspect_mesh.inspect(out, spec)

    by_name = {c["name"]: c for c in report.checks}
    for check in ("slots test channel", "points"):
        assert check in by_name, f"{check} did not run: {sorted(by_name)}"
        assert by_name[check]["status"] == "pass", by_name[check]["detail"]


def test_engrave_top_face_reads_forward(tmp_path, openscad):
    """printcad's own lint demanded a mirror() on a top-face engraving and was
    backwards, which is how ws2812_gauge shipped with every label reversed.

    A 2D shape extruded and subtracted from the TOP face reads correctly from
    above exactly as written. mirror([1,0,0]) is right only for a cut read
    from below. engrave()/engrave_label() encode that, so a part asks for a
    face rather than remembering which way the mirror goes.

    Method as in tests/test_checks.py: sample the recess from above and check
    the F's bare stem (the lowest quarter of the glyph's rows) sits LEFT of
    the glyph's centre when it reads forward.
    """
    block = ('difference() {{ cube([12, 12, 2]); translate([0, 0, 1.5]) '
             'engrave_label("F", 7, 0.6, at = [2, 2], face = "{face}"); }}')
    top = _build(tmp_path, "top", block.format(face="top"))
    bottom = _build(tmp_path, "bottom", block.format(face="bottom"))

    assert _glyph_stem_is_left_of_arms(top), \
        'engrave_label(face="top") must read forward from above'
    assert not _glyph_stem_is_left_of_arms(bottom), \
        'engrave_label(face="bottom") is mirrored, so it reads backwards from above'


def _glyph_stem_is_left_of_arms(stl) -> bool:
    """For an 'F' cut into the top face of a 12 x 12 x 2 block at z 1.5-2:
    sample the recess at z = 1.75 from above; the bare stem (lowest quarter of
    the glyph's rows) sits LEFT of the glyph's centre when it reads forward.

    Copied from tests/test_checks.py rather than imported: the two suites
    assert the same geometric fact about different code, and a shared helper
    would let a change to one silently redefine what the other is proving.
    """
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


def test_box_grow_overshoots_each_axis(tmp_path, openscad):
    """upper_stretcher lost three rebuilds to a clip built flush to the
    reference's own wall, and ws2812_jig opened 48 boundary edges twice by
    shaving exactly on the deck plane.

    Mesh CSG resolves coincident faces unreliably, so the rule is overshoot
    and trim — but only in the axes you mean to overshoot in, or the cut
    reaches material it should not. box(grow=) has to grow each axis
    independently and stay centred on the corners it was given.
    """
    stl = _build(tmp_path, "grown", "box([0, 0, 0], [10, 10, 10], grow = [1, 0, 2]);")
    m = trimesh.load(str(stl), force="mesh")

    assert np.allclose(m.extents, [12, 10, 14], atol=1e-6), \
        f"grow must extend each axis by 2*grow: got {m.extents}"
    assert np.allclose(m.bounds[0], [-1, 0, -2], atol=1e-6), \
        f"the overshoot is symmetric about the named corners: got {m.bounds[0]}"
    assert np.allclose(m.bounds[1], [11, 10, 12], atol=1e-6), \
        f"the overshoot is symmetric about the named corners: got {m.bounds[1]}"

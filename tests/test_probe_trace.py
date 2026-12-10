"""Regression tests for ./cad probe and ./cad trace.

Both tools exist because the measurements they make were made in scratchpad
scripts that were thrown away. These tests pin the answers so the next session
starts from a command rather than from nothing.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pytest
import trimesh


def _args(**kw) -> argparse.Namespace:
    """A probe args namespace with every mode off but the ones named."""
    base = dict(target=None, section=None, scan=None, scan_top=False, map=None,
                widths=None, bodies=False, points=None, meta=False, box=None,
                step=None, as_json=False)
    base.update(kw)
    return argparse.Namespace(**base)


def _slab_with_grooves(path: Path) -> Path:
    """A 30 x 20 x 6 slab with a 0.5 mm groove and a 2 mm groove down its top.

    The narrow one is the case that matters: 0.5 mm is barely over one nozzle
    width, and the micro icon's strokes measured 0.37 mm — under it, so the
    slicer dropped them and the engraving printed as blank floor. Neither
    ./cad view nor ./cad show can show that; a distance transform can.
    """
    slab = trimesh.creation.box(extents=[30, 20, 6])
    slab.apply_translation([15, 10, 3])
    # Grooves cut 1 mm deep into the top face, running along y.
    narrow = trimesh.creation.box(extents=[0.5, 30, 2])
    narrow.apply_translation([8, 10, 6])
    wide = trimesh.creation.box(extents=[2.0, 30, 2])
    wide.apply_translation([20, 10, 6])
    out = trimesh.boolean.difference([slab, narrow, wide])
    out.export(str(path))
    return path


def test_probe_section_json(tmp_path):
    """The section scan that pinned micro_gauge's 0.1 mm membrane.

    `wall thickness` had flagged 63% of the surface and NOTES.md explained it
    away as a ray artefact. It was a real skin across the funnel mouth, and
    what proved it was sectioning at a series of heights and counting interior
    rings: none at z=0.02/0.05/0.08, one at 0.12. probe --section is that scan,
    checked in.
    """
    import probe

    # A box with a bore that stops 1 mm short of the bottom: a ring above the
    # floor, no ring below it — the membrane, in miniature.
    block = trimesh.creation.box(extents=[20, 20, 10])
    block.apply_translation([10, 10, 5])
    bore = trimesh.creation.cylinder(radius=3, height=9)
    bore.apply_translation([10, 10, 5.5 + 0.5])
    mesh = trimesh.boolean.difference([block, bore])

    below = probe.section(mesh, 0.5)
    above = probe.section(mesh, 5.0)

    assert below[0]["count"] == 0, "no opening below the floor of a blind bore"
    assert above[0]["count"] == 1, "the bore is one interior ring above its floor"
    ring = above[0]["rings"][0]
    assert ring["w"] == pytest.approx(6.0, abs=0.3), ring
    assert ring["at"] == pytest.approx([10.0, 10.0], abs=0.2), ring
    assert ring["margin"] == pytest.approx(7.0, abs=0.3), \
        "margin is the distance from the ring to the outer wall"


def test_probe_map_and_widths(tmp_path):
    """The measurement that drove the micro icon's redesign.

    Strokes came out at p5 = 0.37 mm and gaps at p5 = 0.74 mm — both invisible
    in any render, because view and show draw a sub-mm engraving as blank
    floor. probe --widths answers "will this print at a 0.4 mm nozzle" in one
    line, and --map shows where.
    """
    import probe

    stl = _slab_with_grooves(tmp_path / "grooves.stl")
    mesh = probe.load(str(stl))

    # Just below the top face, both grooves are open.
    w = probe.widths(mesh, 5.5, box=(0, 0, 30, 20), step=0.05)
    assert w["min_void"] is not None
    assert w["min_void"]["width"] == pytest.approx(0.5, abs=0.15), \
        f"the 0.5 mm groove is the narrowest void: {w['min_void']}"
    assert w["min_void"]["at"][0] == pytest.approx(8.0, abs=0.3), \
        f"and it is where it was cut, at x=8: {w['min_void']}"
    assert w["max_void"]["width"] == pytest.approx(2.0, abs=0.2), \
        f"the 2 mm groove is the widest void: {w['max_void']}"

    # The map is a picture of the same fact: two void columns in a solid row.
    text = probe.ascii_map(mesh, 5.5, (0, 0, 30, 20), step=0.1)
    row = [ln for ln in text.splitlines() if "|" in ln][5].split("|", 1)[1]
    assert "." in row and "#" in row, "the map must show both solid and void"
    runs = [len(seg) for seg in row.split("#") if seg]
    assert len(runs) == 2, f"two grooves, so two void runs: {runs}"


def test_probe_scan_finds_slots(tmp_path):
    """ws2812_gauge shipped as a solid block: the cuts landed outside the
    material and left zero slots, passing watertight, bodies, and spec.

    A void-run scan across the part is what caught it, and it is what
    inspect_mesh's `slots` check does. probe --scan is the same scan with the
    verdict taken off — it says what is there rather than judging it, which is
    what you want while a dimension is still being chosen.

    A run touching either end of the sweep is open air beyond the part, not a
    slot, so it must not be counted.
    """
    import probe

    slab = trimesh.creation.box(extents=[30, 20, 6])
    slab.apply_translation([15, 10, 3])
    cuts = []
    for yc in (5.0, 10.0, 15.0):
        c = trimesh.creation.box(extents=[40, 1.6, 2])
        c.apply_translation([15, yc, 6])
        cuts.append(c)
    mesh = trimesh.boolean.difference([slab, *cuts])
    stl = tmp_path / "slots.stl"
    mesh.export(str(stl))

    runs = probe.scan(probe.load(str(stl)), "x", at=15.0, z=5.5, step=0.01)

    assert len(runs) == 3, f"three slots were cut, scan found {len(runs)}: {runs}"
    for r, yc in zip(runs, (5.0, 10.0, 15.0)):
        assert r["width"] == pytest.approx(1.6, abs=0.05), r
        centre = (r["start"] + r["end"]) / 2
        assert centre == pytest.approx(yc, abs=0.05), r

    # Below the cuts the slab is solid all the way across.
    assert probe.scan(probe.load(str(stl)), "x", at=15.0, z=2.0) == []


def test_probe_run_json(tmp_path, capsys):
    """--json is the machine-readable path the checker and a future spec key
    would consume; it must carry the same numbers the text output prints."""
    import json as jsonlib

    import probe

    stl = _slab_with_grooves(tmp_path / "grooves.stl")
    rc = probe.run(_args(target=str(stl), section="z=5.5", as_json=True))
    assert rc == 0
    payload = jsonlib.loads(capsys.readouterr().out)
    assert payload["section"][0]["z"] == 5.5
    assert payload["section"][0]["count"] == 0, \
        "grooves run off both ends, so they are not interior rings"


def test_trace_hull_and_stretch(tmp_path):
    """"Trace for shape, calipers for size" (parts/micro_tray/NOTES.md).

    Two failures in one test. A photo read the microscope's oval base as
    circular and calipers said otherwise, so the trace supplies the profile
    and the calipers supply the scale. And a pencil traced round a convex
    object wobbles INWARD — the line drifts under the overhang, never outside
    it — so a notch in the trace is an artefact of the pencil, not the object;
    --hull throws it away.
    """
    import cv2

    import trace as trace_mod

    # A 200 x 120 px ellipse with a notch bitten out of its right side.
    img = np.full((300, 400), 255, np.uint8)
    cv2.ellipse(img, (200, 150), (100, 60), 0, 0, 360, 0, -1)
    cv2.circle(img, (300, 150), 25, 255, -1)          # the notch

    src = tmp_path / "trace.png"
    cv2.imwrite(str(src), img)

    out = tmp_path / "outline.scad"
    args = argparse.Namespace(
        image=str(src), target_mm=150.0, axis="y", hull=True,
        stretch_to="134,118.8", simplify_mm=0.25, dilate_mm=0.0,
        module="base_outline", no_invert=False, out=str(out), overlay=None)
    assert trace_mod.run(args) == 0

    mask = trace_mod.load_mask(str(src))
    raw = trace_mod.contours_mm(mask, 150.0, "y", 0.25)
    hulled = trace_mod.hull(raw)

    # The notch is a concavity, so the hull is strictly the larger area.
    def area(rings):
        r = np.array(rings[0], dtype=np.float32)
        return abs(cv2.contourArea(r.reshape(-1, 1, 2)))

    assert area(hulled) > area(raw) * 1.02, \
        "--hull must fill the notch the pencil left"
    assert len(hulled) == 1, "the hull is a single convex ring"

    stretched = trace_mod.stretch_to(hulled, 134.0, 118.8)
    w, d = trace_mod.extents(stretched)
    assert w == pytest.approx(134.0, abs=0.05), f"width {w}"
    assert d == pytest.approx(118.8, abs=0.05), f"depth {d}"

    # The generated file records the flags, so it can be reproduced.
    text = out.read_text()
    assert "--hull" in text and "--stretch-to 134,118.8" in text, text[:400]
    assert "module base_outline()" in text

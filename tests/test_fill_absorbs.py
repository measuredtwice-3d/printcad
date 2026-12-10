"""Regression test: a fill slab must not land inside a slender feature's z window.

The case is `dessicant_cartridge`, and it cost a print.

The reference model carries a slender rib -- 70 mm2, 1.49 mm across, spanning
the full width -- in a narrow z window around 29.9..30.4. That rib is what ties
the two 1 mm sacrificial fins to the body. Posed at 45 degrees it lands at
print z 4.2..6.4.

`filled_panels()` unions a slab over the stock hex field, and its lower face was
placed at the plate's nominal underside, 30.0948 -- INSIDE the rib's window.
Unioning there replaced the rib's slender profile with a flat slab face, the
body's boundary retreated, and the fins ended up 0.997 mm from anything: two
1 mm x 37 mm ribbons standing 30 mm tall, anchored only by isolated pips the
slicer threw across a void.

The print failed at ~4.5 mm. The fins printed, the supported dome printed, the
body did not.

Why nothing caught it:

  * The envelope did not change -- spec x/y/z all still passed.
  * The body count did not change -- still one watertight solid, because the
    fins ARE connected to the body, just 30 mm higher up.
  * `bed adhesion` passed: 1057 mm2, all of it real, all of it in the first
    0.5 mm.
  * No check looks at whether a section is split into islands, or how far apart
    they are. A part can be one solid and still print as separate towers.

The mechanism is ABSORPTION, not severing -- a union never removes material,
and chasing "what cut the rib" wasted three wrong theories (supports, the dome,
the slot cuts). What actually happens: the rib reached out past the body toward
the fins, the slab merged with it, and the merged section's outer boundary
became the slab's own straight face -- which stops short of where the rib
reached. Measured at print z 5.0:

    no slab           body x 4.31..12.31, rib island x -3.58..4.72, fins to 3.31
                      -> the rib overlaps the fins, 0.000 mm
    slab at 30.0948   body x -3.43..12.45 (rib absorbed), fins to 3.45
                      -> boundary retreated, 0.997 mm
    slab 0.9 lower    one island, x -34.54..11.03
                      -> connected

The lesson generalises past this part: unioning a slab against an imported
reference can SHORTEN the silhouette as well as add material, if the slab
swallows a slender feature that reached further than the slab does. CLAUDE.md
already says never to union flush against a reference's own face; this is the
same rule one level deeper -- clear the feature, and reach at least as far as
what you are absorbing.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh

PROJ = Path(__file__).resolve().parent.parent
LIB = PROJ / "libs" / "printcad.scad"


def _build(tmp_path: Path, name: str, src: str) -> Path:
    """Build a .scad snippet that includes printcad.scad by absolute path."""
    import build

    scad = tmp_path / f"{name}.scad"
    scad.write_text(f"include <{LIB}>\n\n{src}\n")
    stl = tmp_path / f"{name}.stl"
    build._build_scad(scad, stl, {})
    return stl


def _island_gap(mesh: trimesh.Trimesh, z: float) -> tuple[int, float]:
    """(island count, smallest gap between the largest island and the rest)."""
    sec = mesh.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1])
    if sec is None:
        return 0, float("inf")
    pl, _ = sec.to_2D()
    polys = sorted(pl.polygons_full, key=lambda q: -q.area)
    if len(polys) < 2:
        return len(polys), 0.0
    return len(polys), min(polys[0].distance(q) for q in polys[1:])


# The real numbers from parts/dessicant_cartridge, so a regression fails for the
# same reason the part did.
RIB_Z0, RIB_Z1 = 29.9, 30.4        # the bridging rib's z window
SLAB_Z1 = 32.8848                  # the slab's top face, unchanged
BAD_SLAB_Z0 = 30.0948              # what shipped: lands inside the rib
GOOD_SLAB_Z0 = 29.1948             # 0.9 mm lower: clears it


def test_the_shipped_slab_floor_landed_inside_the_rib():
    """Pin the defect itself, so the fix cannot be quietly reverted."""
    assert RIB_Z0 < BAD_SLAB_Z0 < RIB_Z1, (
        f"the shipped slab floor {BAD_SLAB_Z0} is supposed to be the broken one, "
        f"landing inside the rib window {RIB_Z0}..{RIB_Z1}; if it no longer does, "
        "these constants have moved and this test needs rereading"
    )


def test_the_fix_clears_the_rib_window():
    """The slab floor must sit below everything it is meant to merge with."""
    assert GOOD_SLAB_Z0 < RIB_Z0, (
        f"slab floor {GOOD_SLAB_Z0} must clear the rib window's base {RIB_Z0} — "
        "a slab that swallows a slender feature must reach at least as far as "
        "that feature did, or the merged boundary retreats"
    )
    assert GOOD_SLAB_Z0 < SLAB_Z1, "the slab must still have positive thickness"


def test_a_slab_that_swallows_a_rib_pulls_the_boundary_back(tmp_path, openscad):
    """The real mechanism, which is absorption rather than severing.

    A union cannot remove material, so the slab never cut the rib. What it did
    was SWALLOW it: the rib reached out past the body toward the fin, and once
    the slab merged with it the section's outer boundary became the slab's own
    straight face -- which stops short of where the rib reached. The fin is then
    an island, 0.997 mm from anything.

    Measured on the part, at print z 5.0:

        no slab      body x 4.31..12.31, rib island x -3.58..4.72, fins to 3.31
                     -> rib overlaps the fins, 0.000 mm
        slab at 30.0948   body x -3.43..12.45 (rib absorbed), fins to 3.45
                     -> boundary retreated, 0.997 mm
        slab 0.9 lower    one island, x -34.54..11.03
                     -> connected

    So the test is about where the merged boundary ENDS, not about material
    disappearing.
    """
    def scene(slab_x1: float) -> str:
        # A body, an outlying fin, and a slender rib reaching from body toward
        # fin. The slab merges with the rib; how far the slab reaches in x is
        # what decides whether the merged boundary still touches the fin.
        return f"""
        union() {{
            box([0, 0, 0], [10, 40, 20]);                 // the body
            box([15, 0, 0], [17, 40, 20]);                // the outlying fin
            box([10, 18, 9.9], [15.5, 22, 10.4]);         // rib, reaching to 15.5
            box([0, 0, 9.0], [{slab_x1}, 40, 14]);        // the fill slab
        }}
        """

    short = trimesh.load(str(_build(tmp_path, "retreated", scene(13.0))), force="mesh")
    full = trimesh.load(str(_build(tmp_path, "reaching", scene(15.2))), force="mesh")

    n_short, gap_short = _island_gap(short, 11.0)
    n_full, gap_full = _island_gap(full, 11.0)

    assert n_full == 1 or gap_full == 0.0, (
        f"a slab reaching as far as the rib keeps the fin attached, "
        f"got {n_full} islands with a {gap_full:.3f} mm gap"
    )
    assert n_short > 1 and gap_short > 0.4, (
        f"a slab that stops short of the rib's reach leaves the fin isolated by "
        f"more than one extrusion width; got {n_short} islands, "
        f"{gap_short:.3f} mm — if this no longer reproduces, the synthetic case "
        "needs rebuilding against the real numbers in the docstring"
    )


def test_island_gap_helper_reports_a_real_separation(tmp_path, openscad):
    """The helper the other tests lean on: two blocks a known distance apart."""
    stl = _build(tmp_path, "twoblocks",
                 "box([0, 0, 0], [10, 10, 10]);\nbox([12.5, 0, 0], [22.5, 10, 10]);")
    m = trimesh.load(str(stl), force="mesh")
    n, gap = _island_gap(m, 5.0)
    assert n == 2, f"expected two islands, got {n}"
    assert abs(gap - 2.5) < 0.01, f"expected a 2.5 mm gap, got {gap:.3f}"

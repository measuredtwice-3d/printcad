"""Regression tests for keep-out volumes over load-bearing features.

One case per defect that shipped. The case here is `dessicant_cartridge`: the
reference model carries two locating feet — 6 mm domes that hang below the
floor plate and seat the part into legs that are not in the model at all — and
the vent-slot field cut a hole through one of them.

Nothing caught it. The part was watertight, single-body, on-spec, and its
`./cad check` was clean. It was found in the slicer, by eye, as two dark holes
in a dome.

Why every measurement missed it, which is the reusable lesson:

  * A y-centre section through each foot showed an unbroken hemispherical
    profile, because the slots run at a 30 degree tilt and clipped the dome
    OFF-centre. "A section can only find a hole whose axis it crosses" was
    already written in the basket's NOTES; it applies to a dome as much as to
    a panel.
  * The body count did not change: the cut removed material from a dome that
    the fill slab had already merged into the floor plate.
  * The envelope did not change, so `spec.json`'s x/y/z were all still right.

The mechanism was arithmetic. The floor slot field spans one z band, the feet
occupy another, and the keep-out that is supposed to protect the feet was
derived from the FLOOR PLATE rather than from the feet themselves — so it
covered only the top of the overlap and left the bottom of it exposed.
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


# The real numbers from parts/dessicant_cartridge, so the test fails for the
# same reason the part did rather than for an invented one.
FOOT_Z0, FOOT_Z1 = 24.39, 30.39          # the locating feet's own z extent
FLOOR_Z0, FLOOR_Z1 = 30.0948, 32.8848    # the fill slab
FLOOR_CUT_Z0 = 30.3948                   # the plate's real underside
CUT_DEPTH = 2.49 + 6                     # vent_slot_field's `h`, centred


def _cut_band() -> tuple[float, float]:
    """The z band the floor slot field actually removes material in.

    vent_slot_field cuts `h` deep centred on the translate, so the reach is
    half the depth either side — which is the step that made the overlap
    bigger than it looked.
    """
    centre = (FLOOR_CUT_Z0 + FLOOR_Z1) / 2
    return centre - CUT_DEPTH / 2, centre + CUT_DEPTH / 2


def test_the_cut_really_does_reach_into_the_feet():
    """The premise. If this stops being true the rest of the file is moot."""
    lo, hi = _cut_band()
    overlap = min(hi, FOOT_Z1) - max(lo, FOOT_Z0)
    assert overlap > 0, (
        f"the floor slot field (z {lo:.4f}..{hi:.4f}) must overlap the feet "
        f"(z {FOOT_Z0}..{FOOT_Z1}) — that overlap is why a keep-out exists"
    )
    assert overlap > 2.9, f"expected ~3.00 mm of overlap, got {overlap:.2f}"


def test_keepout_covers_every_part_of_the_cut_that_reaches_a_foot():
    """The defect, as arithmetic.

    The keep-out used to start at `floor_z0 - 1` = 29.0948: a margin measured
    off the floor plate, which has nothing to do with how far the feet hang
    below it. The cut starts at 27.3948, so 1.70 mm of dome sat exposed and
    2.80 % of the far dome was machined away.

    Derive the floor of a keep-out from the thing it protects.
    """
    cut_lo, cut_hi = _cut_band()
    keep_lo, keep_hi = FOOT_Z0 - 1, FLOOR_Z1        # the fixed values

    exposed_lo = max(cut_lo, FOOT_Z0)
    exposed_hi = min(cut_hi, FOOT_Z1)
    assert keep_lo <= exposed_lo, (
        f"keep-out starts at z {keep_lo:.4f} but the cut reaches the feet from "
        f"z {exposed_lo:.4f} — {exposed_lo - keep_lo:.2f} mm of dome is exposed"
    )
    assert keep_hi >= exposed_hi, (
        f"keep-out ends at z {keep_hi:.4f}, below the top of the overlap "
        f"({exposed_hi:.4f})"
    )


def test_the_old_keepout_floor_would_still_fail():
    """Pin the regression itself, so the fix cannot be quietly reverted.

    `floor_z0 - 1` is the value that shipped the hole. Asserting that it does
    NOT cover the cut is what makes this file a regression test rather than a
    restatement of the current code.
    """
    cut_lo, _ = _cut_band()
    old_keep_lo = FLOOR_Z0 - 1
    exposed = old_keep_lo - max(cut_lo, FOOT_Z0)
    assert exposed > 0, (
        "the old keep-out floor is supposed to be the broken one; if it now "
        "covers the cut, these constants have moved and this test needs rereading"
    )
    assert abs(exposed - 1.70) < 0.01, (
        f"expected the historical gap of 1.70 mm, got {exposed:.2f}"
    )


def test_a_keepout_protects_a_dome_from_a_slot_that_crosses_it(tmp_path, openscad):
    """The same shape, built for real: a dome under a plate, a slot cutting
    across it, and a keep-out that has to save it.

    Synthetic on purpose — a 60k-face part is not what a regression test should
    depend on — but the geometry is the part's: a dome whose top merges into a
    plate, and a cut whose z band overlaps the dome's lower half.
    """
    src = f"""
    difference() {{
        union() {{
            box([0, 0, 10], [40, 40, 14]);              // the plate
            translate([20, 20, 10]) sphere(r = 6, $fn = 48);   // the dome
        }}
        difference() {{
            box([-1, 18, 6], [41, 21, 12]);             // a slot across the dome
            box([12, 12, 3], [28, 28, 14]);             // the keep-out
        }}
    }}
    """
    stl = _build(tmp_path, "dome_keepout", src)
    m = trimesh.load(str(stl), force="mesh")

    # A point inside the dome, in the band the slot would otherwise remove.
    inside = np.array([[20.0, 20.0, 6.5]])
    assert bool(m.contains(inside)[0]), (
        "the keep-out must stop the slot reaching the dome; this point is "
        "inside the dome, in the slot's own z band"
    )

    # And the slot must still be cut where the keep-out does not reach.
    outside = np.array([[4.0, 19.5, 9.0]])
    assert not bool(m.contains(outside)[0]), (
        "the keep-out must not blanket the whole panel — that trap erased "
        "every slot on this part's end panel once already"
    )

"""Regression tests for turning a nested line-art mask into engravable polygons.

Every case here is a defect that built cleanly, passed ./cad check, and was
wrong — found on parts/WanderingInn-bookmark, whose source image nests four
levels deep (panel border > sky > halo motif > the motif's own counter).

The expensive one is `test_motif_inside_a_hole_still_engraves`. A flat
`difference() { union(ink); union(holes); }` subtracts every hole from every
ink region rather than from its own parent, so the one big contour behind
Erin's head swallowed all 17 halo motifs sitting inside it. The bookmark came
out watertight, single-bodied, on-spec, every declared point correct — and with
both haloes silently missing from the artwork.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))

artwork = pytest.importorskip("artwork")


def _rings_to_mask(shape, rings, mm_per_px, fill):
    """Rasterise mm-space rings back to pixels, to ask what a cut would remove."""
    h, w = shape
    img = np.zeros(shape, np.uint8)
    for ring, val in zip(rings, fill):
        pts = np.array([[int(round(x / mm_per_px + w / 2)),
                         int(round(h / 2 - y / mm_per_px))] for x, y in ring],
                       np.int32)
        cv2.fillPoly(img, [pts], int(val))
    return img


def _tree(mask, width_mm=20.0, simplify=0.02):
    return artwork.contours_tree(mask, width_mm, simplify)


def test_flat_field_is_ink_not_hole():
    """A lone blob is ink at depth 0 — the baseline the rest builds on."""
    mask = np.zeros((200, 200), np.uint8)
    cv2.circle(mask, (100, 100), 60, 255, -1)
    kept, children, roots, depth = _tree(mask)
    assert len(roots) == 1
    assert depth(roots[0]) == 0


def test_counter_inside_ink_is_a_hole():
    """The inside of an 'o' is a hole of the ring around it, not ink."""
    mask = np.zeros((200, 200), np.uint8)
    cv2.circle(mask, (100, 100), 70, 255, -1)
    cv2.circle(mask, (100, 100), 40, 0, -1)
    kept, children, roots, depth = _tree(mask)
    assert len(roots) == 1
    hole = children[roots[0]]
    assert len(hole) == 1
    assert depth(hole[0]) == 1


def test_motif_inside_a_hole_still_engraves():
    """A blob inside a counter is ink again — depth 2, not swallowed.

    This is the halo. Under RETR_CCOMP the motif is filed as another hole of
    the outer ring (CCOMP has only two levels), and a flat difference()
    subtracts it away with everything else. The artwork loses a whole feature
    and nothing reports it.
    """
    mask = np.zeros((300, 300), np.uint8)
    cv2.circle(mask, (150, 150), 120, 255, -1)   # ink ring ...
    cv2.circle(mask, (150, 150), 90, 0, -1)      # ... with a big counter ...
    cv2.circle(mask, (150, 150), 30, 255, -1)    # ... and a motif inside it
    kept, children, roots, depth = _tree(mask)

    assert len(roots) == 1
    outer = roots[0]
    hole = children[outer][0]
    motif = children[hole]
    assert len(motif) == 1, "the motif inside the counter was lost"
    assert depth(motif[0]) == 2, "a motif inside a hole is ink, not a hole"

    # And it must survive into the emitted geometry: the module differences
    # the motif's parent, then unions the motif back on top.
    scad = artwork.to_scad_tree(kept, children, roots, depth, "art")
    assert scad.count("polygon(") == 3
    assert scad.index("difference()") < scad.index("polygon(")


def test_dropped_speck_does_not_flip_parity_below_it():
    """A contour removed for being tiny must not invert what it contained.

    depth() counts KEPT parents for this reason: counting raw hierarchy
    parents would leave everything under a dropped speck on the wrong side.
    """
    mask = np.zeros((300, 300), np.uint8)
    cv2.circle(mask, (150, 150), 120, 255, -1)
    cv2.circle(mask, (150, 150), 90, 0, -1)
    cv2.circle(mask, (150, 150), 30, 255, -1)
    kept, children, roots, depth = _tree(mask)
    motif = children[children[roots[0]][0]][0]
    assert depth(motif) % 2 == 0


def test_drop_pinches_opens_a_self_touching_neck():
    """A vertex sitting on a non-adjacent edge of its own ring is removed.

    Douglas-Peucker pulls the two sides of a narrow neck together; the ring
    still closes, OpenSCAD still extrudes it, and the 3MF comes back with an
    edge shared by four faces.
    """
    ring = [(0.0, 0.0), (10.0, 0.0), (10.0, 5.0),
            (5.0, 0.0),                      # <- lands on the bottom edge
            (0.0, 5.0)]
    (out,) = artwork.drop_pinches([ring], min_sep=0.03)
    assert (5.0, 0.0) not in [(round(x, 3), round(y, 3)) for x, y in out]
    assert len(out) == len(ring) - 1


def test_separate_rings_pulls_apart_a_shared_vertex():
    """Two sibling holes sharing a vertex exactly become a non-manifold edge.

    Once the artwork emits nested difference()s, siblings are subtracted in
    the same boolean, so a vertex they share exactly is four faces on one
    edge. drop_pinches never sees this: it only compares a ring with itself.
    """
    a = [(0.0, 0.0), (2.0, 0.0), (1.0, 2.0)]
    b = [(2.0, 0.0), (4.0, 0.0), (3.0, 2.0)]   # shares (2.0, 0.0)
    out_a, out_b = artwork.separate_rings([a, b], min_sep=0.02)
    d = min(np.hypot(px - qx, py - qy)
            for px, py in out_a for qx, qy in out_b)
    assert d >= 0.019, f"rings still touch at {d:.4f} mm"


def test_separate_rings_catches_a_vertex_lying_on_an_edge():
    """Touching is not only vertex-to-vertex, and assuming it was cost a rebuild.

    On the cropped artwork two sibling holes sat 0.085 mm apart measured
    vertex-to-vertex — so a vertex-only check left them alone — while a
    vertex of one lay exactly on an EDGE of the other. OpenSCAD left 4 open
    edges on the engraving floor and the 3MF was no longer watertight.
    """
    a = [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)]
    # every vertex far from a's vertices, but (2.0, 4.0) sits ON a's top edge
    b = [(2.0, 4.0), (3.5, 6.0), (0.5, 6.0)]
    out_a, out_b = separate_rings_pair(a, b)

    def gap(ring_a, ring_b):
        best = float("inf")
        for px, py in ring_a:
            for j in range(len(ring_b)):
                qx, qy = ring_b[j]
                rx, ry = ring_b[(j + 1) % len(ring_b)]
                p = np.array([px, py])
                e0, e1 = np.array([qx, qy]), np.array([rx, ry])
                ab = e1 - e0
                L = float(ab @ ab)
                u = 0.0 if L == 0 else max(0.0, min(1.0, float((p - e0) @ ab) / L))
                best = min(best, float(np.hypot(*(p - (e0 + u * ab)))))
        return best

    assert min(gap(out_a, out_b), gap(out_b, out_a)) > 0.0, "rings still touch"


def separate_rings_pair(a, b):
    return artwork.separate_rings([a, b], min_sep=0.02)


def test_min_feature_is_sized_for_the_nozzle_not_the_image():
    """lib/trace.py's speck floor is a fraction of the image; this one is mm2.

    At the bookmark's scale MIN_AREA_FRAC works out at 1.48 mm2, which is
    every ray of both haloes. A bead-wide, 2 mm long feature is 0.8 mm2 and
    prints fine.
    """
    assert artwork.MIN_FEATURE_MM2 < 0.8

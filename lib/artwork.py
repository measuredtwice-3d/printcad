"""Line-art masks to nested OpenSCAD polygons.

Contour extraction with RETR_TREE nesting, speck-parity and pinch handling,
and the nested difference() emitter. The lessons are from the Wandering Inn
bookmark (see parts/WanderingInn-bookmark/NOTES.md).
"""
from __future__ import annotations

import cv2
import numpy as np

# lib/trace.py drops any contour under MIN_AREA_FRAC of the image — 1.48 mm2
# here, which is sized for "this speck is JPEG noise" on a single icon. Every
# ray of both halos, and every little chess piece in them, is smaller than
# that, so the first build engraved the figures and silently left the haloes
# off. A feature one bead wide and 2 mm long is 0.8 mm2 and prints fine, so
# the floor is set from what the nozzle can lay down instead.
MIN_FEATURE_MM2 = 0.30


def _ell(r: int):
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))


def contours_tree(mask: np.ndarray, target_mm: float, simplify_mm: float):
    """Contours in mm, split into ink regions and the holes inside them.

    lib/trace.py uses RETR_LIST and relies on even-odd fill, which is right for
    one icon: an 'o' is an outer ring and a counter, and even-odd resolves it.
    It is WRONG here, and so is the obvious repair.

    This artwork nests several levels deep — the panel border encloses the
    sky, the sky encloses each halo motif, a motif encloses its own counter.
    Under even-odd every second level flips, and the first build engraved the
    whole navy sky and both bare margins as if they were ink; spec.json's
    `points` caught it, at two places the mask calls bare.

    RETR_CCOMP was the second try and is also wrong, less visibly. It has only
    two levels, so everything inside an outer boundary is filed as a hole of
    it however deep it really sits: all 17 halo motifs around Erin's head
    became holes in the sky and were subtracted away. The build was watertight,
    on-spec, passed every point, and quietly had no haloes in it.

    RETR_TREE keeps the full tree, and the rule is depth parity: a contour at
    even depth is ink, at odd depth is a hole in that ink.
    """
    found, hier = cv2.findContours(mask, cv2.RETR_TREE,
                                   cv2.CHAIN_APPROX_SIMPLE)
    h, w = mask.shape
    mm_per_px = target_mm / w
    min_area = MIN_FEATURE_MM2 / (mm_per_px * mm_per_px)

    def to_mm(c):
        eps = simplify_mm / mm_per_px
        c = cv2.approxPolyDP(c, eps, True)
        if len(c) < 3:
            return None
        return [((x - w / 2) * mm_per_px, (h / 2 - y) * mm_per_px)
                for x, y in c.reshape(-1, 2)]

    outers, holes = [], []
    if hier is None:
        return outers, holes

    # Keep the rings indexed by contour, so the tree can be walked below.
    kept: dict[int, list] = {}
    for i, c in enumerate(found):
        if cv2.contourArea(c) < min_area:
            continue
        ring = to_mm(c)
        if ring is not None:
            kept[i] = ring

    def nearest_kept_parent(i: int):
        parent = hier[0][i][3]
        while parent >= 0 and parent not in kept:
            parent = hier[0][parent][3]
        return parent

    def depth(i: int) -> int:
        """How many KEPT contours enclose contour i.

        Counting raw parents is not the same thing: a contour dropped for
        being under min_area must not flip the parity of everything inside
        it, or a motif lands on the wrong side of the difference.
        """
        d = 0
        parent = nearest_kept_parent(i)
        while parent >= 0:
            d += 1
            parent = nearest_kept_parent(parent)
        return d

    # children[i] = the kept contours whose nearest kept parent is i;
    # roots are the ones with no kept parent.
    children: dict[int, list[int]] = {i: [] for i in kept}
    roots: list[int] = []
    for i in kept:
        parent = nearest_kept_parent(i)
        if parent < 0:
            roots.append(i)
        else:
            children[parent].append(i)
    return kept, children, roots, depth


def drop_pinches(rings, min_sep: float = 0.03):
    """Drop vertices that sit on a non-adjacent edge of their own ring.

    Douglas-Peucker can pull the two sides of a narrow neck onto each other.
    The ring stays closed and OpenSCAD extrudes it happily, but the wall
    there has zero width, and the 3MF came back with 2 edges shared by four
    faces — a non-manifold pinch that ./cad check WARNs on and a slicer has
    to guess about. CLAUDE.md's rule is that a mesh which is not watertight
    does not get handed over, so the neck is removed here rather than
    explained away.

    Removing the offending vertex opens the neck back up: the edge either
    side of it spans the pinch instead of touching across it.

    `separate_rings` below handles the other half of the same problem: two
    DIFFERENT rings meeting at a shared vertex. Both matter, and neither
    catches the other's case.
    """
    out = []
    for ring in rings:
        pts = np.asarray(ring, dtype=float)
        n = len(pts)
        if n < 4:
            out.append(ring)
            continue
        drop = set()
        for i in range(n):
            if i in drop:
                continue
            a = pts[i]
            for j in range(n):
                if j in (i, (i - 1) % n, (i + 1) % n):
                    continue
                b, c = pts[j], pts[(j + 1) % n]
                ab = c - b
                L = float(ab @ ab)
                if L == 0.0:
                    d = float(np.hypot(*(a - b)))
                else:
                    u = max(0.0, min(1.0, float((a - b) @ ab) / L))
                    d = float(np.hypot(*(a - (b + u * ab))))
                if d < min_sep:
                    drop.add(i)
                    break
        if drop and n - len(drop) >= 3:
            pts = np.array([q for k, q in enumerate(pts) if k not in drop])
        out.append([(float(x), float(y)) for x, y in pts])
    return out


def _point_to_segment(p, a, b) -> float:
    ab = b - a
    L = float(ab @ ab)
    if L == 0.0:
        return float(np.hypot(*(p - a)))
    u = max(0.0, min(1.0, float((p - a) @ ab) / L))
    return float(np.hypot(*(p - (a + u * ab))))


def separate_rings(rings, min_sep: float = 0.02):
    """Pull apart two different rings that touch.

    drop_pinches only ever looks at one ring against itself. Once the
    artwork is emitted as nested difference()s, two sibling holes are
    subtracted from the same parent in the same boolean, and a place where
    they touch becomes an edge with the wrong number of faces on it.

    Vertex-to-vertex is not enough, and assuming it was cost a rebuild: on
    the cropped artwork two sibling holes sat 0.085 mm apart by vertex — so
    this function left them alone — while a VERTEX OF ONE LAY EXACTLY ON AN
    EDGE OF THE OTHER. OpenSCAD left 4 open edges on the engraving floor and
    the 3MF was no longer watertight. So each vertex is measured against the
    other ring's EDGES, which is the same test drop_pinches makes within one
    ring, and the same one that matters here.
    """
    arrs = [np.asarray(r, dtype=float) for r in rings]
    for i in range(len(arrs)):
        for j in range(i + 1, len(arrs)):
            a, b = arrs[i], arrs[j]
            # cheap bbox reject first — most pairs are nowhere near
            if (a[:, 0].min() > b[:, 0].max() + min_sep
                    or b[:, 0].min() > a[:, 0].max() + min_sep
                    or a[:, 1].min() > b[:, 1].max() + min_sep
                    or b[:, 1].min() > a[:, 1].max() + min_sep):
                continue
            # Every vertex of a against every edge of b, and vice versa.
            for src, dst in ((a, b), (b, a)):
                for vi in range(len(src)):
                    nd, nj = min(
                        (_point_to_segment(src[vi], dst[j],
                                           dst[(j + 1) % len(dst)]), j)
                        for j in range(len(dst)))
                    if nd >= min_sep:
                        continue
                    e0, e1 = dst[nj], dst[(nj + 1) % len(dst)]
                    ab = e1 - e0
                    L = float(ab @ ab)
                    u = 0.0 if L == 0.0 else max(
                        0.0, min(1.0, float((src[vi] - e0) @ ab) / L))
                    v = src[vi] - (e0 + u * ab)
                    n = float(np.hypot(*v))
                    # Coincident: push away from the other ring's centroid,
                    # which always has a direction where the difference does
                    # not.
                    if n < 1e-9:
                        v = src[vi] - dst.mean(axis=0)
                        n = float(np.hypot(*v))
                        if n < 1e-9:
                            v, n = np.array([1.0, 0.0]), 1.0
                    src[vi] = src[vi] + (v / n) * (min_sep - nd + 1e-4)
    return [[(float(x), float(y)) for x, y in r] for r in arrs]


def to_scad_tree(kept, children, roots, depth, module_name: str) -> str:
    """Emit the contour tree as nested difference()s.

    One flat `difference() { union(outers); union(holes); }` is wrong, and it
    is wrong in a way that builds cleanly and looks almost right. Every hole
    cuts every ink region, not just the one it lies in — so the single big
    contour behind Erin's head (x +-18.8, y -10..60.8, a hole in the panel)
    subtracted all 17 halo motifs sitting inside it. The bookmark came out
    watertight, single-bodied, on-spec, and with both haloes missing.

    A hole must only cut its OWN parent, and anything inside that hole is a
    fresh ink region again. So each ink contour becomes
    `difference() { itself; its immediate holes; }` and each hole's own
    children recurse back to ink, one level down.
    """
    def poly(i: int, indent: str) -> str:
        pts = ", ".join(f"[{x:.3f}, {y:.3f}]" for x, y in kept[i])
        return f"{indent}polygon([{pts}]);"

    def ink(i: int, indent: str) -> list[str]:
        holes = children[i]
        if not holes:
            return [poly(i, indent)]
        out = [f"{indent}difference() {{", poly(i, indent + "    ")]
        for hidx in holes:
            out.append(poly(hidx, indent + "    "))
        out.append(f"{indent}}}")
        # Anything inside a hole is ink again, unioned back on top.
        for hidx in holes:
            for gidx in children[hidx]:
                out += ink(gidx, indent)
        return out

    body = [f"module {module_name}() {{", "    union() {"]
    for i in roots:
        if depth(i) % 2 == 0:
            body += ink(i, "        ")
    body.append("    }")
    body.append("}")
    return "\n".join(body)


# ---- line weight ---------------------------------------------------------
# An outline grown to one width says only "edge here". Thinned to its centre
# line and redrawn a disc at a time, each pixel can carry its own weight:
# heavy on a shadow side, fine on a small form. From the Klbkch bookmark,
# 2026-11-02 (parts/WanderingInn-bookmark-klbkch/NOTES.md).

def thin(mask: np.ndarray) -> np.ndarray:
    """Zhang-Suen thinning: `mask` to a one-pixel, 8-connected centre line."""
    a = np.pad(mask.astype(np.uint8), 1)
    while True:
        changed = False
        for step in (0, 1):
            c = a[1:-1, 1:-1]
            p2, p3, p4 = a[:-2, 1:-1], a[:-2, 2:], a[1:-1, 2:]
            p5, p6, p7 = a[2:, 2:], a[2:, 1:-1], a[2:, :-2]
            p8, p9 = a[1:-1, :-2], a[:-2, :-2]
            ring = [p2, p3, p4, p5, p6, p7, p8, p9, p2]
            nb = sum(n.astype(np.int16) for n in ring[:8])
            turns = sum(((ring[i] == 0) & (ring[i + 1] == 1)).astype(np.int16) for i in range(8))
            if step == 0:
                side = (p2 * p4 * p6 == 0) & (p4 * p6 * p8 == 0)
            else:
                side = (p2 * p4 * p8 == 0) & (p2 * p6 * p8 == 0)
            drop = (c == 1) & (nb >= 2) & (nb <= 6) & (turns == 1) & side
            if drop.any():
                c[drop] = 0         # a view: this edits `a`
                changed = True
        if not changed:
            return a[1:-1, 1:-1].astype(bool)


def stroke_taper(skel: np.ndarray, length_px: int) -> np.ndarray:
    """0 at each free end of a centre line, rising to 1 `length_px` along it.

    Measured along the line itself (a geodesic walk), so a stroke passing near
    another's end is not thinned by it. A closed loop has no end and stays 1.
    """
    s = skel.astype(np.uint8)
    nb = cv2.filter2D(s, -1, np.ones((3, 3), np.float32)) - s
    front = skel & (nb == 1)
    seen = front.copy()
    dist = np.full(skel.shape, float(length_px), np.float32)
    dist[front] = 0
    for i in range(1, length_px):
        front = cv2.dilate(front.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) & skel & ~seen
        if not front.any():
            break
        dist[front] = i
        seen |= front
    return dist / length_px


def draw_strokes(skel: np.ndarray, radius: np.ndarray) -> np.ndarray:
    """Each centre-line pixel as a disc of its own `radius` (int px), unioned."""
    out = np.zeros(skel.shape, np.uint8)
    for r in np.unique(radius[skel]):
        sel = (skel & (radius == r)).astype(np.uint8)
        out |= cv2.dilate(sel, _ell(int(r)))
    return out.astype(bool)


def draw_widths(skel: np.ndarray, width: np.ndarray) -> np.ndarray:
    """Each centre-line pixel as a disc `width` px across (int), unioned.

    draw_strokes by diameter, so a line can be an even number of pixels wide:
    by radius the only widths are odd, and at 0.06 mm/px the step from 5 px
    to 7 is 0.30 mm to 0.42 with nothing between. An even disc sits half a
    pixel off its centre line.
    """
    out = np.zeros(skel.shape, np.uint8)
    for d in np.unique(width[skel]):
        sel = (skel & (width == d)).astype(np.uint8)
        out |= cv2.dilate(sel, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(d), int(d))))
    return out.astype(bool)

"""Measure an STL and judge whether it will actually print.

Two separate questions, kept separate in the report:

  integrity — is this a valid solid? A slicer will accept a broken mesh and
              produce confident nonsense from it, so this is checked first.
  printability — is the solid printable on an FDM machine without surprises?

Numbers here are the loop's ground truth. A render tells you the shape is wrong;
these tell you the dimensions are wrong, which is the failure that survives
visual inspection.
"""

from __future__ import annotations

import json
import math
import re
import zipfile
from pathlib import Path
from typing import NamedTuple

import numpy as np
import trimesh

from cadkit import BED_X, BED_Y, BED_Z, DENSITY

# Nozzle and slicer assumptions. NOZZLE is the stock hotend; a part printed on
# another declares it in print.json and its 3MF says so (nozzle_of), so the
# limits below are the 0.4's and each check scales them from the file's own.
NOZZLE = 0.4
MIN_WALL = 2 * NOZZLE          # a wall thinner than two extrusions is unreliable
OVERHANG_LIMIT_DEG = 45.0      # steeper than this needs support
OVERHANG_TOLERANCE_DEG = 1.0   # slack, so a designed-for-45 chamfer is not flagged
BRIDGE_LIMIT_DEG = 10.0        # within this of dead flat, treat as a bridge, not a wall
BED_MARGIN = 3.0               # keep off the very edge of the plate
FILAMENT_DIA = 1.75
DEGENERATE_AREA = 1e-9         # mm^2; below this a triangle carries no geometry

PASS, WARN, FAIL = "pass", "warn", "fail"


class Report:
    def __init__(self) -> None:
        self.checks: list[dict] = []
        self.metrics: dict = {}

    def check(self, name: str, status: str, detail: str) -> None:
        self.checks.append({"name": name, "status": status, "detail": detail})

    @property
    def worst(self) -> str:
        if any(c["status"] == FAIL for c in self.checks):
            return FAIL
        if any(c["status"] == WARN for c in self.checks):
            return WARN
        return PASS


class ThicknessSamples(NamedTuple):
    d: np.ndarray          # distance from each sample to the face its ray exits through
    entry: np.ndarray      # the sample points (N, 3)
    cos: np.ndarray        # entry normal . exit normal: -1 is a true wall, 0 a corner
    same_body: np.ndarray  # the exit face belongs to the same connected solid
    into_air: np.ndarray   # just past the exit face is empty space, not more solid
    outside: np.ndarray    # the sample itself sits on the outer surface, not a buried face


# A wall is two faces looking at each other. Anything more than this far from
# antiparallel is a chamfer or a knife-edge meeting at an angle, not a wall:
# a 15 deg V-flank fin is 30 deg off and still counts; a 45 deg chamfer
# meeting a vertical wall is 45 deg off and does not.
THIN_ANTIPARALLEL_COS = -math.cos(math.radians(40.0))


class NotChecked(Exception):
    """A measurement that could not be taken. Never a pass: see _not_checked."""


def _not_checked(r: Report, name: str, why: str, declared: str | None = None) -> None:
    """Say a check did not run, rather than leaving it out of the report.

    _thickness_samples used to swallow every exception and _check_thickness
    then returned without a line, so a part declaring min_wall could lose its
    FAIL with nothing to say it had. A check that could not run has shown
    nothing (text-to-cad's NOT CHECKED, which is never a pass): it WARNs, and
    FAILs where spec.json declared the value it would have enforced.
    """
    r.check(name, FAIL if declared else WARN,
            f"NOT CHECKED — {why}. A check that could not run is not a pass"
            + (f"; {declared} is declared, so this fails until it runs" if declared else ""))


def _thickness_samples(mesh: trimesh.Trimesh, n: int = 1500) -> ThicknessSamples:
    """Local wall thickness at n surface points, by casting a ray straight into
    the solid and keeping the face it exits through.

    Raises NotChecked if the ray engine cannot run. This is a sampled
    estimate, not a proof: a thin feature smaller than the sample spacing can
    be missed.
    """
    try:
        # Seeded: an unseeded sample made thin_fraction jitter between two
        # runs of the same file, which turned every sweep diff into noise.
        points, face_idx = trimesh.sample.sample_surface(mesh, n, seed=0)
        normals = mesh.face_normals[face_idx]
        # Start just inside the surface so the origin face is not itself hit.
        origins = points - normals * 1e-4
        dirs = -normals
        # Every hit along each ray, not just the first: the exit face is the
        # nearest, and the one behind it says whether the wall has AIR on its
        # far side. D13_case's 0.25 mm fill slab sits face-to-face under the
        # crate floor -- its top face is a real face 0.25 mm from its bottom,
        # but the crate's bottom face is at the same distance and solid
        # continues for 3 mm; the slicer merges the touching shells. A
        # contains() test just past a coincident pair is parity-ambiguous, so
        # the distance to the next hit is used instead: 0 for a buried
        # boundary, nothing close for a wall.
        locs, idx_ray, idx_tri = mesh.ray.intersects_location(
            origins, dirs, multiple_hits=True
        )
        if len(idx_ray) == 0:
            raise NotChecked("no ray cast into the surface came out the other side")
        dist = np.linalg.norm(locs - origins[idx_ray], axis=1)
        order = np.lexsort((dist, idx_ray))
        idx_ray, idx_tri, dist, locs = idx_ray[order], idx_tri[order], dist[order], locs[order]
        first = np.r_[True, idx_ray[1:] != idx_ray[:-1]]
        pos = np.flatnonzero(first)
        rays, d, tri = idx_ray[first], dist[first], idx_tri[first]
        run_len = np.r_[pos[1:], len(idx_ray)] - pos
        second = np.full(len(rays), np.inf)
        second[run_len > 1] = dist[pos[run_len > 1] + 1]
        # Is there air beyond the exit face? The ray engine reports an exactly
        # coincident face pair (slab top on crate bottom) as ONE hit, which
        # breaks both the next-hit distance and mesh.contains() for any ray
        # that crosses that plane. So the parity is counted along a ray that
        # continues ONWARD from just past the exit, in the direction the
        # sample ray was already travelling: the merged pair is behind it.
        beyond = locs[first] + dirs[rays] * 0.05
        into_air = ((second - d) > 0.1) & ~_parity_inside(mesh, beyond, dirs[rays])

        cos = np.einsum("ij,ij->i", normals[rays], mesh.face_normals[tri])
        labels = trimesh.graph.connected_component_labels(
            mesh.face_adjacency, node_count=len(mesh.faces))
        same = labels[face_idx[rays]] == labels[tri]
        # Samples land on every face, including one buried inside the part
        # (the top of that same fill slab, face-to-face with the crate). A
        # sample on the real surface has air a hair along its own normal.
        outside = ~_parity_inside(mesh, points[rays] + normals[rays] * 0.05, normals[rays])
        return ThicknessSamples(d, points[rays], cos, same, into_air, outside)
    except NotChecked:
        raise
    except Exception as e:
        raise NotChecked(f"the wall-thickness rays failed ({type(e).__name__}: {e})") from e


def _parity_inside(mesh, pts: np.ndarray, dirs: np.ndarray) -> np.ndarray:
    """Inside/outside by crossing parity along a caller-chosen direction.

    mesh.contains() picks its own ray and is fooled by exactly coincident
    faces (two touching shells), which the engine counts once. Casting from
    a point that has just crossed such a plane, in the direction it was
    going, keeps the coincident pair off the counting ray."""
    _, idx_ray, _ = mesh.ray.intersects_location(pts, dirs, multiple_hits=True)
    counts = np.bincount(idx_ray, minlength=len(pts))
    return (counts % 2) == 1


def _check_thickness(r: Report, mesh: trimesh.Trimesh, spec: dict | None,
                     nozzle: float = NOZZLE) -> None:
    """Flag walls thinner than two nozzle widths -- and say WHERE.

    The old form counted every short ray. On a gridfinity plate a tenth of
    the samples sit on the socket chamfers' knife edges, where a ray into the
    surface leaves through the adjacent face a fraction of a millimetre away:
    13 of 31 parts carried the WARN, four NOTES files pre-explained it, and
    when micro_gauge's WARN was a real 0.1 mm membrane across its funnel
    mouth it was explained away too. A check nobody reads catches nothing.

    Four things make a short ray a THIN WALL here: it exits through a face
    looking back at the one it entered (antiparallel within 40 deg -- a
    chamfer edge is not), that face belongs to the same solid (a neighbouring
    object across a gap is not), there is air beyond it (a shell boundary
    buried in solid is not), and the distance is under the limit. The
    result carries the bounding box of the thin samples, so "12% thin" is a
    place to look, not a statistic to argue with. `min_wall` in spec.json
    sets the limit and makes a breach a FAIL.
    """
    declared = bool(spec) and spec.get("min_wall") is not None
    try:
        th = _thickness_samples(mesh)
    except NotChecked as e:
        _not_checked(r, "wall thickness", str(e), "min_wall" if declared else None)
        return
    limit = float(spec["min_wall"]) if declared else 2 * nozzle
    wall_like = (th.cos < THIN_ANTIPARALLEL_COS) & th.same_body & th.into_air & th.outside
    # A wall AT the limit is not under it. Pocket floors designed at exactly
    # 0.80 mm measured 0.7999 through float rounding and made a third of the
    # Klbkch bookmark frame a thin-wall WARN. 5 microns is below anything
    # a printer resolves.
    confirmed = wall_like & (th.d < limit - 0.005)
    count = int(confirmed.sum())
    thin = count / len(th.d)
    area = float(mesh.area)

    walls = th.d[wall_like]
    r.metrics["thickness_p1_mm"] = round(float(np.percentile(walls, 1)), 3) if len(walls) else None
    r.metrics["thickness_median_mm"] = round(float(np.median(th.d)), 3)
    r.metrics["thin_fraction"] = round(thin, 4)
    r.metrics["thin_area_mm2"] = round(thin * area, 1)

    if count:
        pts = th.entry[confirmed]
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        r.metrics["thin_bounds"] = [[round(float(v), 2) for v in lo],
                                    [round(float(v), 2) for v in hi]]
        where = (f"around x[{lo[0]:.1f},{hi[0]:.1f}] y[{lo[1]:.1f},{hi[1]:.1f}] "
                 f"z[{lo[2]:.2f},{hi[2]:.2f}]")
        thinnest = float(th.d[confirmed].min())

    declared = f" (min_wall {limit:.2f} declared)" if declared else ""
    # Fewer than five of 1500 samples is below what a sample can distinguish
    # from a stray ray through a corner; with a declared min_wall it is still
    # reported, because the author asked.
    if count < 5:
        r.check("wall thickness", PASS,
                f"thinnest wall {r.metrics['thickness_p1_mm'] or 0:.2f} mm"
                + (f"; {count} sample(s) under {limit:.2f} {where}" if count else
                   f" (>= {limit:.1f}); chamfer edges and gaps to other bodies not counted")
                + declared)
        return
    status = FAIL if declared else WARN
    r.check(
        "wall thickness", status,
        f"{100 * thin:.1f}% of the surface ({thin * area:.0f} mm2) is under "
        f"{limit:.2f} mm (thinnest {thinnest:.2f}), {where} — two {nozzle} mm nozzle "
        f"widths is the floor for a wall; chamfer edges, gaps to other bodies and buried "
        f"shell boundaries are not counted"
        + declared,
    )


# A gap narrower than this is closed by the beads either side of it: the
# nozzle's width plus what a bead spreads. spirit_box's tuning dial was
# engraved at 0.3-0.4 mm and printed with its lettering partly shut.
MIN_GAP = NOZZLE + 0.05
# An opening that exists over less height than this spans a layer or two at
# most; whether it closes cannot matter, and engraved text wants 0.6 mm of
# depth anyway. spirit_box's front and back pin-hole tips, 0.14 mm apart,
# made such a band.
MIN_GAP_DEPTH = 0.3


def _flat_bands(mesh: trimesh.Trimesh, max_levels: int = 40) -> list[tuple[float, float]]:
    """Consecutive pairs of the part's distinct horizontal-face heights.

    An engraving, slot or pocket runs from its floor to the face it is cut
    into, both horizontal, so it is open throughout one of these bands.
    """
    n, c = mesh.face_normals, mesh.triangles_center
    zs = np.unique(np.round(c[np.abs(n[:, 2]) > 0.99][:, 2], 2))
    bands = [(float(a), float(b)) for a, b in zip(zs[:-1], zs[1:]) if b - a >= 0.1]
    if len(bands) > max_levels:
        keep = np.linspace(0, len(bands) - 1, max_levels).round().astype(int)
        bands = [bands[i] for i in sorted(set(keep))]
    return bands


def _flat_levels(mesh: trimesh.Trimesh, max_levels: int = 40) -> list[float]:
    """The midpoint of each of `_flat_bands`: where every band is sectioned."""
    return [(a + b) / 2 for a, b in _flat_bands(mesh, max_levels)]


def _narrow_pieces(void, w: float) -> list:
    """The parts of `void` narrower than `w` that are strokes, not corners.

    Opening the void with a disc of diameter w removes everything a bead of
    that width cannot reach. That includes the corner of EVERY shape: a sharp
    corner rounds off. So a leftover piece counts only if it is a strip at
    least twice as long as `w`, and not a speck.
    """
    rest = void.difference(void.buffer(-w / 2).buffer(w / 2))
    out = []
    for g in getattr(rest, "geoms", [rest]):
        if g.is_empty or g.area < 0.05:
            continue
        xs, ys = g.minimum_rotated_rectangle.exterior.coords.xy
        if max(np.hypot(np.diff(xs), np.diff(ys))) >= 2 * w:
            out.append(g)
    return out


def _check_narrow_openings(r: Report, mesh: trimesh.Trimesh, spec: dict | None,
                           nozzle: float = NOZZLE) -> None:
    """Flag openings the nozzle prints shut -- engraved text above all.

    The complement of the thin-wall check: a WALL under two beads is too thin
    to print, and a GAP under one bead (plus its spread) is closed by the
    beads either side of it. spirit_box's dial lettering was cut 0.3-0.4 mm
    wide -- 31 of 89 shapes narrower than 0.4 mm all along -- and every other
    check passed it; the print came out with its text partly closed.

    Sections are taken midway between the part's horizontal faces, so every
    engraving is open in at least one. Two findings, both located:
    - an opening narrower than the limit ALL ALONG prints shut;
    - a stroke with a narrow stretch closes there, which is what "partly
      closed" looks like. Corner rounding is not counted.
    `min_gap` in spec.json sets the limit and makes a breach a FAIL.
    """
    from shapely.geometry import box
    from shapely.ops import unary_union

    declared = bool(spec) and spec.get("min_gap") is not None
    w = float(spec["min_gap"]) if declared else nozzle + (MIN_GAP - NOZZLE)

    def regions(z: float) -> tuple[list, list]:
        """(openings shut all along, narrow strokes) in the section at z."""
        section = mesh.section(plane_origin=[0.0, 0.0, z], plane_normal=[0, 0, 1])
        if section is None:
            return [], []
        planar, _ = section.to_2D(to_2D=np.eye(4))
        polys = list(_polygons_full(planar))
        if not polys:
            return [], []
        solid = unary_union(polys)
        void = box(*solid.bounds).buffer(2.0).difference(solid)
        shut, strokes = [], []
        for comp in getattr(void, "geoms", [void]):
            # The same speck rule as _narrow_pieces: a void under 0.05 mm2 is
            # a sliver left by a boolean, not an opening anyone designed, and
            # closing it changes nothing (switch_case carries two, 0.01 mm2).
            if comp.area < 0.05:
                continue
            if comp.buffer(-w / 2).is_empty:
                shut.append(comp)
            else:
                strokes.extend(_narrow_pieces(comp, w))
        return shut, strokes

    bands = _flat_bands(mesh)
    levels = [(a + b) / 2 for a, b in bands]
    worst = (0, 0.0, None)
    found = []
    for (a, b), z in zip(bands, levels):
        if b - a < MIN_GAP_DEPTH:
            continue
        shut, strokes = regions(z)
        if not shut and not strokes:
            continue
        # Engraved text is narrow from its floor to its face. The point of a
        # horizontal teardrop, the top of a round hole, the pinch of a V-slot
        # are narrow for a sliver of height -- and printing them shut is
        # harmless. So a piece counts only if it is still narrow a quarter of
        # the band above and below. spirit_box's standing pin holes are how
        # this was found.
        d = (b - a) / 4
        near = [unary_union([*s, *t]) for s, t in (regions(z - d), regions(z + d))]

        def persists(g):
            return all(not n.is_empty and g.intersection(n).area >= 0.5 * g.area for n in near)

        shut = [g for g in shut if persists(g)]
        strokes = [g for g in strokes if persists(g)]
        found += [(g.bounds, z) for g in shut + strokes]
        narrow = sum(g.area for g in shut + strokes)
        if (len(shut), narrow) > worst[:2]:
            worst = (len(shut), narrow, z)

    shut, narrow, zw = worst
    r.metrics["narrow_shut"] = shut
    r.metrics["narrow_mm2"] = round(narrow, 2)
    limit = f"{w:.2f} mm" + (" (min_gap declared)" if declared else "")
    if shut == 0 and narrow < 0.5:
        r.check("narrow openings", PASS,
                f"no opening narrower than {limit} across {len(levels)} section(s)")
        return
    lo = np.min([[b[0], b[1], z] for b, z in found], axis=0)
    hi = np.max([[b[2], b[3], z] for b, z in found], axis=0)
    r.metrics["narrow_bounds"] = [[round(float(v), 2) for v in lo],
                                  [round(float(v), 2) for v in hi]]
    r.check(
        "narrow openings", FAIL if declared else WARN,
        f"{shut} opening(s) narrower than {limit} all along will print shut, and "
        f"{narrow:.1f} mm2 of strokes closes where it narrows (worst at z={zw:.2f} "
        f"of {len(levels)} sections), around x[{lo[0]:.1f},{hi[0]:.1f}] "
        f"y[{lo[1]:.1f},{hi[1]:.1f}] z[{lo[2]:.2f},{hi[2]:.2f}] — a {nozzle} mm "
        f"nozzle closes a gap under {w:.2f} mm; widen engraved strokes with "
        f"offset(r=) or use a smaller nozzle",
    )


def clean_mesh(raw: trimesh.Trimesh) -> tuple[trimesh.Trimesh, int]:
    """Drop the triangles every slicer discards — zero-area faces, and faces
    that name the same vertex twice — before anything judges or exports the
    mesh. Returns (mesh, faces dropped); the input is left untouched.

    OpenSCAD's manifold backend emits a handful of these on almost any model.
    A slicer shrugs; not everything downstream does. Eight faces of the form
    <triangle v1="97" v2="97" v3="103"/> in out/upper_stretcher/part.3mf made
    lib3mf refuse the whole file ("Invalid Model Coordinate Indices"), so
    ./cad show and the viewer push crashed on a part that ./cad check — which
    already dropped them before judging — reported as clean. build.py now runs
    this before export, so the 3MF carries exactly what the checker judged and
    the two cannot disagree about the same file.
    """
    faces = np.asarray(raw.faces)
    repeated = (
        (faces[:, 0] == faces[:, 1])
        | (faces[:, 1] == faces[:, 2])
        | (faces[:, 0] == faces[:, 2])
    )
    keep = (raw.area_faces > DEGENERATE_AREA) & ~repeated
    dropped = int((~keep).sum())
    if not dropped:
        return raw, 0
    mesh = _split_t_junctions(raw, ~keep & ~repeated)
    mesh = _collapse_needles(mesh)
    keep = (mesh.area_faces > DEGENERATE_AREA) & ~(
        (mesh.faces[:, 0] == mesh.faces[:, 1]) | (mesh.faces[:, 1] == mesh.faces[:, 2])
        | (mesh.faces[:, 0] == mesh.faces[:, 2]))
    mesh.update_faces(keep)
    mesh.remove_unreferenced_vertices()
    return mesh, dropped


# A degenerate triangle whose shortest edge is under this is a NEEDLE: its two
# close corners are one point that float arithmetic split. 0.1 micron, 40x
# under the 4 micron sliver gap upper_stretcher's test keeps open.
NEEDLE_EDGE = 1e-4               # mm


def _collapse_needles(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """Merge the two ends of each remaining degenerate triangle's shortest
    edge, when that edge is under NEEDLE_EDGE, so the triangle (and the one
    across that edge) drops out with a repeated corner and the surface stays
    closed. fm1cover's domes cut a 3-million-face reference, and OpenSCAD
    wrote it watertight with three needles in it (short edges 0.24-23 nm);
    deleting them opened 3 boundary edges and failed the part (2026-12-11).
    The T-junction pass runs first: a stitch has no short edge, and is split."""
    faces = np.asarray(mesh.faces)
    rep = (faces[:, 0] == faces[:, 1]) | (faces[:, 1] == faces[:, 2]) | (faces[:, 0] == faces[:, 2])
    bad = np.flatnonzero((mesh.area_faces <= DEGENERATE_AREA) & ~rep)
    if not len(bad):
        return mesh
    verts = np.asarray(mesh.vertices)
    parent = np.arange(len(verts))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    merged = False
    for fi in bad:
        f = faces[fi]
        lens = [np.linalg.norm(verts[f[(k + 1) % 3]] - verts[f[k]]) for k in range(3)]
        k = int(np.argmin(lens))
        if lens[k] >= NEEDLE_EDGE:
            continue
        a, b = root(f[k]), root(f[(k + 1) % 3])
        if a != b:
            parent[max(a, b)] = min(a, b)
            merged = True
    if not merged:
        return mesh
    remap = np.array([root(i) for i in range(len(verts))])
    return trimesh.Trimesh(verts.copy(), remap[faces], process=False)


# How far off its long edge a zero-area triangle's middle corner may sit and
# still be a T-junction rather than a gap: float noise, not a modelling error.
T_JUNCTION_TOL = 1e-6


def _split_t_junctions(raw: trimesh.Trimesh, flat: np.ndarray) -> trimesh.Trimesh:
    """Make dropping the zero-area triangles `flat` leave the surface closed
    where they were STITCHES, not patches.

    A notch cut into a straight edge leaves the edge's two remnants and the
    notch's far corner collinear, and OpenSCAD's cap triangulation can join
    them in a triangle of zero area: corners A, M, C in a line, M between. Its
    long edge AC is shared with one real triangle, whose other side never got
    a vertex at M -- a T-junction, closed by the zero-area face. Dropped
    alone, it opened the Klbkch bookmark's latte layer with six edges along
    one pixel row, the assembled figure stopped being one solid, and ./cad
    check ran for ten minutes before segfaulting in the section code
    (2026-11-02). So the real triangle across AC is split at M first, and the
    zero-area one then goes without leaving a hole.

    Only where M lies ON AC (T_JUNCTION_TOL) and AC has exactly one other
    triangle. A gap bridged by slivers -- upper_stretcher's 4 micron one, the
    case tests/test_checks.py::test_degenerate_triangles_do_not_mask_an_open_surface
    keeps -- has its middle corner off the line or no partner, and is dropped
    as before, so the check still sees the hole.
    """
    faces = np.asarray(raw.faces).copy()
    verts = np.asarray(raw.vertices)
    todo = list(np.flatnonzero(flat))
    # Stitches already split around. They are still in `faces` until the
    # caller drops them, but no longer count as a neighbour: relc_brown had
    # two on one edge, the second lying on a side of the first, and with the
    # first still counted the second's long edge had two partners and was
    # taken for a gap (2026-11-13).
    done: set[int] = set()
    changed = False
    for _ in range(len(todo) + 1):
        if not todo:
            break
        edge_faces: dict[tuple[int, int], list[int]] = {}
        for fi, f in enumerate(faces):
            for a, b in ((f[0], f[1]), (f[1], f[2]), (f[2], f[0])):
                edge_faces.setdefault((min(a, b), max(a, b)), []).append(fi)
        progress, rest = False, []
        for fi in todo:
            f = faces[fi]
            pts = verts[f]
            lens = [np.linalg.norm(pts[(k + 1) % 3] - pts[k]) for k in range(3)]
            k = int(np.argmax(lens))                 # long edge f[k] -> f[k+1]
            a, c, m = f[k], f[(k + 1) % 3], f[(k + 2) % 3]
            ac = verts[c] - verts[a]
            t = float(np.dot(verts[m] - verts[a], ac) / max(np.dot(ac, ac), 1e-30))
            off = np.linalg.norm(verts[a] + t * ac - verts[m])
            if not (0 < t < 1 and off < T_JUNCTION_TOL):
                continue
            others = [g for g in edge_faces.get((min(a, c), max(a, c)), []) if g != fi]
            partners = [g for g in others if g not in done]
            if others and not partners:              # only a stitch split this pass: the map is stale
                rest.append(fi)
                continue
            if len(partners) != 1:
                continue
            g = partners[0]
            if g in todo:                            # its partner is a sliver too: later
                rest.append(fi)
                continue
            gf = list(faces[g])
            r = next((j for j in range(3) if {gf[j], gf[(j + 1) % 3]} == {a, c}), None)
            if r is None:                            # g was split this pass: the map is stale
                rest.append(fi)
                continue
            g0, g1, g2 = gf[r], gf[(r + 1) % 3], gf[(r + 2) % 3]
            faces[g] = [g0, m, g2]
            faces = np.vstack([faces, [m, g1, g2]])
            done.add(fi)
            progress = changed = True
        todo = rest
        if not progress:
            break
    if not changed:
        return raw.copy()
    return trimesh.Trimesh(verts.copy(), faces, process=False)


def fold_pairs(mesh: trimesh.Trimesh) -> np.ndarray:
    """Adjacent faces lying in one plane and facing opposite ways: the surface
    doubled back on itself. (n, 2) face indices.

    Not a sharp crest: a knife edge has two faces nearly facing apart but at
    an angle, so the far corner of one is well off the other's plane. A fold
    is within half a degree of exactly opposite AND that corner is within a
    micron of the plane."""
    if not len(mesh.faces):
        return np.zeros((0, 2), np.int64)
    adj = mesh.face_adjacency
    nrm = mesh.face_normals
    cand = np.flatnonzero((nrm[adj[:, 0]] * nrm[adj[:, 1]]).sum(1) < -0.99996)
    if not len(cand):
        return np.zeros((0, 2), np.int64)
    other = mesh.face_adjacency_unshared[cand][:, 1]
    off = np.abs(((mesh.vertices[other] - mesh.triangles[adj[cand, 0]][:, 0])
                  * nrm[adj[cand, 0]]).sum(1))
    return adj[cand[off < 1e-3]]


def _check_integrity(r: Report, raw: trimesh.Trimesh, prefix: str = "",
                     expect: int | None = None) -> trimesh.Trimesh:
    """Run the closed-surface/winding/bodies checks on one mesh into ``r``,
    each check name prefixed (e.g. "switch_case_body: closed surface") when
    this is one object among several. Returns the cleaned mesh (degenerate
    triangles dropped) for the caller to measure further."""
    p = f"{prefix}: " if prefix else ""

    # Zero-area triangles are a routine artefact of CSG exporters and every
    # slicer discards them. They are dropped before integrity is judged,
    # because they make an otherwise-closed surface register as non-manifold.
    mesh, degenerate = clean_mesh(raw)

    # An edge used by one face is a hole; by more than two, a non-manifold
    # junction. They are different defects with different consequences, so they
    # are reported separately rather than as one "not watertight".
    uniq, counts = np.unique(mesh.edges_sorted, axis=0, return_counts=True)
    open_edges = int((counts == 1).sum())
    nonmanifold = int((counts > 2).sum())

    watertight = bool(mesh.is_watertight)
    key = f"{prefix}_" if prefix else ""
    r.metrics[f"{key}watertight"] = watertight
    r.metrics[f"{key}winding_consistent"] = bool(mesh.is_winding_consistent)
    r.metrics[f"{key}faces"] = int(len(mesh.faces))
    r.metrics[f"{key}degenerate_faces"] = degenerate
    r.metrics[f"{key}open_edges"] = open_edges
    r.metrics[f"{key}nonmanifold_edges"] = nonmanifold
    r.metrics[f"{key}bodies"] = int(mesh.body_count)

    note = f" ({degenerate} degenerate triangles ignored)" if degenerate else ""
    if open_edges:
        # Say WHERE the hole is, not just that there is one. The count alone
        # sends you looking at whichever feature you just changed, which is not
        # reliably the culprit: on upper_stretcher a "6 boundary edges" FAIL was
        # chased through two rebuilds of the fill geometry when the fault was in
        # the envelope clip, and the coordinates would have named it at once.
        hole = mesh.vertices[np.unique(uniq[counts == 1])]
        lo, hi = hole.min(axis=0), hole.max(axis=0)
        where = (
            f"; around x[{lo[0]:.3f},{hi[0]:.3f}] y[{lo[1]:.3f},{hi[1]:.3f}] "
            f"z[{lo[2]:.3f},{hi[2]:.3f}]"
        )
        r.metrics[f"{key}open_edge_bounds"] = [lo.tolist(), hi.tolist()]
        r.check(
            f"{p}closed surface", FAIL,
            f"{open_edges} boundary edges — the surface is open, so the slicer must "
            f"guess what is solid and may produce hollow or inverted regions"
            f"{where}{note}",
        )
    elif nonmanifold:
        r.check(
            f"{p}closed surface", WARN,
            f"closed, but {nonmanifold} edges are shared by more than two faces — "
            f"slicers normally repair this, though it signals overlapping geometry{note}",
        )
    else:
        r.check(f"{p}closed surface", PASS, f"closed manifold solid{note}")

    if not mesh.is_winding_consistent:
        r.check(f"{p}winding", FAIL, "face normals are inconsistent; inside/outside is ambiguous")

    # A fold passes everything above: watertight, consistently wound, one
    # body. The slice outline still crosses itself wherever it runs through
    # one, and the slicer's repair of that can fill a region in.
    # crucifix_double shipped 1,893 of them and Bambu Studio filled an open
    # lobe of its foot from 1 mm up. Reported only when found, like winding.
    #
    # Only a fold a slicing plane can cross. One lying flat in a horizontal
    # face -- a needle sliver turned over in a cap, where many holes and
    # near-collinear edges meet -- is parallel to every slicing plane, so no
    # layer outline runs through it and there is nothing to fill in. Those
    # are counted (flat_folds), not failed: the Klbkch bookmark's colour caps
    # carried 4-6 of them, the Erin bookmark 4 in its bed and top faces.
    folds = fold_pairs(mesh)
    if len(folds):
        flat = np.abs(mesh.face_normals[folds[:, 0], 2]) > 0.9999
        r.metrics[f"{key}flat_folds"] = int(flat.sum())
        folds = folds[~flat]
    r.metrics[f"{key}folds"] = int(len(folds))
    if len(folds):
        at = mesh.triangles_center[folds.ravel()]
        lo, hi = at.min(axis=0), at.max(axis=0)
        r.metrics[f"{key}fold_bounds"] = [lo.tolist(), hi.tolist()]
        r.check(
            f"{p}folded surface", FAIL,
            f"{len(folds)} places where the surface doubles back on itself (two faces in "
            f"one plane facing opposite ways) — the slicer may fill a region in; around "
            f"x[{lo[0]:.3f},{hi[0]:.3f}] y[{lo[1]:.3f},{hi[1]:.3f}] z[{lo[2]:.3f},{hi[2]:.3f}]",
        )

    bodies = int(mesh.body_count)
    if expect is not None:
        # Declared in spec.json. A part that is meant to be several solids
        # (switch_case_logo's 17 glyphs, D13_case's crate) used to be a
        # permanent WARN that a person re-adjudicated every build, and a
        # boolean that broke 4 -> 5 would have looked exactly the same.
        # Declared, the right count is a PASS and any change is a FAIL.
        want = int(expect)
        r.check(f"{p}bodies", PASS if bodies == want else FAIL,
                f"{bodies} bodies, as declared" if bodies == want else
                f"{bodies} bodies, spec.json declares {want} — a boolean has "
                "split or merged something")
    elif bodies == 1:
        r.check(f"{p}bodies", PASS, "single connected body")
    else:
        r.check(
            f"{p}bodies", WARN,
            f"{bodies} disconnected bodies — intentional for a multi-part "
            "plate, a modelling error otherwise; declare \"bodies\" in "
            "spec.json to make the count a check",
        )

    return mesh


def _inspect_multi(stl: Path, scene, spec: dict | None = None,
                   nozzle: float = NOZZLE, supports: bool = False) -> Report:
    """Multi-object part (see ``inspect``'s docstring): integrity per object,
    size/bed/spec on the union — a slicer plates the objects together, so
    that is the geometry those checks care about."""
    r = Report()
    r.metrics["supports_on"] = supports
    objects = list(scene.geometry.items())
    r.metrics["objects"] = [name for name, _ in objects]

    expect = spec.get("bodies") if spec else None
    if expect is not None and not isinstance(expect, dict):
        r.check("bodies", WARN,
                "spec.json declares one bodies count for a multi-object part — "
                'declare it per object: {"bodies": {"crate": 4, "cover_insert": 1}}')
        expect = None
    for obj_name, mesh in objects:
        _check_integrity(r, mesh, prefix=obj_name,
                         expect=(expect or {}).get(obj_name))

    solids = _printed_solids(stl, objects)
    combined = trimesh.util.concatenate(solids)
    # Kept for checks that must ask each solid on its own (see _check_points).
    combined.metadata["printcad_objects"] = solids
    _inspect_size_material_orientation(r, combined, spec, watertight=all(
        r.metrics[f"{name}_watertight"] for name, _ in objects
    ), nozzle=nozzle)
    return r


def _printed_solids(path: Path, objects: list) -> list:
    """The solids the slicer prints: each object that is several PARTS -- a
    colours split, an `assemble` inlay -- merged into one, and every other
    object as it is.

    Measured part by part, an inlay is shells face to face: every colour
    boundary sections into two coincident rings, and trimesh's ring nesting is
    quadratic in rings. WanderingInn-bookmark-klbkch's eleven parts made 17
    sections take 405 of a 419 s check, and its 0.44 mm colour layers read as
    thin walls though they print fused to the base above them. Merged the way
    Studio prints them, the sections are the printed outline.

    A group is read from the 3MF itself (an <object> made of <components>),
    so this follows whatever the build wrote. A merge that does not come out
    closed falls back to the parts unmerged, which is what this measured
    before.
    """
    by_name = dict(objects)
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("3D/3dmodel.model").decode("utf-8", "replace")
    except (KeyError, OSError, zipfile.BadZipFile):
        return list(by_name.values())
    names = {oid: nm for oid, nm in re.findall(r'<object id="(\d+)" name="([^"]*)"', xml)}
    merged, used = [], set()
    for oid, body in re.findall(r'<object id="(\d+)"[^>]*>\s*<components>(.*?)</components>',
                                xml, re.S):
        members = [names.get(c) for c in re.findall(r'objectid="(\d+)"', body)]
        parts = [by_name[m] for m in members if m in by_name]
        if len(parts) < 2 or len(parts) != len(members):
            continue
        try:
            solid = trimesh.boolean.union(parts, engine="manifold")
        except Exception:
            continue
        if solid.is_watertight and abs(solid.volume - sum(p.volume for p in parts)) \
                <= 1e-3 * max(1.0, solid.volume):
            merged.append(solid)
            used.update(members)
    return merged + [m for n, m in objects if n not in used]


def nozzle_of(threemf: Path) -> float:
    """The nozzle a 3MF's own settings print with; NOZZLE if it carries none."""
    try:
        with zipfile.ZipFile(threemf) as z:
            cfg = json.loads(z.read("Metadata/project_settings.config"))
        d = cfg.get("nozzle_diameter")
        return float(d[0] if isinstance(d, list) else d)
    except (KeyError, OSError, ValueError, TypeError, IndexError, zipfile.BadZipFile):
        return NOZZLE


def supports_on(threemf: Path) -> bool:
    """Whether a 3MF's own settings turn supports on; False if it carries none."""
    try:
        with zipfile.ZipFile(threemf) as z:
            cfg = json.loads(z.read("Metadata/project_settings.config"))
        v = cfg.get("enable_support")
        return str(v[0] if isinstance(v, list) else v) == "1"
    except (KeyError, OSError, ValueError, TypeError, IndexError, zipfile.BadZipFile):
        return False


def inspect(stl: Path, spec: dict | None = None, nozzle: float | None = None) -> Report:
    """Measure a part. ``stl`` may be a single mesh (.stl) or a multi-object
    file (.3mf) — a part like parts/switch_case, where a boolean union across
    all the geometry would misrepresent it (see NOTES.md there). A multi-object
    file is measured as the union of all its objects for size/bed/spec checks
    (a slicer treats them as one plate item), but integrity — watertightness,
    wall thickness, overhangs — is checked per object, because those are
    properties of each individual solid, not of the assembly as a whole.

    The wall, gap and fit limits scale with ``nozzle``: by default the one
    the file's own settings name, so a 0.2 part is held to 0.4 mm walls and
    0.25 mm gaps, not to the 0.4 nozzle's 0.8 and 0.45."""
    # Load ONCE, and take the geometry as modelled. A 3MF's <item transform>
    # carries the plate offset print_profile writes (+128, +128); loading with
    # force="mesh" applied it, so a single-object part was measured in PLATE
    # coordinates while a multi-object part (raw scene.geometry) was measured
    # in MODEL coordinates. That is why contacts/slots grew `origin` and bbox
    # arithmetic, and how jot_gauge came to fail its own contacts check. A spec
    # is written in the part's coordinates, so that is what is measured.
    if nozzle is None:
        nozzle = nozzle_of(stl) if Path(stl).suffix == ".3mf" else NOZZLE
    supports = Path(stl).suffix == ".3mf" and supports_on(stl)
    loaded = trimesh.load(str(stl))
    if isinstance(loaded, trimesh.Scene):
        geoms = dict(loaded.geometry)
        if len(geoms) > 1:
            r = _inspect_multi(stl, loaded, spec, nozzle, supports)
            r.metrics["nozzle_mm"] = nozzle
            return r
        raw = next(iter(geoms.values()))
    else:
        raw = loaded

    r = Report()
    r.metrics["nozzle_mm"] = nozzle
    r.metrics["supports_on"] = supports

    # ---- integrity -------------------------------------------------------
    expect = spec.get("bodies") if spec else None
    if isinstance(expect, dict):
        r.check("bodies", WARN, "spec.json declares bodies per object, but this "
                                "is a single-object part — declare one number")
        expect = None
    mesh = _check_integrity(r, raw, expect=expect)
    watertight = bool(r.metrics["watertight"])

    _inspect_size_material_orientation(r, mesh, spec, watertight=watertight, nozzle=nozzle)
    return r


def _inspect_size_material_orientation(
    r: Report, mesh: trimesh.Trimesh, spec: dict | None, *, watertight: bool,
    nozzle: float = NOZZLE,
) -> None:
    """Size, material, bed/overhang, wall thickness, stability and spec
    checks — everything that is about the geometry as a whole, as opposed to
    ``_check_integrity``'s per-solid closed/manifold/bodies checks.

    On a multi-object part ``mesh`` is the objects concatenated, not merged;
    the thickness sampler only counts a ray that exits through the same solid
    it entered, so a gap to a neighbouring object is not read as a wall.
    """
    volume = float(mesh.volume) if watertight else float("nan")

    # ---- size ------------------------------------------------------------
    lo, hi = mesh.bounds
    dims = hi - lo
    r.metrics["bbox_mm"] = [round(float(d), 3) for d in dims]
    r.metrics["bbox_min"] = [round(float(v), 3) for v in lo]
    r.metrics["bbox_max"] = [round(float(v), 3) for v in hi]

    fits = (
        dims[0] <= BED_X - 2 * BED_MARGIN
        and dims[1] <= BED_Y - 2 * BED_MARGIN
        and dims[2] <= BED_Z
    )
    dim_str = " x ".join(f"{d:.2f}" for d in dims) + " mm"
    if fits:
        r.check("build volume", PASS, f"{dim_str} fits {BED_X:.0f}x{BED_Y:.0f}x{BED_Z:.0f}")
    else:
        r.check("build volume", FAIL, f"{dim_str} exceeds the {BED_X:.0f}x{BED_Y:.0f}x{BED_Z:.0f} plate")

    # ---- material --------------------------------------------------------
    if watertight and volume > 0:
        cm3 = volume / 1000.0
        grams = cm3 * DENSITY
        # Solid-volume equivalent length; real usage is lower at <100% infill.
        metres = (volume / (math.pi * (FILAMENT_DIA / 2) ** 2)) / 1000.0
        r.metrics["volume_cm3"] = round(cm3, 3)
        r.metrics["mass_g_solid"] = round(grams, 2)
        r.metrics["filament_m_solid"] = round(metres, 2)
        r.check(
            "material", PASS,
            f"{cm3:.2f} cm3 -> {grams:.1f} g / {metres:.1f} m at 100% infill "
            f"(less in practice)",
        )

    # ---- bed contact and overhangs ---------------------------------------
    normals = mesh.face_normals
    centroids = mesh.triangles_center
    areas = mesh.area_faces
    zmin = lo[2]

    on_bed = (normals[:, 2] < -0.99) & (centroids[:, 2] < zmin + 0.1)
    bed_area = float(areas[on_bed].sum())
    r.metrics["bed_contact_mm2"] = round(bed_area, 2)
    footprint = float(dims[0] * dims[1])
    if bed_area < 100:
        r.check(
            "bed adhesion", WARN,
            f"only {bed_area:.0f} mm2 touches the plate — expect it to pop off; "
            'add a flat base, or a brim with "adhesion": {"brim": 5} in print.json',
        )
    else:
        r.check("bed adhesion", PASS, f"{bed_area:.0f} mm2 flat on the plate")

    # A face's angle from the bed is acos(-nz): a vertical wall has nz = 0, a
    # downward-facing horizontal bridge nz = -1. Support is needed below 45deg.
    # The tolerance keeps a deliberate 45deg chamfer — the gridfinity base
    # profile, among others — from being flagged by floating-point noise.
    cos_limit = math.cos(math.radians(OVERHANG_LIMIT_DEG - OVERHANG_TOLERANCE_DEG))
    overhang = (normals[:, 2] < -cos_limit) & ~on_bed
    over_area = float(areas[overhang].sum())
    total_area = float(areas.sum())
    r.metrics["overhang_mm2"] = round(over_area, 2)
    r.metrics["overhang_fraction"] = round(over_area / total_area, 4) if total_area else 0.0

    # Split "overhang" into bridge (near-flat, self-supporting over a short
    # span — a tray floor sitting a few mm above another surface, same
    # category as the gridfinity base's own bridge slab) vs wall (genuinely
    # steep, the case that actually needs support or a reorient). A single
    # combined percentage was found to hide this distinction entirely on
    # parts/switch_case: 14.9% "overhang" was 97.7% flat underside directly
    # above the gridfinity base, not a real support risk — reading only the
    # summary number would have gotten the support question wrong.
    angle_from_horizontal = np.degrees(np.arccos(np.clip(-normals[overhang, 2], -1, 1)))
    is_bridge = angle_from_horizontal <= BRIDGE_LIMIT_DEG
    bridge_area = float(areas[overhang][is_bridge].sum())
    wall_area = over_area - bridge_area
    r.metrics["overhang_bridge_mm2"] = round(bridge_area, 2)
    r.metrics["overhang_wall_mm2"] = round(wall_area, 2)

    if over_area < 1.0:
        r.check("overhangs", PASS, f"nothing steeper than {OVERHANG_LIMIT_DEG:.0f} deg")
    elif wall_area < 1.0:
        pct = 100 * over_area / total_area
        r.check(
            "overhangs", WARN,
            f"{over_area:.0f} mm2 ({pct:.1f}% of the surface) overhangs past "
            f"{OVERHANG_LIMIT_DEG:.0f} deg, but all of it is within "
            f"{BRIDGE_LIMIT_DEG:.0f} deg of flat — a bridge (like a floor over a "
            f"base a few mm below), not a wall; whether it prints unsupported is "
            f"its span, which the bridges check measures — not this area",
        )
    else:
        pct = 100 * over_area / total_area
        wall_pct = 100 * wall_area / over_area
        r.check(
            "overhangs", WARN,
            f"{over_area:.0f} mm2 ({pct:.1f}% of the surface) overhangs past "
            f"{OVERHANG_LIMIT_DEG:.0f} deg — {wall_area:.0f} mm2 ({wall_pct:.0f}% "
            f"of that) is a genuine steep wall, not a flat bridge; needs support "
            f"or a reorient. ({bridge_area:.0f} mm2 of the total is near-flat "
            f"bridging; the bridges check gives its span.)",
        )
    _check_bridges(r, mesh, spec, nozzle)

    # ---- wall thickness, and its complement: gaps the nozzle closes -------
    _check_thickness(r, mesh, spec, nozzle)
    _check_narrow_openings(r, mesh, spec, nozzle)

    # ---- material around a through-hole; a lip just above the bed ---------
    _check_hole_margins(r, mesh)
    _check_bed_skirt(r, mesh)

    # ---- stability -------------------------------------------------------
    if footprint > 0:
        base = max(min(dims[0], dims[1]), 1e-6)
        ratio = float(dims[2] / base)
        r.metrics["height_to_base_ratio"] = round(ratio, 2)
        if ratio > 4:
            r.check(
                "stability", WARN,
                f"{ratio:.1f}:1 tall and narrow — likely to be knocked over by the "
                "toolhead partway up",
            )

    # ---- orientation ------------------------------------------------------
    # "Would this print better upside down?" A part modelled the way it is USED
    # is not always a part oriented the way it should PRINT. On parts/micro_gauge
    # a funnel was modelled seat-down, which left the entire outer wall leaning
    # outward as it rose: 1230 mm2 of bed contact and 35% overhang. Flipped, the
    # same shape had 17743 mm2 and no overhang at all. Both numbers were in the
    # report both times and neither one failed, so the part read as fine.
    _check_orientation(r, mesh)

    # ---- declared fits ---------------------------------------------------
    # "Will the thing this part is built for actually go in?" A pocket sized to
    # where an object comes to REST can be far too small to let it ENTER: on
    # parts/micro_tray a recess was tapered to match a microscope's chamfer
    # measured at its base, giving a 127.3 mm opening for a body 134.4 mm at its
    # widest. Every other check passed and the part printed perfectly; the
    # microscope could not be lowered into it. This measures the narrowest
    # cross-section of a named pocket over its full depth and compares it to the
    # object's stated maximum, which is the question that failure needed asked.
    if spec and spec.get("fits"):
        for name, want in spec["fits"].items():
            _check_fit(r, mesh, name, want, nozzle)

    # `fits` asks whether the object can get in; `retains` asks whether it then
    # stays put. A jot_holder wheel dish passed every check while being far too
    # shallow to hold the wheel it was cut for.
    if spec and spec.get("retains"):
        for name, want in spec["retains"].items():
            _check_retention(r, mesh, name, want)

    # `fits`/`retains` measure DOWN into a pocket. `slots` measures ACROSS the
    # part, for a repeated channel whose width is the whole point of it — the
    # ws2812_jig case where a valid, watertight, spec-passing mesh carried
    # slots 2.5x narrower than designed.
    if spec and spec.get("slots"):
        for name, want in spec["slots"].items():
            _check_slots(r, mesh, name, want)

    # Several support points must share a plane or the object rocks.
    if spec and spec.get("contacts"):
        _check_contacts(r, mesh, spec["contacts"])

    # Named points that must be solid or void: the scratchpad containment
    # assertions every part used to re-derive by hand (ws2812_jig had 17 in a
    # verify.py nothing ran), as spec.
    if spec and spec.get("points"):
        _check_points(r, mesh, spec["points"])

    # "Does the part have the feature it exists for": how many openings a
    # section shows at a height, and how big. ws2812_gauge shipped with zero
    # slots and every check green; micro_gauge shipped a 0.1 mm membrane
    # across its funnel mouth. Both are one ring-count away from a FAIL.
    if spec and spec.get("openings"):
        for name, want in spec["openings"].items():
            _check_openings(r, mesh, name, want)

    # A part whose spec.json declares NOTHING can never fail on size or on
    # any feature. Nudge -- only when nothing at all is declared, since a
    # gauge that declares fits/retains and no dimensions has chosen what it
    # cares about.
    if not spec or not any(spec.get(k) is not None for k in
                           ("x", "y", "z", "fits", "retains", "slots", "contacts",
                            "points", "openings", "bodies", "min_wall", "min_gap",
                            "max_bridge")):
        r.check("spec", WARN,
                "spec.json declares nothing — this part cannot fail on size or on "
                "any feature; declare x/y/z at least (./cad new writes them)")

    # ---- declared spec ---------------------------------------------------
    if spec:
        for axis, want in zip("xyz", (spec.get("x"), spec.get("y"), spec.get("z"))):
            if want is None:
                continue
            got = dims["xyz".index(axis)]
            tol = spec.get("tolerance", 0.2)
            ok = abs(got - want) <= tol
            r.check(
                f"spec {axis}",
                PASS if ok else FAIL,
                f"{got:.2f} mm, wanted {want} +/- {tol}",
            )


def _bed_and_overhang(mesh) -> tuple[float, float]:
    """(bed contact mm2, steep-wall overhang mm2) for a mesh as it sits."""
    n, c, a = mesh.face_normals, mesh.triangles_center, mesh.area_faces
    zmin = mesh.bounds[0][2]
    bed = float(a[(n[:, 2] < -0.99) & (c[:, 2] < zmin + 0.1)].sum())
    down = n[:, 2] < 0
    ang = np.degrees(np.arcsin(np.clip(-n[:, 2], -1.0, 1.0)))
    steep = down & (ang > (90 - OVERHANG_LIMIT_DEG)) & (ang < 90 - BRIDGE_LIMIT_DEG)
    return bed, float(a[steep].sum())


def _check_orientation(r: Report, mesh) -> None:
    """Flag a part that would print materially better upside down."""
    now_bed, now_over = _bed_and_overhang(mesh)
    flipped = mesh.copy()
    flipped.apply_transform(trimesh.transformations.rotation_matrix(
        np.pi, [1, 0, 0], mesh.bounds.mean(axis=0)))
    up_bed, up_over = _bed_and_overhang(flipped)

    r.metrics["flipped_bed_contact_mm2"] = round(up_bed, 2)
    r.metrics["flipped_overhang_wall_mm2"] = round(up_over, 2)

    # Only worth saying when flipping is better on BOTH counts - or at least
    # not materially worse on either. A part with a big flat base and a hollow
    # top (a tray, a bin) always shows less overhang upside down, because the
    # overhang is its own interior floor; flipping it would stand it on its rim.
    # Requiring bed contact to hold up too is what separates "should be flipped"
    # from "is a tray".
    keeps_bed = up_bed >= now_bed * 0.9
    better_bed = up_bed > max(now_bed * 3.0, now_bed + 2000)
    better_over = now_over > 200 and up_over < now_over * 0.25
    if better_bed or (better_over and keeps_bed):
        r.check(
            "orientation", WARN,
            f"upside down this prints better: bed contact {now_bed:.0f} -> "
            f"{up_bed:.0f} mm2, steep overhang {now_over:.0f} -> {up_over:.0f} mm2. "
            "Model it in the orientation it prints, not the one it is used in",
        )
    else:
        r.check("orientation", PASS, "as modelled is the better way up")


# ---- bridges: the SPAN of a flat ceiling, not its area ----------------------
#
# overhang_bridge_mm2 is an area, and it was read as "fine" on spirit_box: a
# 35.5 mm micro:bit-seat ceiling with 265 grille holes through it, and
# 27.6 mm battery-pocket roofs, reported as bridges the P2S handles. These
# limits are the ones memory and NOTES record for PLA on the P2S (Bambu's
# community guide: 12-25 mm keeps appearance; ~10-15 mm is the practical
# figure): design to 15, 15-25 only where sag is hidden, never past 25.
BRIDGE_SPAN_DESIGN = 15.0
BRIDGE_SPAN_LIMIT = 25.0
# A flat shelf held on one side only has nothing to anchor its far end; the
# bead droops and curls from the first loop. A few mm is a lip; past this it
# wants a 45 deg chamfer under it or support.
CANTILEVER_REACH = 3.0
BRIDGE_MIN_AREA = 1.0        # mm2; a region smaller than this cannot matter
BRIDGE_FIRST_LAYER = 0.25    # a flat underside this close to the bed is the first layer
BRIDGE_MAX_REGIONS = 300     # largest first; the rest are said to be unmeasured
BRIDGE_POINTS = 4000         # grid points per region, before refining


def _segment_distances(P: np.ndarray, A: np.ndarray, B: np.ndarray) -> np.ndarray:
    """Each 2-D point's distance to the nearest of the segments A[k]->B[k]."""
    E = B - A
    ee = (E * E).sum(axis=1)
    ee = np.where(ee > 0, ee, 1.0)
    out = np.empty(len(P))
    step = max(1, 400_000 // max(1, len(A)))
    for i in range(0, len(P), step):
        Q = P[i:i + step, None, :]
        t = np.clip(((Q - A[None]) * E[None]).sum(axis=-1) / ee[None], 0.0, 1.0)
        D = Q - (A[None] + t[..., None] * E[None])
        out[i:i + step] = np.sqrt((D * D).sum(axis=-1).min(axis=1))
    return out


def _inside_below(mesh: trimesh.Trimesh, pts: np.ndarray) -> np.ndarray:
    """Inside material, by a winding count down a ray straight to the bed.

    Faces looking down are exits, faces looking up are entries; a point in
    material has more exits below it than entries. Unlike crossing parity
    this survives two shells overlapping (lego_vacuum's drum and cradle are
    two bodies), and it never crosses the plane just above the point, so a
    coincident pair there cannot miscount."""
    if not len(pts):
        return np.zeros(0, dtype=bool)
    down = np.tile([0.0, 0.0, -1.0], (len(pts), 1))
    _, ray, tri = mesh.ray.intersects_location(pts, down, multiple_hits=True)
    sign = np.where(mesh.face_normals[tri, 2] < 0, 1, -1)
    return np.bincount(ray, weights=sign, minlength=len(pts)) > 0


def _bridge_regions(mesh: trimesh.Trimesh) -> tuple[list[dict], int]:
    """Every flat down-facing region in the air, with its span or its reach.

    After earthtojake/text-to-cad (MIT, cad/trimesh/_printing.py): a region of
    triangles within BRIDGE_LIMIT_DEG of flat, facing down, is HELD along an
    edge where the surface carries on downward beyond it -- a wall, a chamfer,
    the next facet of an arch. An edge with air beyond and below it (a grille
    hole's wall rising from the ceiling, a shelf's free end) holds nothing.
    The farthest any point of the region lies from a holding edge is
    its reach; when that point lies among the holding edges (within their
    hull, seen from above) it is a BRIDGE of twice that span, else a
    CANTILEVER of that reach. Distances are straight lines in XY, so an
    L-shaped ceiling can read a little short across its notch.

    A region resting face to face on another body (an inlay, a stacked
    object) is not in the air and is skipped: the point just beneath it is
    inside material. Returns (items, regions not measured).
    """
    import shapely
    from shapely.geometry import MultiPoint, Point

    normals, centers, areas = mesh.face_normals, mesh.triangles_center, mesh.area_faces
    V, F = np.asarray(mesh.vertices), np.asarray(mesh.faces)
    zmin = float(mesh.bounds[0][2])
    flat = ((normals[:, 2] < -math.cos(math.radians(BRIDGE_LIMIT_DEG)))
            & (centers[:, 2] > zmin + BRIDGE_FIRST_LAYER))
    if not flat.any():
        return [], 0
    adj = mesh.face_adjacency
    adj_key = np.sort(mesh.face_adjacency_edges, axis=1).astype(np.int64)
    adj_key = adj_key[:, 0] * len(V) + adj_key[:, 1]
    by_key = np.argsort(adj_key)
    adj_key = adj_key[by_key]
    inner = flat[adj[:, 0]] & flat[adj[:, 1]]
    comps = trimesh.graph.connected_components(adj[inner], nodes=np.flatnonzero(flat),
                                               min_len=1)
    comps = [c for c in comps if float(areas[c].sum()) >= BRIDGE_MIN_AREA]
    comps.sort(key=lambda c: -float(areas[c].sum()))
    skipped = max(0, len(comps) - BRIDGE_MAX_REGIONS)
    comps = comps[:BRIDGE_MAX_REGIONS]
    items = []
    for faces in comps:
        area = float(areas[faces].sum())
        # resting on something: the point just under it is inside material
        probe = centers[faces][:: max(1, len(faces) // 32)] - [0.0, 0.0, 0.02]
        if _inside_below(mesh, probe).mean() > 0.5:
            continue

        # Its outline, from its own triangles (an edge used once among them).
        # An edge holds when the triangle across it descends -- a wall, a
        # chamfer, or the next facet of an arch: lego_vacuum's 50 mm intake
        # bore has a crown 9.9 mm wide held by facets at 10 deg, and every
        # layer of a crown stands on the one below. It also holds when there is
        # material just outside the edge and just below it: a T-junction leaves
        # the triangle across it missing or wrong (ws2812_jig's corners, held
        # by a rounded wall whose vertices are not the deck's, read as islands).
        f = F[faces]
        e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
        third = np.concatenate([f[:, 2], f[:, 0], f[:, 1]])
        key = np.sort(e, axis=1)
        _, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
        once = cnt[inv.ravel()] == 1
        e, third, key = e[once], third[once], key[once]
        k64 = key[:, 0].astype(np.int64) * len(V) + key[:, 1]
        at = np.clip(np.searchsorted(adj_key, k64), 0, max(0, len(adj_key) - 1))
        found = (adj_key[at] == k64) if len(adj_key) else np.zeros(len(k64), dtype=bool)
        pair = adj[by_key[at]] if len(adj_key) else np.zeros((len(k64), 2), dtype=int)
        across = np.where(np.isin(pair[:, 0], faces), pair[:, 1], pair[:, 0])
        a3, b3, c3 = V[e[:, 0]], V[e[:, 1]], V[third]
        mid = (a3 + b3) / 2
        along = (b3 - a3)[:, :2]
        out = np.column_stack([-along[:, 1], along[:, 0]])
        out /= np.maximum(np.linalg.norm(out, axis=1), 1e-12)[:, None]
        out[(out * (c3[:, :2] - mid[:, :2])).sum(axis=1) > 0] *= -1
        descends = found & (centers[across, 2] < mid[:, 2] - 0.01)
        probe = np.column_stack([mid[:, :2] + 0.1 * out, mid[:, 2] - 0.01])   # 0.1 out, 0.01 down: any slope past ~6 deg
        holds = descends | _inside_below(mesh, probe)

        tri = V[F[faces]][:, :, :2]
        region = shapely.union_all(shapely.polygons(tri)).buffer(0)
        minx, miny, maxx, maxy = region.bounds
        pitch = max(0.05, math.sqrt(max(area, 1e-9) / BRIDGE_POINTS))
        gx, gy = np.meshgrid(np.arange(minx + pitch / 2, maxx, pitch),
                             np.arange(miny + pitch / 2, maxy, pitch))
        gx, gy = gx.ravel(), gy.ravel()
        keep = shapely.contains_xy(region, gx, gy)
        pts = np.vstack([np.column_stack([gx[keep], gy[keep]]), centers[faces][:, :2]])

        seg = np.stack([a3[holds, :2], b3[holds, :2]], axis=1)
        z = float(np.average(centers[faces][:, 2], weights=areas[faces]))
        if not len(seg):
            # its width: twice the farthest any point lies inside its own outline.
            # A sliver under a bead wide (ws2812_jig's 0.1 mm step at the deck
            # edge) is part of a perimeter, not an island in the air.
            inside = shapely.distance(region.boundary, shapely.points(pts))
            far = pts[int(inside.argmax())]
            items.append({"kind": "unsupported", "span_mm": round(float(max(maxx - minx, maxy - miny)), 2),
                          "reach_mm": None, "width_mm": round(2 * float(inside.max()), 2),
                          "area_mm2": round(area, 1),
                          "xyz": [round(float(far[0]), 2), round(float(far[1]), 2), round(z, 2)]})
            continue
        A, B = seg[:, 0], seg[:, 1]
        d = _segment_distances(pts, A, B)
        best, reach = pts[int(d.argmax())], float(d.max())
        # refine round the farthest point: a 7x7 grid, shrunk while it stops improving
        scale = pitch
        for _ in range(12):
            g = np.linspace(-scale, scale, 7)
            lx, ly = np.meshgrid(best[0] + g, best[1] + g)
            lx, ly = lx.ravel(), ly.ravel()
            ok = shapely.contains_xy(region, lx, ly)
            if ok.any():
                local = np.column_stack([lx[ok], ly[ok]])
                dl = _segment_distances(local, A, B)
                if dl.max() > reach + 1e-9:
                    best, reach = local[int(dl.argmax())], float(dl.max())
                    continue
            scale /= 3.0
        hull = MultiPoint(np.vstack([A, B])).convex_hull
        held = hull.buffer(1e-6).contains(Point(best))
        items.append({"kind": "bridge" if held else "cantilever",
                      "span_mm": round(2 * reach if held else reach, 2),
                      "reach_mm": round(reach, 2), "area_mm2": round(area, 1),
                      "xyz": [round(float(best[0]), 2), round(float(best[1]), 2), round(z, 2)]})
    items.sort(key=lambda i: -i["span_mm"])
    return items, skipped


def _check_bridges(r: Report, mesh: trimesh.Trimesh, spec: dict | None,
                   nozzle: float = NOZZLE) -> None:
    """WARN on a bridge past 15 mm or a flat cantilever past 3 mm, and say
    where. `max_bridge` in spec.json makes a span over it a FAIL."""
    declared = bool(spec) and spec.get("max_bridge") is not None
    limit = float(spec["max_bridge"]) if declared else None
    r.metrics["bridge_span_max_mm"] = None
    r.metrics["cantilever_reach_max_mm"] = None
    # Studio drops every OBJECT to the plate on its own, so a multi-object
    # part is measured solid by solid, each on its own bed: measured as the
    # assembly, D13_case's cover insert read as 6529 mm2 of underside in
    # mid-air. An object made of parts is one solid here (_printed_solids).
    solids = mesh.metadata.get("printcad_objects") or [mesh]
    try:
        items, skipped = [], 0
        for solid in solids:
            got, missed = _bridge_regions(solid)
            items += got
            skipped += missed
        items.sort(key=lambda i: -i["span_mm"])
    except Exception as e:
        _not_checked(r, "bridges", f"the span measurement failed ({type(e).__name__}: {e})",
                     "max_bridge" if declared else None)
        return
    # under a bead's width is a fillet's last row, not something that droops
    items = [i for i in items
             if (i["width_mm"] if i["kind"] == "unsupported" else i["reach_mm"]) >= nozzle]
    bridges = [i for i in items if i["kind"] == "bridge"]
    cants = [i for i in items if i["kind"] == "cantilever"]
    loose = [i for i in items if i["kind"] == "unsupported"]
    r.metrics["bridges"] = items[:8]
    if bridges:
        r.metrics["bridge_span_max_mm"] = bridges[0]["span_mm"]
    if cants:
        r.metrics["cantilever_reach_max_mm"] = max(i["reach_mm"] for i in cants)
    if skipped:
        r.metrics["bridge_regions_not_measured"] = skipped

    def at(i):
        x, y, z = i["xyz"]
        return f"({x:.1f}, {y:.1f}, z {z:.2f})"

    problems = []
    for b in bridges:
        s = b["span_mm"]
        if s > BRIDGE_SPAN_LIMIT:
            problems.append(f"a bridge spans {s:.1f} mm at {at(b)} — past "
                            f"{BRIDGE_SPAN_LIMIT:.0f} mm the P2S does not bridge it: reorient so "
                            f"it becomes a wall, chamfer its edges 45 deg (narrows it by twice the "
                            f"chamfer height), or rib it at <= {BRIDGE_SPAN_DESIGN:.0f} mm")
        elif s > BRIDGE_SPAN_DESIGN:
            problems.append(f"a bridge spans {s:.1f} mm at {at(b)} — "
                            f"{BRIDGE_SPAN_DESIGN:.0f}-{BRIDGE_SPAN_LIMIT:.0f} mm sags; acceptable "
                            f"only where the sag is hidden and nothing seats on it")
    for c in cants:
        if c["reach_mm"] > CANTILEVER_REACH:
            problems.append(f"a flat cantilever reaches {c['reach_mm']:.1f} mm off its wall "
                            f"at {at(c)} — one side to hang from; chamfer under it at 45 deg "
                            f"or support it")
    for u in loose:
        problems.append(f"a flat underside {u['area_mm2']:.0f} mm2 at {at(u)} has no wall "
                        f"under any edge — it prints in mid-air")
    if skipped:
        problems.append(f"{skipped} smaller flat region(s) not measured")

    over = declared and bool(bridges) and bridges[0]["span_mm"] > limit
    tail = f" (max_bridge {limit:.1f} declared)" if declared else ""
    # D13_case's 39.5 mm hinge-rod undersides and lego_vacuum's hanging tubes
    # print because their print.json turns supports on. The check cannot see
    # where the slicer puts them, so it says they are on -- first, where a
    # long list of places cannot push it out of sight.
    head = ("supports are on in this part's print settings — confirm the slicer preview "
            "puts them under these: " if r.metrics.get("supports_on") else "")
    if problems:
        shown = "; ".join(problems[:4]) + (f"; and {len(problems) - 4} more" if len(problems) > 4 else "")
        r.check("bridges", FAIL if over else WARN, head + shown + tail)
    elif over:
        r.check("bridges", FAIL, f"a bridge spans {bridges[0]['span_mm']:.1f} mm at "
                                 f"{at(bridges[0])}, over the declared {limit:.1f}")
    elif bridges:
        r.check("bridges", PASS, f"longest bridge {bridges[0]['span_mm']:.1f} mm at "
                                 f"{at(bridges[0])} (<= {BRIDGE_SPAN_DESIGN:.0f})" + tail)
    else:
        r.check("bridges", PASS, "no flat ceiling in the air" + tail)


class Ring(NamedTuple):
    """One interior ring of a horizontal section: an opening, seen at that z."""
    w: float
    h: float
    area: float
    cx: float            # centroid, model coordinates
    cy: float
    margin: float        # shortest distance from this ring to the outer boundary
    polygon: object      # shapely Polygon, in the section's 2D frame


def _polygons_full(planar) -> list:
    """planar.polygons_full, without the two ways it fails on a messy mesh.

    trimesh raises when it cannot repair one root's polygon, and leaves None
    for a root it could not close. A downloaded sculpt hits the first: the
    crucifix reference's section at z = 5.21 carries ~140 self-intersecting
    rings, and one unrecoverable root took the whole of ./cad check down with
    it — on the untouched download, not just the remix. Only when trimesh
    raises is the section rebuilt here, root by root, with shapely's
    make_valid; every other part gets exactly what trimesh returns.
    """
    try:
        return [p for p in planar.polygons_full if p is not None]
    except ValueError:
        pass
    from shapely.geometry import Polygon
    from shapely.validation import make_valid

    closed = planar.polygons_closed
    enclosure = planar.enclosure_directed
    out = []
    for root in planar.root:
        if closed[root] is None:
            continue
        holes = [np.array(closed[c].exterior.coords)[::-1]
                 for c in enclosure[root].keys() if closed[c] is not None]
        poly = Polygon(shell=closed[root].exterior, holes=holes)
        if poly.is_valid:
            out.append(poly)
            continue
        stack = [make_valid(poly)]
        while stack:
            g = stack.pop()
            if g.geom_type == "Polygon" and not g.is_empty:
                out.append(g)
            elif hasattr(g, "geoms"):
                stack.extend(g.geoms)
    return out


def _section_rings(mesh, z: float) -> list[Ring]:
    """Every interior ring of the section at height z.

    Interior rings are holes: a pocket, a bore, an engraved channel, a slot
    that is closed at that height. Shared by fits/retains (the widest ring is
    the pocket), openings (how many rings, how big), the hole-margin check
    (margin to the exterior) and `./cad probe --section`, so they all mean the
    same thing by "an opening".
    """
    section = mesh.section(plane_origin=[0.0, 0.0, float(z)], plane_normal=[0, 0, 1])
    if section is None:
        return []
    planar, to_3d = section.to_2D()
    from shapely.geometry import Polygon

    rings: list[Ring] = []
    for poly in _polygons_full(planar):
        for ring in poly.interiors:
            rp = Polygon(ring.coords)
            minx, miny, maxx, maxy = rp.bounds
            c3 = trimesh.transformations.transform_points(
                [[rp.centroid.x, rp.centroid.y, 0.0]], to_3d)[0]
            rings.append(Ring(maxx - minx, maxy - miny, float(rp.area),
                              float(c3[0]), float(c3[1]),
                              float(poly.exterior.distance(ring)), rp))
    return rings


def _pocket_profile(mesh, z_top: float, depth: float, steps: int = 24):
    """Widest interior ring at each of `steps` heights below `z_top`.

    Returns [(depth_below_top, width, height)]. The largest ring at each level
    is the pocket itself rather than an engraving or a screw hole.
    """
    out = []
    for i in range(steps + 1):
        d = depth * i / steps
        rings = _section_rings(mesh, z_top - d)
        if rings:
            best = max(rings, key=lambda ring: ring.w)
            out.append((d, best.w, best.h))
    return out


def _check_fit(r: Report, mesh, name: str, want: dict, nozzle: float = NOZZLE) -> None:
    """Assert a pocket admits an object of a stated size, at every depth."""
    obj = want.get("object")
    if not obj or len(obj) < 2:
        r.check(f"fits {name}", WARN, "no object dimensions declared")
        return
    obj_w, obj_h = float(obj[0]), float(obj[1])
    clearance = float(want.get("clearance", 0.0))
    # A pocket shaped to a TAPERED object is narrower than the object's maximum
    # at every depth below the rim, by design - checking the narrowest point
    # against the maximum would condemn a correct cradle. `taper` gives the
    # object's width at the pocket floor and the check interpolates linearly to
    # the rim. `profile` gives the object's MEASURED width at several heights
    # above its contact face, [[h, w, d], ...], and the check walks that table.
    # micro_tray v2 was a wrong guess at the shape between two numbers: "1 inch
    # chamfer" read as the flare height gave 14.7 deg where the real chamfer is
    # 32.8 deg and done by 10 mm, and the gauge let the microscope fall
    # through. Three calipered heights would have said so before the print.
    depth = float(want.get("depth", 0.0)) or (mesh.bounds[1][2] - mesh.bounds[0][2])
    z_top = mesh.bounds[1][2]
    profile = want.get("profile")
    taper = want.get("taper")
    if profile is None and taper:
        profile = [[0.0, float(taper[0]), float(taper[1])], [depth, obj_w, obj_h]]

    prof = _pocket_profile(mesh, z_top, depth)
    if not prof:
        r.check(f"fits {name}", WARN,
                "no pocket found — is the part hollow at the top?")
        return

    if profile:
        table = sorted((float(hh), float(ww), float(dd)) for hh, ww, dd in profile)
        hs, ws, ds = [t[0] for t in table], [t[1] for t in table], [t[2] for t in table]
        # A part may be modelled mouth-down for printing (see micro_gauge), so
        # do not assume the rim is the top of the mesh: the wider end of the
        # sampled profile is the rim. The object's contact face sits at the
        # pocket floor, so its height above that face at a level d below the
        # rim is depth - d.
        rim_at_top = prof[0][1] >= prof[-1][1]
        worst = None
        for d, w, h in prof:
            h_obj = (depth - d) if rim_at_top else d
            want_w = float(np.interp(h_obj, hs, ws)) + 2 * clearance
            want_h = float(np.interp(h_obj, hs, ds)) + 2 * clearance
            slack = min(w - want_w, h - want_h)
            if worst is None or slack < worst[0]:
                worst = (slack, d, w, h, want_w, want_h)
        slack, d, w, h, need_w, need_h = worst
    else:
        # The narrowest point governs: an object must pass every level going in.
        d, w, h = min(prof, key=lambda t: min(t[1] - obj_w, t[2] - obj_h))
        need_w, need_h = obj_w + 2 * clearance, obj_h + 2 * clearance
    # Two different questions. Can the object get IN at all -- the six-hour
    # print that could not accept the microscope? That is the FAIL. Is the
    # declared clearance actually there? A traced outline, a scaled offset()
    # and a sectioned mesh disagree with a caliper table by a tenth of a
    # millimetre here and there, below anything FDM holds, so a clearance
    # shortfall is a WARN carrying the number -- unless it exceeds a nozzle
    # width, when the pocket is not the one that was designed.
    eps = 0.15
    obj_w_here, obj_h_here = need_w - 2 * clearance, need_h - 2 * clearance
    obj_slack = min(w - obj_w_here, h - obj_h_here)
    clr_slack = min(w - need_w, h - need_h)
    where = (f"narrowest {w:.2f} x {h:.2f} mm at {d:.1f} mm down; "
             f"object {obj_w_here:.1f} x {obj_h_here:.1f} there"
             + (f" + {clearance} clearance/side" if clearance else ""))
    if obj_slack < -eps:
        status = FAIL
        tail = f" — SHORT by {-obj_slack:.2f} mm, the object cannot enter"
    elif clr_slack < -nozzle:
        status = FAIL
        tail = (f" — clearance short by {-clr_slack / 2:.2f} mm/side, more than a "
                "nozzle width: not the pocket that was designed")
    elif clr_slack < -eps:
        status = WARN
        tail = (f" — fits, but clearance is {clearance + clr_slack / 2:.2f} mm/side "
                f"where {clearance} was declared")
    else:
        status = PASS
        tail = f" — clears by {w - need_w:+.2f} / {h - need_h:+.2f}"
    r.check(f"fits {name}", status, where + tail)


ENGRAVING_MARKERS = ("text(", "_logo(", "_art(", "_icon(", "traced(", "_glyph(", "_label(")


def check_engraving_handedness(source: str) -> list[str]:
    """Flag lettering or traced art that is MIRRORED on its way into a cut.

    The rule, verified by containment-mapping a built part: a 2D shape
    extruded and subtracted from the TOP face reads correctly from above
    exactly as written. It reads backwards from below, so a mirror() belongs
    on an engraving only when the face it is cut into is the bed face, or the
    artwork was traced in a frame that is already mirrored.

    This lint used to demand the opposite -- a mirror() on every extrude
    inside a difference() -- generalised from jot_holder's traced wordmark.
    Obeyed on ws2812_gauge it turned the top-face labels "1.0 ... 1.9" into a
    mirrored "9.1 ...", which the top view shows in two seconds and nothing
    in report.json can. A lint that is wrong is worse than none: it gets
    followed.

    So: an engraving (text(), or a traced/_logo/_art/_icon module) reached
    through a mirror() inside a difference() gets one advisory line naming
    the exception. `// lint: mirror ok` on the statement silences it for the
    bed-face or traced-frame case. Handedness is not a property of the mesh;
    confirm it with `./cad probe <part> --map` before printing.
    """
    out = []
    lines = source.splitlines()
    depth = 0
    in_difference = False
    for n, raw in enumerate(lines, 1):
        code = raw.split("//")[0]
        if "difference" in code:
            in_difference, depth = True, 0
        if not in_difference:
            continue
        depth += code.count("{") - code.count("}")
        if "linear_extrude" in code:
            # One statement is commonly split across lines:
            #     translate(...) mirror(...)
            #         linear_extrude(...) text(...);
            # Gather the unbroken run of transform lines above it and the
            # lines below up to the terminating ';', so mirror() and text()
            # are seen wherever they sit in it.
            k = n
            while k > 1:
                prev = lines[k - 2].split("//")[0].strip()
                if not prev or prev.endswith((";", "{", "}")):
                    break
                k -= 1
            j = n
            while j < len(lines) and ";" not in lines[j - 1].split("//")[0]:
                j += 1
            stmt_lines = lines[k - 1:j]
            stmt = " ".join(s.split("//")[0] for s in stmt_lines)
            comments = " ".join(s.split("//", 1)[1] for s in stmt_lines if "//" in s)
            engraving = any(m in stmt for m in ENGRAVING_MARKERS)
            if engraving and "mirror" in stmt and "mirror ok" not in comments:
                out.append(
                    f"line {n}: mirrored engraving — a shape cut into the TOP face "
                    "reads correctly WITHOUT mirror(); mirror only if it is cut into "
                    "the bed face or the art was traced mirrored. Confirm with "
                    "./cad probe <part> --map, or mark the statement "
                    "`// lint: mirror ok`")
        if depth <= 0:
            in_difference = False
    return out


def _check_points(r: Report, mesh, want: dict) -> None:
    """Assert named points are solid or void, in the part's own coordinates.

        "points": {"LED seat open": [[30.0, 8.66, 3.6], "void"],
                   "plate under slots": [[12.0, 8.66, 2.0], "solid"]}

    CLAUDE.md's rule, made a check: verify with point containment, not
    renders, and choose points mid-material -- a point exactly on a surface
    answers unreliably. Every point is named so a FAIL says which fact broke.
    """
    names = list(want)
    try:
        pts = np.array([[float(v) for v in want[n][0]] for n in names], dtype=float)
        expect_solid = [str(want[n][1]).lower() in ("solid", "in", "inside", "material")
                        for n in names]
    except (TypeError, ValueError, IndexError, KeyError):
        r.check("points", WARN, 'points must be {"name": [[x, y, z], "solid"|"void"]}')
        return
    # On a multi-object part, ask each object: two objects that share a face
    # (spirit_box's dial, split into a grey and a black part) put a coincident
    # face pair in the merged mesh, which a containment ray counts as one hit,
    # flipping the parity. Each object is closed on its own, so this is exact.
    parts = (getattr(mesh, "metadata", None) or {}).get("printcad_objects")
    if parts:
        inside = np.zeros(len(pts), dtype=bool)
        for part in parts:
            inside |= part.contains(pts)
    else:
        inside = mesh.contains(pts)
    bad = [f"'{n}' at ({p[0]:g}, {p[1]:g}, {p[2]:g}) is {'solid' if got else 'void'}, "
           f"expected {'solid' if exp else 'void'}"
           for n, p, got, exp in zip(names, pts.tolist(), inside, expect_solid)
           if bool(got) != bool(exp)]
    r.check("points", PASS if not bad else FAIL,
            f"{len(names)} declared points as expected" if not bad
            else "; ".join(bad))


def _check_openings(r: Report, mesh, name: str, want: dict) -> None:
    """Assert the section at a height shows `count` openings, the largest at
    least `min` = [w, h] mm.

        "openings": {"LED pocket": {"z": 3.6, "count": 1, "min": [9.8, 9.5]},
                     "funnel": {"z": [0.05, 11.9], "count": 1}}

    `z` as [a, b] samples nine levels across the range -- a through-feature
    must show at every one. This is the check that replaces "render the top
    view to see if the feature is there".
    """
    zs = want.get("z")
    if zs is None:
        r.check(f"openings {name}", WARN, "no z declared")
        return
    levels = (list(np.linspace(float(zs[0]), float(zs[1]), 9))
              if isinstance(zs, (list, tuple)) else [float(zs)])
    count = int(want.get("count", 1))
    mn = want.get("min")
    eps = 0.02
    for z in levels:
        rings = _section_rings(mesh, z)
        if len(rings) != count:
            r.check(f"openings {name}", FAIL,
                    f"{len(rings)} opening(s) at z={z:.2f}, expected {count}"
                    + (" — the feature the part exists for is not there"
                       if not rings else
                       f" (sizes {[f'{q.w:.1f}x{q.h:.1f}' for q in rings]})"))
            return
        if mn and rings:
            big = max(rings, key=lambda q: q.area)
            if big.w < float(mn[0]) - eps or big.h < float(mn[1]) - eps:
                r.check(f"openings {name}", FAIL,
                        f"largest opening at z={z:.2f} is {big.w:.2f} x {big.h:.2f} mm, "
                        f"wanted at least {float(mn[0]):.2f} x {float(mn[1]):.2f}")
                return
    rings = _section_rings(mesh, levels[0])
    big = max(rings, key=lambda q: q.area) if rings else None
    r.check(f"openings {name}", PASS,
            f"{count} opening(s) at z={levels[0]:.2f}"
            + (f"..{levels[-1]:.2f}" if len(levels) > 1 else "")
            + (f", largest {big.w:.2f} x {big.h:.2f} mm" if big else ""))


def _through_holes(mesh, levels: int = 9, min_levels: int = 7) -> list[dict]:
    """Round openings that run through the part: interior rings chained
    across `levels` sections by centroid, kept when they show on at least
    `min_levels` of them. Each: dia, min_wall (shortest margin to the outer
    boundary over its levels), roundness, at, z_range."""
    zmin, zmax = float(mesh.bounds[0][2]), float(mesh.bounds[1][2])
    if zmax - zmin < 0.5:
        return []
    zs = np.linspace(zmin + 0.1, zmax - 0.1, levels)
    chains: list[dict] = []
    for z in zs:
        for ring in _section_rings(mesh, z):
            # 4*pi*A / P^2: 1.0 for a circle, 0.785 for a square, ~0.5 for a
            # 2:1 slot. Area over the circumscribed circle would pass a square.
            perim = float(ring.polygon.length)
            roundness = 4.0 * math.pi * ring.area / (perim * perim) if perim else 0.0
            dia = (ring.w + ring.h) / 2.0
            for c in chains:
                if math.hypot(c["cx"] - ring.cx, c["cy"] - ring.cy) < 1.0:
                    c["levels"].append((z, dia, ring.margin, roundness))
                    break
            else:
                chains.append({"cx": ring.cx, "cy": ring.cy,
                               "levels": [(z, dia, ring.margin, roundness)]})
    holes = []
    for c in chains:
        if len(c["levels"]) < min_levels:
            continue
        dias = sorted(l[1] for l in c["levels"])
        holes.append({
            "dia": round(dias[len(dias) // 2], 2),
            "min_wall": round(min(l[2] for l in c["levels"]), 2),
            "roundness": round(float(np.median([l[3] for l in c["levels"]])), 2),
            "at": [round(c["cx"], 2), round(c["cy"], 2)],
            "z_range": [round(c["levels"][0][0], 2), round(c["levels"][-1][0], 2)],
        })
    return holes


def _check_hole_margins(r: Report, mesh) -> None:
    """Warn when a screw-sized through-hole has less than a diameter of
    material between it and the nearest outer edge.

    The only part of this project that broke in service, upper_stretcher's
    reference, had a 5.5 mm bore 13 mm off the part's centreline: 3.25 mm of
    wall on one side against 29 mm on the other, and a countersink coring the
    bottom third of the thickness where that 3.25 mm already was. It printed
    fine and cracked through the bore. Nobody would have declared that hole in
    spec.json -- it was somebody else's design -- so this fires undeclared,
    as a WARN, on any round 2-10 mm through-hole with margin under one
    diameter. The metric is recorded for every through-hole regardless.
    """
    holes = _through_holes(mesh)
    r.metrics["holes"] = holes
    if not holes:
        return
    bad = [h for h in holes if 2.0 <= h["dia"] <= 10.0 and h["roundness"] >= 0.85
           and h["min_wall"] < h["dia"]]
    if not bad:
        thinnest = min(h["min_wall"] for h in holes)
        r.check("hole margins", PASS,
                f"{len(holes)} through-hole(s); thinnest wall to an edge {thinnest:.2f} mm")
        return
    bad.sort(key=lambda h: h["min_wall"])
    named = "; ".join(
        f"{h['dia']:.1f} mm hole at ({h['at'][0]:.1f}, {h['at'][1]:.1f}) has "
        f"{h['min_wall']:.2f} mm to the edge (z {h['z_range'][0]:.1f}-{h['z_range'][1]:.1f})"
        for h in bad[:3])
    r.check("hole margins", WARN,
            named + (f"; +{len(bad) - 3} more" if len(bad) > 3 else "")
            + " — a screw hole wants at least one diameter of wall; this is how "
              "upper_stretcher's reference cracked")


def _check_bed_skirt(r: Report, mesh) -> None:
    """Warn when the part is markedly wider 1 mm up than it is on the plate.

    micro_gauge grew a foot ring sized off the wrong profile, and the funnel
    overhung it right at the bed. Every inner-feature check said the funnel
    was correct -- it was; the outer wall was never checked -- and a side-on
    slicer preview caught in seconds what the measurements missed. Two
    sections settle it: the footprint on the plate against the footprint
    1 mm above. A 45 deg chamfer grows ~1 mm a side over that height and
    stays under the threshold; a lip or skirt does not.
    """
    zmin = float(mesh.bounds[0][2])
    if float(mesh.bounds[1][2]) - zmin < 1.5:
        return

    def area_at(z):
        sec = mesh.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1])
        if sec is None:
            return 0.0
        planar, _ = sec.to_2D()
        return float(sum(p.area for p in _polygons_full(planar)))

    on_bed, above = area_at(zmin + 0.05), area_at(zmin + 1.0)
    if on_bed <= 0:
        return
    ratio = above / on_bed
    r.metrics["skirt_ratio"] = round(ratio, 3)
    if ratio > 1.25 and above - on_bed > 200.0:
        r.check("bed skirt", WARN,
                f"footprint is {on_bed:.0f} mm2 on the plate but {above:.0f} mm2 at "
                f"z = 1 — the part widens right above the bed, an overhanging lip the "
                f"first layer cannot carry; chamfer it or reorient")


def _check_retention(r: Report, mesh, name: str, want: dict) -> None:
    """Assert a locating pocket is deep enough to actually HOLD its object.

    `fits` asks whether an object can get IN. This asks whether it stays there.
    A dish can admit a 54 mm wheel and still be so shallow the wheel lifts out
    under its own weight — dimensionally correct and useless, which is exactly
    how jot_holder's first V-less cradle shipped.

    The number that matters is how far the object must RISE to clear the
    pocket's rim. For a round object in a round dish that is the dish depth;
    stating it directly avoids inferring a profile we cannot measure.
    """
    depth = _pocket_depth(mesh, want)
    need = float(want.get("min_depth", 0.0))
    if not need:
        r.check(f"retains {name}", WARN, "no min_depth declared")
        return
    ok = depth is not None and depth >= need - 0.01
    r.check(
        f"retains {name}",
        PASS if ok else FAIL,
        (f"pocket is {depth:.2f} mm deep, object must lift that far to escape "
         f"(wanted >= {need:.2f})" if depth is not None
         else "no pocket found to retain the object")
        + ("" if ok else " — too shallow to hold it in place"),
    )


def _pocket_depth(mesh, want: dict) -> float | None:
    """Vertical drop from a pocket's rim to its floor, at the part's top."""
    z_top = mesh.bounds[1][2]
    span = float(want.get("depth", 0.0)) or (z_top - mesh.bounds[0][2])
    prof = _pocket_profile(mesh, z_top, span, steps=48)
    if not prof:
        return None
    # The floor is the deepest level that still shows an interior ring.
    return max(d for d, _w, _h in prof)


def _check_slots(r: Report, mesh, name: str, want: dict) -> None:
    """Assert a repeated slot is as WIDE as it was designed to be.

    Every other check here asks whether the mesh is sound. This asks whether it
    is the mesh that was intended — a different question, and the one that
    ws2812_jig got wrong twice while passing everything else.

    Both failures produced a watertight, single-body, spec-conforming part:

      * a V-slot's overshoot was left inside the taper, so the profile reached
        full width 5 mm ABOVE the part. The slot measured 0.64 mm at the top
        face where 1.60 mm was asked for — a 2.5x error, invisible to every
        integrity check because the geometry was perfectly valid.
      * the same slots, cut with the profile's axes transposed, landed outside
        the fin bank entirely and left it solid. Zero slots, all checks green.

    A cable that does not fit its channel is the same class of defect as an
    object that does not fit its pocket, and `fits` already guards that. This
    is `fits` for a feature measured ACROSS the part rather than down into it.

    Declared as, in spec.json:

        "slots": {"wire channel": {"count": 4, "width": 1.60,
                                   "at_z": 6.30, "along": "x", "at": 12.0,
                                   "tolerance": 0.15}}
    """
    n_want = int(want.get("count", 0))
    w_want = float(want.get("width", 0.0))
    tol = float(want.get("tolerance", 0.15))
    if not n_want or not w_want:
        r.check(f"slots {name}", WARN, "no count/width declared")
        return

    along = want.get("along", "x")
    ax_i = 0 if along == "x" else 1
    # "min" (the default) measures from the part's min corner; "model" uses
    # the part's own coordinates. See _check_contacts on origins.
    origin = (np.zeros(3) if str(want.get("origin", "min")) == "model"
              else np.asarray(mesh.bounds[0], dtype=float))
    z = float(want["at_z"]) + origin[2]
    at = float(want.get("at", mesh.extents[ax_i] / 4)) + origin[ax_i]

    # Scan across the part, perpendicular to the slot run, and measure the
    # voids. Sampling is on a fine pitch: a slot narrower than the step would
    # be missed entirely, which is the very defect being guarded.
    ax = 0 if along == "x" else 1
    cross = 1 - ax
    lo, hi = mesh.bounds[0][cross], mesh.bounds[1][cross]
    step = 0.01
    coords = np.arange(lo, hi, step)
    pts = np.zeros((len(coords), 3))
    pts[:, ax] = at
    pts[:, cross] = coords
    pts[:, 2] = z
    inside = mesh.contains(pts)

    runs, start = [], None
    for i, solid in enumerate(inside):
        if not solid and start is None:
            start = i
        if solid and start is not None:
            runs.append(coords[i - 1] - coords[start])
            start = None
    # A trailing void runs off the edge of the part and is not a slot.
    widths = [w for w in runs if 0.05 < w < mesh.extents[cross] / 3]

    if len(widths) != n_want:
        r.check(
            f"slots {name}", FAIL,
            f"found {len(widths)} slots at z={z:.2f}, expected {n_want}"
            + (f" (widths {[round(w, 2) for w in widths]})" if widths
               else " — the cut may have missed the material entirely"),
        )
        return

    worst = max(abs(w - w_want) for w in widths)
    ok = worst <= tol
    r.check(
        f"slots {name}", PASS if ok else FAIL,
        f"{len(widths)} slots at z={z:.2f}, "
        f"{min(widths):.2f}-{max(widths):.2f} mm wide, wanted {w_want:.2f} "
        f"+/- {tol:.2f}"
        + ("" if ok else f" — off by {worst:.2f} mm; the slot is not the size "
                         "it was designed to be"),
    )


def _check_contacts(r: Report, mesh, want: dict) -> None:
    """Assert several support points share one plane.

    An object resting on three or more points — a tripod, a bot on two wheels
    and a rear bearing — rocks if they are not coplanar. jot_holder had exactly
    this: the wheel dishes moved and the bearing support did not.
    """
    pts = want.get("points") or []
    if len(pts) < 3:
        r.check("contacts", WARN, "fewer than three contact points declared")
        return
    tol = float(want.get("tolerance", 0.2))
    # The mesh is measured in the part's own (model) coordinates -- see
    # inspect(). `origin` says what the declared points are relative to.
    # "model" is the part's own origin as written in part.scad/part.py, and is
    # what a new spec should use. "center"/"min"/"max" reference the bounding
    # box and remain for specs written while the mesh still arrived
    # plate-shifted; jot_gauge's "max" landed its bearing point 0.57 mm
    # outside the rib, which is how a gauge came to fail its own purpose.
    origin = str(want.get("origin", "center"))
    if origin == "model":
        cx, cy = 0.0, 0.0
    elif origin == "center":
        cx = (mesh.bounds[0][0] + mesh.bounds[1][0]) / 2.0
        cy = (mesh.bounds[0][1] + mesh.bounds[1][1]) / 2.0
    elif origin == "min":
        cx, cy = mesh.bounds[0][0], mesh.bounds[0][1]
    elif origin == "max":
        cx, cy = mesh.bounds[1][0], mesh.bounds[1][1]
    else:
        r.check("contacts", WARN, f"unknown origin {origin!r}")
        return
    heights, missing = [], []
    for i, (dx, dy) in enumerate(pts, start=1):
        x, y = float(dx) + cx, float(dy) + cy
        hits = mesh.ray.intersects_location(
            ray_origins=np.array([[x, y, mesh.bounds[1][2] + 10.0]]),
            ray_directions=np.array([[0.0, 0.0, -1.0]]),
        )[0]
        if len(hits):
            heights.append(max(h[2] for h in hits))
        else:
            # Say WHICH point and WHERE it landed. A bare "no surface beneath
            # it" left jot_gauge failing its own reason to exist for weeks:
            # the coordinates would have shown the bearing point sitting
            # 0.57 mm outside the rib in one read.
            missing.append(
                f"point {i} ({float(dx):.2f}, {float(dy):.2f}) -> ({x:.2f}, {y:.2f})"
            )
    if missing:
        r.check("contacts", FAIL,
                "no surface beneath " + "; ".join(missing)
                + " — check the points against the part's own coordinates, "
                  "and `origin`")
        return
    spread = max(heights) - min(heights)
    r.check(
        "contacts",
        PASS if spread <= tol else FAIL,
        f"{len(pts)} support points span {spread:.2f} mm in Z "
        f"(tolerance {tol:.2f})"
        + ("" if spread <= tol
           else " — the object will rock rather than sit on all of them"),
    )


def check_petg_interface(report: Report, threemf: Path, name: str) -> None:
    """FAIL a two-material support interface whose settings risk a clog.

    Every condition here is a way the PLA/PETG interface technique goes wrong,
    and the first three are hotend damage rather than a bad surface finish:

      * **No prime tower.** A filament change has to purge somewhere. With the
        tower off the purge goes into the part, the support, or nowhere -- and
        "nowhere" leaves the old material in the melt zone while the nozzle
        moves to the other material's temperature. PETG held at PLA's 220 C
        under-melts and packs into a plug; PLA held at PETG's 245-255 C
        carbonises. Bambu's exported P2S default is enable_prime_tower=0, so
        this is the state a part lands in unless something sets it.
      * **Flushing into the support.** ON by default, and it pushes the purge
        into the very interface whose job is not to bond.
      * **Too small a purge.** A short flush leaves half-mixed material in the
        nozzle to cook at the next temperature.

    It reads ``filament_settings_id``, never ``filament_type``: Studio's export
    flattens the type to ["PLA"] even when slot 2 is PETG (see
    print_profile._widen_filament_keys), so the type field would say the part
    is single-material PLA and this check would never fire.
    """
    import zipfile

    if Path(threemf).suffix != ".3mf":
        return
    try:
        with zipfile.ZipFile(threemf) as z:
            cfg = json.loads(z.read("Metadata/project_settings.config"))
    except (KeyError, zipfile.BadZipFile, json.JSONDecodeError):
        return

    slot = str(cfg.get("support_interface_filament", "0"))
    ids = cfg.get("filament_settings_id") or []
    if not isinstance(ids, list):
        ids = [ids]
    # Slot indices are 1-based; "0" means "same filament as the part", which is
    # every single-material part on this project and not this check's business.
    #
    # A missing second filament must NOT be folded into that early return: a
    # part asking for slot 2 with only one filament loaded is the dangerous
    # case, not the uninteresting one. Studio prints the interface in the
    # part's own material and reports nothing, which looks exactly like the
    # technique working right up until the support welds on.
    if slot in ("", "0"):
        return

    import print_profile

    try:
        index = int(slot) - 1
    except ValueError:
        report.check("petg interface", FAIL,
                     f"support_interface_filament is {slot!r}, not a slot number")
        return
    if not 0 <= index < len(ids):
        report.check(
            "petg interface", FAIL,
            f"support_interface_filament={slot} but the file loads "
            f"{len(ids)} filament(s) — the interface slot does not exist, so "
            f"the interface would silently print in the part's own material")
        return

    part_material = print_profile.filament_type_of(ids[0])
    interface_material = print_profile.filament_type_of(ids[index])
    problems: list[str] = []

    if interface_material == part_material:
        problems.append(
            f"the interface is {interface_material}, the same material as the "
            f"part — the two weld together and the support will not release")

    if str(cfg.get("enable_prime_tower", "0")) != "1":
        problems.append(
            "enable_prime_tower=0 — a filament change has nowhere to purge, "
            "which leaves one material in the melt zone at the other's "
            "temperature (this is the clog)")

    if str(cfg.get("flush_into_support", "0")) == "1":
        problems.append(
            "flush_into_support=1 — the purge is dumped into the support "
            "interface, contaminating the one surface that must not bond")

    try:
        multiplier = float(_first_value(cfg.get("flush_multiplier", "1")))
    except (TypeError, ValueError):
        multiplier = 1.0
    matrix = [float(v) for v in (cfg.get("flush_volumes_matrix") or [])
              if str(v).replace(".", "", 1).isdigit()]
    purge = (max(matrix) if matrix else 0.0) * multiplier
    if purge and purge < print_intent_min_purge():
        problems.append(
            f"purge volume {purge:.0f} mm3 is below "
            f"{print_intent_min_purge()} mm3 — too short a flush leaves "
            f"half-mixed material to cook at the next temperature")

    if problems:
        report.check(
            "petg interface", FAIL,
            f"{part_material} part with a {interface_material} support "
            f"interface: " + "; ".join(problems))
        return

    report.check(
        "petg interface", PASS,
        f"{part_material} part, {interface_material} support interface in "
        f"slot {slot}; prime tower on, purge {purge:.0f} mm3, no flush into "
        f"support")


def _first_value(v):
    return v[0] if isinstance(v, list) and v else v


def print_intent_min_purge() -> int:
    import print_intent

    return print_intent.MIN_PURGE_VOLUME


def check_support_agreement(report: Report, threemf: Path, name: str) -> None:
    """Warn when the geometry needs supports but the 3MF says not to use them.

    Two places express the same judgement: the overhang measurement here, and
    enable_support in the print settings written into the 3MF. Nothing forces
    them to agree, so a part can ship saying "no supports" while having a
    genuinely steep unsupported wall. This does not decide which is right —
    it says they disagree, which is the part a person has to settle.

    Only *wall* overhang counts. Bridge-like overhang (near-flat, a floor a few
    mm above another surface) is the gridfinity-base pattern that prints fine
    unsupported, and flagging it would make this warning noise.

    It lives here rather than in cli.py because it is a check like any other,
    and a check that only runs from one command is a check the tests cannot
    reach.
    """
    import zipfile

    if Path(threemf).suffix != ".3mf":
        return
    wall = report.metrics.get("overhang_wall_mm2")
    if not wall:
        return
    try:
        with zipfile.ZipFile(threemf) as z:
            cfg = json.loads(z.read("Metadata/project_settings.config"))
    except (KeyError, zipfile.BadZipFile, json.JSONDecodeError):
        return

    if str(cfg.get("enable_support", "0")) == "1":
        return

    total = report.metrics.get("overhang_mm2") or wall
    share = 100.0 * wall / total if total else 0.0
    # report.worst is derived from checks, so adding one is enough to
    # downgrade the verdict.
    report.check(
        "support agreement", WARN,
        f"{wall:.0f} mm2 of genuinely steep overhang, but the print settings "
        f"say enable_support=0 ({share:.0f}% of flagged overhang is wall, not "
        f"bridge) — either set supports in parts/{name}/print.json overrides, "
        "or reorient the part",
    )


def check_brim(report: Report, threemf: Path, name: str) -> None:
    """A small footprint held down by a declared outer brim is not a WARN.

    The bed-adhesion WARN names its own remedy, a flat base or a brim, and a
    part that has taken the brim would otherwise warn on every check and be
    re-judged every time. An outer brim written into the 3MF settles it.
    Bambu's auto_brim does not: Studio decides for itself whether to print one.
    """
    import zipfile

    warned = [c for c in report.checks
              if c["name"] == "bed adhesion" and c["status"] == WARN]
    if not warned or Path(threemf).suffix != ".3mf":
        return
    try:
        with zipfile.ZipFile(threemf) as z:
            cfg = json.loads(z.read("Metadata/project_settings.config"))
        width = float(_first_value(cfg.get("brim_width", "0")))
    except (KeyError, zipfile.BadZipFile, json.JSONDecodeError, TypeError, ValueError):
        return
    if cfg.get("brim_type") not in ("outer_only", "outer_and_inner") or width <= 0:
        return
    bed = report.metrics.get("bed_contact_mm2", 0.0)
    for c in warned:
        c["status"] = PASS
        c["detail"] = (f"{bed:.0f} mm2 flat on the plate, held by a {width:g} mm "
                       f"outer brim (parts/{name}/print.json)")


def render_text(name: str, r: Report) -> str:
    mark = {PASS: "ok  ", WARN: "WARN", FAIL: "FAIL"}
    lines = [f"{name}: {r.worst.upper()}", ""]
    for c in r.checks:
        lines.append(f"  [{mark[c['status']]}] {c['name']}: {c['detail']}")
    lines.append("")
    lines.append("  metrics: " + json.dumps(r.metrics))
    return "\n".join(lines)

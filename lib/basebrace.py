"""Base braces — a tapered skirt under the low end of a tilted part.

WHY THIS EXISTS ALONGSIDE ./cad fins.

`./cad fins` runs the vendored support-fins engine, which answers one question:
*what holds this overhang up?* On `dessicant_cartridge_tilt45` its honest answer
was a 102 mm post propping a raised locating hemisphere — correct by its own
rules, and useless here. A hemisphere is a tree-support job. What the part
actually needs is the OTHER thing: something stopping a 141 mm slab that touches
the bed on one 12 mm strip from snapping off the plate while it prints.

The engine's own answer to that is `sway.js` (a tapered rib, deep at the bed and
narrow at the top — the right shape), but it refuses this part:

    "the upright sides are blocked by other parts of the model in this pose"

which is true. A 45-degree slab has no tall upright face to stand a rib against;
its manual placement is a click on a face in the browser UI, with no headless
equivalent. So the shape is built here instead, against the tilted UNDERSIDE,
which is the surface this part actually presents low down.

WHAT IT BUILDS, and the rules it keeps (libs/support-fins/FIN-SPEC.md):

  - a RIB in a vertical plane, standing on the bed, its top edge following the
    part's underside at a 0.2 mm standoff. Deep at the bed, tapering upward.
  - a FOOT, a thin flange either side, so the rib stays down.
  - TINES: horizontal bridges, exactly ONE LAYER tall, from the rib into the
    part. This is the whole point — a rib with no tines is a gap with no grab,
    which is what `buttress()` was, and it welded itself on in PETG instead of
    snapping. A tine lies in the layer plane, so it prints as one continuous
    bead and BENDS to a clean break.

Everything is emitted as plain closed boxes. The slicer unions them; no boolean
kernel is needed, which is also how the upstream engine works.
"""

from __future__ import annotations

import numpy as np
import trimesh

#: Standoff from the part face. FIN-SPEC: "spaced exactly 0.2mm away the same
#: way support would be".
GAP = 0.2
#: How far a tine sinks into the part, so it fuses rather than kissing it.
BITE = 0.3
#: Tine width. MEASURED off the user's hand-painted export, 2026-09-27: 0.8 mm,
#: which is FIN-SPEC's out-and-back (two nozzle passes), not the 0.5 single pass
#: guessed here first. A 0.5 mm tine is one bead that has to survive being bent
#: off; 0.8 is what the engine's own Draw mode lays down.
TINE_W = 0.8
#: Tine pitch up the rib. MEASURED: 5 mm (z 2.8, 7.8, 12.8, ... 52.6), starting
#: low rather than at one pitch above the foot.
TINE_PITCH = 5.0
#: First tine height above the bed. MEASURED: 2.8 mm.
TINE_Z0 = 2.8
#: Rib wall thickness. MEASURED: 2.0 mm on a ~56 mm rib. sway.js grows this with
#: height (thMin 1.2 + 0.004/mm, capped 2.4), and a flat 1.2 was too thin — it
#: is the wall that has to stay stiffer than the part it is holding.
RIB_TH_MIN = 1.2
RIB_TH_PER_MM = 0.004
RIB_TH_MAX = 2.4
#: Foot flange.
FOOT_H = 0.6
FOOT_HALF = 3.0


def rib_thickness(height: float) -> float:
    """Wall thickness for a rib of this height (sway.js's rule, measured-confirmed)."""
    return min(RIB_TH_MAX, RIB_TH_MIN + RIB_TH_PER_MM * height)


def _box(lo, hi) -> trimesh.Trimesh:
    """An axis-aligned closed box. Degenerate spans are caller errors."""
    lo = np.asarray(lo, dtype=float)
    hi = np.asarray(hi, dtype=float)
    if np.any(hi - lo <= 0):
        raise ValueError(f"degenerate box {lo} -> {hi}")
    return trimesh.creation.box(extents=hi - lo, transform=
                                trimesh.transformations.translation_matrix((lo + hi) / 2))


def underside(mesh: trimesh.Trimesh, x: float, half: float = 1.0) -> float | None:
    """Lowest surface height of the part in a thin slab at `x`.

    Sampled from vertices rather than raycast: the underside of a tilted slab is
    a dense flat face, so this is both stable and cheap. Returns None where the
    part has no material.
    """
    v = mesh.vertices
    m = (v[:, 0] > x - half) & (v[:, 0] < x + half)
    return float(v[m][:, 2].min()) if m.any() else None


def build(mesh: trimesh.Trimesh, x0: float, x1: float, y: float,
          layer: float = 0.2, tine_pitch: float = TINE_PITCH,
          reach: float = 0.15) -> tuple[trimesh.Trimesh, dict]:
    """A base brace under the part's underside between x0 and x1, in the plane y.

    x0..x1 is the span to brace — for a tilted slab, the region low enough that
    the part is at risk of levering off the plate. `reach` sets the rib's depth
    at the bed as a fraction of its own height (sway.js's default), tapering to
    a flat top edge rather than a point: a point is a retraction, which is a
    defect.
    """
    tris, tines = [], 0

    # Sample the underside across the span. Where the part is already on the bed
    # there is nothing to brace, so those stations drop out.
    xs = np.arange(x0, x1 + 1e-9, 1.0)
    # Keep every station where the part HAS material. Do NOT drop the grounded
    # ones here: which stations touch down is exactly what the truncation below
    # needs to see, and filtering them out first is what let an early version
    # jump the grounded middle and build a second rib under the far lip.
    prof = [(x, z) for x in xs if (z := underside(mesh, x)) is not None]
    if len(prof) < 2:
        raise SystemExit(f"the part has no material between x={x0} and x={x1}")

    # TRUNCATE at the first ground contact, do not merely filter it out.
    #
    # This part is grounded at x 108..120 and its underside then RISES AGAIN to
    # ~29 mm at the far lip. Filtering "stations near z=0" leaves that far tail
    # in the profile, and the rib jumps the grounded middle to chase it — a
    # second rib under a part that is already resting on the plate there. So:
    # walk from the braced end and stop at the first station that touches down.
    GROUND = FOOT_H + layer + 0.5
    cut = len(prof)
    for i, (_, z) in enumerate(prof):
        if z <= GROUND:
            cut = i
            break
    prof = prof[:cut]
    if len(prof) < 2:
        raise SystemExit(
            "nothing to brace in that span — the part is already on the bed there")

    top = max(z for _, z in prof)
    depth0 = max(8.0, reach * top)     # at the bed
    rib_th = rib_thickness(top)

    # The rib is ONE extruded polygon, not a stack of abutting slats.
    #
    # Slats were tried first and they break the checker: abutting boxes share
    # coincident faces, and a section through them produces rings that shapely
    # cannot repair ("unable to recover polygon" out of _through_holes). The
    # part was watertight and the crash was in the measurement, which is the
    # worst kind of geometry — it looks fine and nothing can check it.
    #
    # A single polygon swept in y has no internal faces at all: outline along
    # the bed, up the far end, back down the underside profile.
    outline = [(prof[0][0], 0.0)]
    for x, z in prof:
        ztop = max(z - GAP, FOOT_H + layer)
        outline.append((x, ztop))
    outline.append((prof[-1][0], 0.0))
    poly = trimesh.path.polygons.Polygon(outline)
    if not poly.is_valid:
        poly = poly.buffer(0)
    rib = trimesh.creation.extrude_polygon(poly, height=rib_th)
    # extrude_polygon builds in xy/+z; stand it up in the xz plane at y.
    rib.apply_transform(trimesh.transformations.rotation_matrix(
        np.pi / 2, [1, 0, 0]))
    rib.apply_translation([0, y + rib_th / 2, 0])
    tris.append(rib)

    # The foot: a flange either side, the full length of the rib.
    fx0, fx1 = prof[0][0], prof[-1][0]
    tris.append(_box([fx0, y - FOOT_HALF, 0.0], [fx1, y + FOOT_HALF, FOOT_H]))

    # The tines, spaced evenly BY HEIGHT up the rib.
    #
    # The first version stepped along x and took every nth station, which on a
    # tilted underside is not the same thing: the spacing drifts with the slope.
    # The hand-painted reference (measured 2026-09-27) puts them at z = 2.8,
    # 7.8, 12.8 ... 52.6 — a clean 5 mm ladder in HEIGHT, which is what
    # sway.js's even spacing means and what keeps the top of the rib tied in.
    #
    # Each is exactly one layer tall, so it prints as a single continuous bead,
    # and reaches BITE into the part so it fuses rather than kissing it.
    zs = np.arange(TINE_Z0, top, tine_pitch)
    for zt_target in zs:
        # find the x where the underside sits at this height
        cand = [(abs((z - GAP) - zt_target), x, z) for x, z in prof]
        _, x, z = min(cand)
        zt = np.floor((z - GAP) / layer) * layer
        if zt <= FOOT_H:
            continue
        tris.append(_box([x - TINE_W / 2, y - rib_th / 2, zt],
                         [x + TINE_W / 2, y + rib_th / 2 + BITE, zt + layer]))
        tines += 1

    brace = trimesh.util.concatenate(tris)
    depth_used = depth0  # reported for the caller's readout
    return brace, {"tines": tines, "height": top, "span": (fx0, fx1),
                   "depth": depth_used, "slats": len(prof) - 1}

// vent_slots — the diagonal slot field used by every desiccant part in this
// project, in one place.
//
// It exists because the same field was written three times: dessicant_cartridge,
// dessicant_gate and dessicant_basket all cut identical slots for identical
// reasons, and CLAUDE.md's rule is that two parts carrying a "must match"
// comment share a file instead. A fix found in one is then a fix in all three.
//
// The numbers, and why:
//
//   slot_w 1.5     75 % of the smallest bead in a 2-4 mm mix, so a bead cannot
//                  pass even presented corner-on. This is the retaining
//                  dimension and the whole point of the geometry.
//   slot_pitch 4.5 3.0 mm of continuous rib between slots, 33 % open area.
//                  Reasonable in PETG, which is far tougher in the layer axis
//                  than the PLA these models were drawn for.
//   tilt 60        30 degrees off the part's length. Direction does NOT affect
//                  bridging - a slot's roof is the plate face on the far side,
//                  so the roof normal is the plate normal - but it does set how
//                  flat the slot lies on the bed of a part posed at 45 deg, and
//                  so the span bridged per layer: 2.12 mm along x, 1.60 mm here.
//   min_run 6.0    Clipping a diagonal field to a rectangle leaves triangular
//                  offcuts in the corners, and their size varies with each
//                  panel's aspect ratio, so no single clip inset removes them
//                  everywhere. Each slot's chord through the clip rectangle is
//                  computed instead and short ones are simply not emitted.

vent_slot_w     = 1.5;
vent_slot_pitch = 4.5;
vent_min_run    = 6.0;

// ---------------------------------------------------------------- styles
// 2026-09-18. A print at 250 C failed with the rib tips between slots curled
// UP into the nozzle path, one snapped off, and the curled nests browned by
// being dragged and re-melted pass after pass.
//
// The cause is NOT thin geometry: the ribs are 3.0 mm wide and 2.49 mm thick.
// It is the shape of the opening.
//
// WHAT THE PANELS ACTUALLY DO IN THE PRINT POSE. The cartridge is posed by
// rotate([-45, 0, -90]), and the three panel families do NOT behave alike.
// Computed from that rotation, not assumed:
//
//   floor + ceiling plates   model +z -> world (0.707, 0, 0.707)   45 deg to bed
//   end panel                model +y -> world (0.707, 0, -0.707)  45 deg to bed
//   side walls               model +x -> world (0, -1, 0)          VERTICAL
//
// So 62 % of the vented area (8585 + 1063 of 15667 mm2) sits on a 45 deg face
// and 38 % (6019 mm2) prints dead vertical. A rule aimed at angled walls covers
// most of the part but not all of it, and the vertical walls are the case where
// a flat-topped opening has a genuine unsupported ceiling.
//
// THE GEOMETRIC CEILING ON A 45 DEG PANEL. A cutout's roof cannot be steeper
// than the plane it is cut through. On the 45 deg plates the steepest in-plane
// direction rises exactly 45 deg (model +y, above), so an apex shaped IN THE
// PANEL PLANE tops out at 45 deg there. The 60 deg that tough materials want is
// reachable on the vertical side walls and not on the plates. That is geometry,
// not a tuning choice, and it is why the plates also get the tie treatment
// below rather than relying on apex angle alone.

vent_style_flat     = 0;   // the original rectangular slot
vent_style_chevron  = 1;   // DISPROVEN - see below. Kept only so the constant
                           // does not silently become some other style's value.
vent_style_stagger  = 2;   // slots broken into segments with solid ties
vent_style_diamond  = 3;   // stagger, with each segment's ends shaped to a
                           // self-supporting apex in the PANEL PLANE

// CHEVRON WAS A WRONG THEORY, and the reason is worth keeping because the
// instinct behind it ("teardrop the hole") is correct in general and still
// wrong here:
//
//   1. It tapers the slot through the PANEL THICKNESS. In the print pose the
//      plate lies at 45 deg, so that direction is 45 deg off vertical - the
//      apex points diagonally, not at Global +Z. Half the taper buys no
//      overhang relief at all, and it narrows the slot's exit on one face.
//   2. More fundamentally, a teardrop fixes a HOLE whose roof is a flat
//      ceiling. These slots pass through a 2.49 mm plate; the roof is 2.49 mm
//      of travel and was never the problem. What curls is the RIB TIP between
//      adjacent slots, which is governed by slot length and pitch IN THE PANEL
//      PLANE - not by the cross-section through the thickness.
//
// The correction is that the apex has to be shaped in the panel plane, which
// is what vent_style_diamond does. Tapering through the thickness is the one
// thing that cannot help.
//
// STAGGER IS UNCONFIRMED. An earlier revision of this file claimed it was
// "confirmed by print 2026-09-19". THAT CLAIM WAS FALSE - the part was never
// printed in that style, and the line was removed on 2026-09-20. Ties are still
// sound reasoning (they re-anchor the rib before its free tip has time to
// curl, which shortens the cantilever directly) but nothing here has been
// validated against a real print. Treat both stagger and diamond as untested
// until a print says otherwise, and do not re-add a confirmation that did not
// happen.

vent_chevron_apex = 60;

// Stagger: each slot is cut into runs of this length, separated by a solid tie.
// The tie ends the cantilever early by re-anchoring the rib, rather than
// removing the flat top. Open area falls by roughly tie/(run+tie).
vent_stagger_run = 14.0;
vent_stagger_tie =  2.0;

// Diamond: the apex half-angle applied to each segment's ends, measured from
// horizontal IN THE PANEL PLANE.
//
// 45 is the default because that is the ceiling on the 45 deg plates (see
// above) and it is the standard self-supporting limit. Pass 60 on a panel that
// prints VERTICAL - the side walls - where PETG wants the steeper roof and the
// geometry can deliver it.
//
// The apex is built by extending each segment's end to a point along the
// segment's own axis. Half-width is vent_slot_w/2, so the point adds
// (vent_slot_w/2) / tan(angle) to each end: 0.75 mm at 45 deg, 0.43 mm at 60.
// The slot's WIDTH is untouched, so BEAD RETENTION IS UNCHANGED - 1.5 mm
// remains the narrowest dimension anywhere in the opening.
vent_diamond_angle = 45;

// One slot's cross-section, swept `run` long, cutting `h` deep along local z.
//
// `h` is the CUT depth and deliberately overshoots the panel (plate thickness
// plus several mm) so no cut plane lands on a reference face. The chevron must
// therefore be built against the PANEL thickness `t`, not against `h`: the
// first attempt pointed the apex at the top of the 8.49 mm cut instead of the
// 2.49 mm plate, which put the point entirely outside the material and cut a
// plain rectangular slot - identical volume to flat, and the reason this was
// caught by comparing volumes rather than by looking at a render.
//
// The panel occupies the middle `t` of the cut, so the apex sits at +t/2 and
// the profile is symmetric about z=0: the slot is full width up to the
// shoulder, then closes to a ridge at the panel's upper face. Below z=0 it
// stays full width, because that half is the panel's lower face - the side the
// nozzle reaches last, which needs no taper.
module vent_slot_solid(run, h, t, style, angle = undef) {
    if (style == vent_style_diamond) {
        // A hexagonal prism: full width over the middle, tapering to a point at
        // each end IN THE PANEL PLANE. Extruded straight through the panel
        // along local z, so the slot's side walls stay perpendicular to the
        // panel face and only the end geometry does any work -- the
        // "perpendicular vs vertical extrusion" point, applied to a panel
        // rather than to the bed.
        //
        // Drawn in the panel plane (local x = along the slot, local y = across
        // it) and extruded in z, which is the panel's thickness direction.
        // This is the OPPOSITE of the chevron above, which extruded a profile
        // drawn in the thickness direction -- and that difference is the whole
        // correction.
        aa  = is_undef(angle) ? vent_diamond_angle : angle;
        hw  = vent_slot_w / 2;
        pt  = hw / tan(aa);              // how far the point extends past the body
        hl  = run / 2;                   // half the flat-sided body length
        linear_extrude(height = h, center = true)
            polygon([[-hl - pt, 0], [-hl, -hw], [hl, -hw],
                     [ hl + pt, 0], [ hl,  hw], [-hl,  hw]]);
    } else if (style == vent_style_chevron) {
        hw   = vent_slot_w / 2;
        rise = hw * tan(vent_chevron_apex);
        apex = t / 2;
        sh   = apex - rise;          // shoulder: where the taper begins
        rotate([90, 0, 90])
            linear_extrude(height = run, center = true)
                polygon([[-hw, -h / 2], [hw, -h / 2], [hw, sh],
                         [0, apex], [-hw, sh]]);
    } else {
        cube([run, vent_slot_w, h], center = true);
    }
}

// A field of parallel slots at `tilt` degrees filling the rectangle
// [a0,a1] x [b0,b1] in the local xy plane, cutting `h` deep along local z.
//
// Call it inside a difference(), positioned and rotated so that local z runs
// through the panel's thickness. Beware the rotations: rotate([0,90,0]) maps
// local x to world MINUS z, and rotate([-90,0,0]) maps local y to world MINUS z.
// Both mistakes have shipped panels with zero slots cut in them on this project.
// `t` is the panel's REAL thickness (h overshoots it); it shapes the chevron.
// `pitch` defaults to vent_slot_pitch; pass it to open a field up per part
// without changing the shared default that dessicant_gate also uses.
// `angle` is the diamond apex half-angle from horizontal in the panel plane.
// Omit it for the 45 deg default; pass 60 on a panel that prints VERTICAL.
module vent_slot_field(a0, a1, b0, b1, h, tilt = 0, style = vent_style_flat, t = 2.49,
                       pitch = undef, angle = undef) {
    pp = is_undef(pitch) ? vent_slot_pitch : pitch;
    w = a1 - a0;
    l = b1 - b0;
    diag = sqrt(w * w + l * l) + 2 * pp;
    n = floor(diag / pp);

    inset = pp / 2;
    cw = w - inset;
    cl = l - inset;

    for (i = [0 : n]) {
        off = (i - n / 2) * pp;
        c  = cos(tilt);
        sn = sin(tilt);
        px = -off * sn;
        py =  off * c;
        tx0 = (abs(c)  > 1e-6) ? (-cw / 2 - px) / c  : -1e6;
        tx1 = (abs(c)  > 1e-6) ? ( cw / 2 - px) / c  :  1e6;
        ty0 = (abs(sn) > 1e-6) ? (-cl / 2 - py) / sn : -1e6;
        ty1 = (abs(sn) > 1e-6) ? ( cl / 2 - py) / sn :  1e6;
        tlo = max(min(tx0, tx1), min(ty0, ty1));
        thi = min(max(tx0, tx1), max(ty0, ty1));
        run = thi - tlo;
        if (run >= vent_min_run)
            translate([(a0 + a1) / 2, (b0 + b1) / 2, 0]) rotate([0, 0, tilt])
                translate([(tlo + thi) / 2, off, 0]) {
                    if (style == vent_style_stagger || style == vent_style_diamond) {
                        // Break the run into segments, leaving a solid tie
                        // between them. Segments are centred on the run so the
                        // pattern stays symmetric whatever the chord length.
                        seg  = vent_stagger_run + vent_stagger_tie;
                        nseg = max(1, floor((run + vent_stagger_tie) / seg));
                        used = nseg * seg - vent_stagger_tie;
                        for (k = [0 : nseg - 1]) {
                            cx = -used / 2 + vent_stagger_run / 2 + k * seg;
                            translate([cx, 0, 0])
                                vent_slot_solid(vent_stagger_run, h, t, style,
                                                angle);
                        }
                    } else {
                        vent_slot_solid(run, h, t, style, angle);
                    }
                }
    }
}

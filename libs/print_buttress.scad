// print_buttress — SUPERSEDED. Use `./cad fins <part>` instead.
//
// This file is kept so the parts that already shipped with a buttress can still
// be read and rebuilt. Do not brace a new part with it.
//
// WHY IT WAS REPLACED, 2026-09-27. A buttress is a GAP with no GRAB: a bare
// triangle standing beside the part, touching it only through a neck. The neck
// was supposed to snap. In PETG it YIELDED -- the webs fused into the model and
// the user had to carve them off.
//
// A support fin is a gap AND a grab. The wall stands off 0.2 mm and props the
// part; horizontal TINES, exactly one layer height tall, fuse into it. Without
// tines the part falls SIDEWAYS AWAY from the brace. Because a tine lies in the
// layer plane it prints as one continuous bead with no retraction, and it BENDS
// to a clean fatigue break instead of tearing.
//
// The generator is libs/support-fins/ (gittrahan/support-fins, MIT), driven by
// lib/fins.py. Its numbers and the reasoning behind them are in
// libs/support-fins/FIN-SPEC.md. See CLAUDE.md, "Tilting a part 45 degrees".
//
// ---------------------------------------------------------------------------
// Original header follows.
//
// print_buttress — sacrificial supports for a part posed at 45 degrees.
//
// Reverse-engineered from the BambuLab spool 2.1 desiccant store, which prints
// both its baskets tilted 45 degrees so the layers run diagonally across the box
// section: no wall is then a single layer plane, and a load has to cross layers
// rather than follow them. That is worth real strength on a load-bearing part.
//
// The cost is that a tilted box touches the bed on almost nothing — measured on
// that model, 0.8 mm2 at the first layer, on what looks in the slicer like the
// tip of an ellipse. It cannot print that way unaided.
//
// The model solves it with ONE piece of sacrificial geometry:
//
//   buttress()  a 1 mm thick RIGHT triangle standing on the bed: vertical leg
//               against the part, horizontal leg on the plate, and a 45 degree
//               hypotenuse as the free edge so it prints unsupported. Measured
//               in the printable placement: 59.82 mm rise, 58.82 mm base,
//               hypotenuse 45.5 deg. One wall thick, so it snaps off and costs
//               almost no filament.
//
// It is a DELIBERATELY separate body in the 3MF, which is what lets the slicer
// print it as part of the object while a knife takes it off afterwards.
//
// MEASURED CORRECTION, 2026-09-20 -- the paragraph above describes the SHAPE
// correctly and the BREAKAWAY incorrectly, and the difference cost a print.
//
// On the desiccant cartridge's own reference mesh, the two webs are NOT a
// snap-off triangle tied on by a neck. Sectioned on the built part:
//
//   - the neck exists only at print z 1.02..1.26 -- TWO LAYERS -- out of about
//     41 mm of web. Above z 1.38 the web is merged into the shell over its
//     whole run.
//   - the web is a large triangle whose inner edge tracks the tilted underside
//     at x = 112 - z, not the compact 59.82 x 58.82 right triangle measured
//     below.
//
// In PLA that two-layer neck may fracture. In PETG it YIELDS: the user reports
// the webs fusing into the model and having to be carved off, and
// dessicant_cartridge_break's deeper notch at the same place still tore.
//
// So: do not read a reference's sacrificial geometry as breakaway because it
// necks down somewhere. Measure how much of the join is actually necked. If it
// is a few layers out of tens of millimetres, it is a perforation, not a break
// line. parts/dessicant_cartridge now cuts both webs out and prints on painted
// tree supports instead; see its NOTES.md.
//
// buttress() below is unaffected -- it is printcad's OWN brace, a real right
// triangle placed as a separate body, and that is still the right shape. What
// was wrong was the claim about what the reference mesh carries.
//
// NOT a support: the 6 mm hemispheres.
//
// The same models carry two 6 mm hemispheres each, and they are a permanent
// LOCATING feature, not sacrificial — they seat the basket into legs that are
// not part of the reference models at all. The evidence is unambiguous:
//
//   - both the cartridge and the basket place them at exactly 140.00 mm centres
//     despite being different lengths, which is a mating dimension, not a
//     support that happened to land somewhere;
//   - both sit on the part centreline at round positions (y 10 and 150);
//   - the flat face is flush with the floor plate's underside to within 5 um and
//     the full 6 mm dome protrudes DOWNWARD, out of the part.
//
// A dome protruding from the underside on a fixed pitch is a foot that drops
// into a socket. Do not remove them, and do not copy them onto a part that has
// no matching receiver — they are specific to that leg interface.
//
// Print settings matter as much as the geometry: see
// .claude/skills/print-settings/tilted-45.md for the tree-support recipe that
// goes with this, and for why ./cad check's bed-adhesion and orientation
// warnings are expected on a part whose modelled pose is not its printed one.

// Nominal centre-to-centre spacing of the locating feet on this family of
// parts. Both the cartridge and the basket use it despite differing in length.
FOOT_PITCH = 140.0;
FOOT_R     = 6.0;

// A buttress: a RIGHT triangle standing on the bed, bracing a tilted part.
//
//   rise      vertical leg — how far up the part it reaches
//   base      horizontal leg on the bed; defaults to `rise`, giving a 45 degree
//             hypotenuse, which is the point: the free edge is then exactly at
//             the limit and prints unsupported.
//   thick     wall thickness; 1.0-1.6 keeps it 2-4 perimeters so it snaps off
//             rather than needing cutting
//   axis      "x" or "y" — which way the triangle's plane faces
//
// Orientation: the vertical leg is at local x=0 rising in +z, the horizontal leg
// runs along +x on z=0. Place it with the vertical leg against the part.
//
// Measured from the original, in its printable placement on the plate: vertical
// leg 59.82 mm, horizontal leg 58.82 mm, hypotenuse 45.5 degrees, 1 mm thick.
// The two legs differ by 1 mm, so the original is a near-isoceles right
// triangle; `base = rise` is the clean version of that.
//
// NOTE: this shape is only correct in the PRINT pose. In the model's own frame
// the same body reads as an isoceles triangle floating inside the shell, which
// is what it looks like if you measure it before applying the plate transform.
module buttress(rise = 59.82, base = undef, thick = 1.0, axis = "y") {
    b = (base == undef) ? rise : base;
    pts = [[0, 0], [b, 0], [0, rise]];
    rot = (axis == "x") ? [90, 0, 90] : [90, 0, 0];
    rotate(rot)
        linear_extrude(height = thick, center = true)
            polygon(pts);
}

module locating_foot(r = 6.0, sink = 0.0) {
    translate([0, 0, sink])
        difference() {
            sphere(r = r);
            translate([0, 0, r / 2]) cube([3 * r, 3 * r, r], center = true);
        }
}

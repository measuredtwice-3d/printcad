// The wire-slot geometry shared by ws2812_jig and ws2812_gauge.
//
// These four numbers used to live in both parts, each copy headed by a "must
// match ws2812_jig" comment. They drifted anyway: the rotated-extrude axis bug
// was found and fixed in the jig and never carried back to the gauge, which
// shipped as a solid block with zero slots. A "must match" comment is a note
// that two files are one file; this is that file.
//
// Whatever the gauge says grips becomes ws2812_jig's slot_mouth. Everything
// else about the slot's shape is fixed here so the gauge and the part cannot
// test different geometry.

include <printcad.scad>

wedge_frac = 0.18;   // slot width at the bottom of the V, as a fraction of the
                     // mouth. Never zero: a true point is a single unprintable
                     // line and the slicer rounds it off unpredictably.
slot_depth = 2.20;   // how deep the V runs below the top face
fin_h      = 2.20;   // fin height above the deck. The reference's originals
                     // were 0.35 mm, far too shallow to retain a jacket.

// Mouth width the jig is built for. PROVISIONAL until the gauge is printed —
// print parts/ws2812_gauge, find the slot that grips, set this to it.
slot_mouth = 1.60;

// One wire slot, swept along X. `top_z` is the fin top; the V sinks 0.30 mm
// below its nominal floor so it is never coincident with the deck plane.
module wire_slot_along_x(yc, x0, x1, mouth, top_z) {
    vslot_along_x(yc, x0, x1, mouth, wedge_frac, top_z, slot_depth);
}

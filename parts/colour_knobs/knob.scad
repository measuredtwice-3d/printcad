// Control knob, one colour piece at a time. Worked example of a colour plan.
//
// PIECE = "body" | "cap" | "pointer". The three are built separately and
// assembled in print.json into one object of three parts, each in its own
// filament: an inlay. The body's recess is cut with overshoot above the top
// face, and the cap's pointer slot right through it, so no cut lands flush on
// a face; the cap and pointer then fill exactly what was cut.
//
// Prints top face up: the colour changes only in the top six layers, and the
// D bore ends in a 45 deg cone, like a drill point, so it has no flat roof.

include <BOSL2/std.scad>

$fa = 1;
$fs = 0.3;

PIECE     = "body";

// --- parameters ----------------------------------------------------------
KNOB_D    = 24;     // across the flute crests
KNOB_H    = 16;
FLUTES    = 24;
FLUTE_D   = 2.0;    // groove cutter
CHAMFER   = 1.0;    // top outer edge
CAP_D     = 18;     // coloured disc inlaid in the top
INLAY     = 1.2;    // its depth: six layers at 0.2
POINTER_W = 1.6;    // four lines of a 0.4 nozzle
POINTER_R = [2.0, 7.6];   // from, to (radius) along +Y
SHAFT_D   = 6.0;    // 6 mm D shaft (pots, encoders)
SHAFT_FLAT = 4.5;   // across the flat
SHAFT_FIT = 0.15;   // over nominal: a small vertical hole prints undersize, and
                    // a knob wants a firm push fit, not a press fit
BORE_H    = 12;

// --- derived -------------------------------------------------------------
cap_z = KNOB_H - INLAY;

module pointer_bar(grow = 0) {
    translate([-POINTER_W / 2, POINTER_R[0], cap_z - grow])
        cube([POINTER_W, POINTER_R[1] - POINTER_R[0], INLAY + 2 * grow]);
}

module body() {
    difference() {
        cyl(d = KNOB_D, h = KNOB_H, chamfer2 = CHAMFER, anchor = BOTTOM);
        for (i = [0 : FLUTES - 1])
            rotate([0, 0, i * 360 / FLUTES])
                translate([KNOB_D / 2 + FLUTE_D * 0.15, 0, -1])
                    cylinder(d = FLUTE_D, h = KNOB_H + 2);
        // inlay recess, overshooting the top face
        translate([0, 0, cap_z]) cylinder(d = CAP_D, h = INLAY + 1);
        // D bore from the bottom, flat on +Y, coned at the top
        d = SHAFT_D + SHAFT_FIT;
        intersection() {
            union() {
                translate([0, 0, -1]) cylinder(d = d, h = BORE_H + 1);
                translate([0, 0, BORE_H]) cylinder(d1 = d, d2 = 0, h = d / 2);
            }
            translate([-d / 2, -d / 2, -2])
                cube([d, SHAFT_FLAT + SHAFT_FIT, BORE_H + d]);
        }
    }
}

module cap() {
    difference() {
        translate([0, 0, cap_z]) cylinder(d = CAP_D, h = INLAY);
        pointer_bar(grow = 0.5);   // cut through, past both faces
    }
}

if (PIECE == "body") body();
else if (PIECE == "cap") cap();
else if (PIECE == "pointer") pointer_bar();

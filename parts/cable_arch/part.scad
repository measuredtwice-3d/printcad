// Cable arch: a pass-through that screws under a desk and carries a bundle of
// cables along its underside. Worked example of a check changing the design.
//
// Printed as modelled, feet on the bed, tunnel running front to back. With
// ROOF = "flat" the tunnel's ceiling is a 28 mm bridge, and `./cad check` says
// to redesign it. The peaked roof rises at 45 deg from the walls to a point,
// so no layer is ever laid across air and it prints with no support.

include <BOSL2/std.scad>

$fa = 1;
$fs = 0.4;

// --- parameters ----------------------------------------------------------
ROOF      = "peaked"; // "peaked" (prints clean) or "flat" (fails the bridge check)
TUNNEL_W  = 28;       // cable bundle width, mm
TUNNEL_H  = 9;        // height of the straight walls before the roof
BASE      = 3;        // floor under the tunnel
COVER     = 4;        // material above the roof's apex
DEPTH     = 24;       // front to back, along the tunnel
CHEEK     = 16;       // solid either side: a diameter of wall round each screw hole, after the chamfer
SCREW_D   = 4.5;      // M4 clearance, vertical through each cheek; pan-head screws

// --- derived -------------------------------------------------------------
rise  = ROOF == "peaked" ? TUNNEL_W / 2 : 0;    // 45 deg: rise equals half-width
W     = TUNNEL_W + 2 * CHEEK;
H     = BASE + TUNNEL_H + rise + COVER;
screw_x = TUNNEL_W / 2 + CHEEK / 2;

module tunnel() {
    // Profile in X-Z, swept along Y with overshoot either end.
    rotate([90, 0, 0])
        linear_extrude(height = DEPTH + 2, center = true)
            polygon(ROOF == "peaked"
                ? [[-TUNNEL_W / 2, BASE], [TUNNEL_W / 2, BASE],
                   [TUNNEL_W / 2, BASE + TUNNEL_H], [0, BASE + TUNNEL_H + rise],
                   [-TUNNEL_W / 2, BASE + TUNNEL_H]]
                : [[-TUNNEL_W / 2, BASE], [TUNNEL_W / 2, BASE],
                   [TUNNEL_W / 2, BASE + TUNNEL_H], [-TUNNEL_W / 2, BASE + TUNNEL_H]]);
}

difference() {
    cuboid([W, DEPTH, H], chamfer = 1.2, edges = TOP,
           anchor = BOTTOM);
    tunnel();
    for (sx = [-1, 1])
        translate([sx * screw_x, 0, -1]) cylinder(d = SCREW_D, h = H + 2);
}

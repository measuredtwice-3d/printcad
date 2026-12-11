// Cable arch: a pass-through that screws under a desk and carries cables
// along its underside. Worked example of a check changing the design.
//
// Printed as modelled, feet on the bed, tunnels running front to back. With
// CHANNELS = 1 the tunnel's ceiling is a 28 mm bridge, and `./cad check` says
// to redesign it, one option being "rib it at <= 15 mm". A centre rib splits
// it into two 12.8 mm bridges, which the P2S lays across air cleanly, and the
// part stays 16 mm tall: power one side, data the other.

include <BOSL2/std.scad>

$fa = 1;
$fs = 0.4;

// --- parameters ----------------------------------------------------------
CHANNELS  = 2;        // 2 (prints clean) or 1 (a 28 mm bridge: fails the check)
TUNNEL_W  = 28;       // total cable width, mm, rib included
TUNNEL_H  = 9;        // tunnel height
RIB       = 2.4;      // centre rib, six lines of a 0.4 nozzle
BASE      = 3;        // floor under the tunnel
COVER     = 4;        // material above the tunnel
DEPTH     = 24;       // front to back, along the tunnel
CHEEK     = 16;       // solid either side: a diameter of wall round each screw hole, after the chamfer
SCREW_D   = 4.5;      // M4 clearance, vertical through each cheek; pan-head screws

// --- derived -------------------------------------------------------------
W       = TUNNEL_W + 2 * CHEEK;
H       = BASE + TUNNEL_H + COVER;
screw_x = TUNNEL_W / 2 + CHEEK / 2;
chan_w  = CHANNELS == 2 ? (TUNNEL_W - RIB) / 2 : TUNNEL_W;   // 12.8 mm, or 28
chan_x  = CHANNELS == 2 ? [-(RIB + chan_w) / 2, (RIB + chan_w) / 2] : [0];

difference() {
    cuboid([W, DEPTH, H], chamfer = 1.2, edges = TOP, anchor = BOTTOM);
    // each channel overshoots 1 mm front and back, so no cut lands flush
    for (x = chan_x)
        translate([x, 0, BASE]) cuboid([chan_w, DEPTH + 2, TUNNEL_H], anchor = BOTTOM);
    for (sx = [-1, 1])
        translate([sx * screw_x, 0, -1]) cylinder(d = SCREW_D, h = H + 2);
}

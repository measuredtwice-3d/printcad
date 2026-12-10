// Drawer organiser tray — worked example of an OpenSCAD part.
//
// Prints open-side-up, no support: every internal wall is vertical and the only
// horizontal surface is the floor, which is on the bed.

include <BOSL2/std.scad>

$fa = 1;    // max fragment angle — 1 deg keeps corners smooth
$fs = 0.4;  // max fragment size, matched to the nozzle

// --- parameters ----------------------------------------------------------
OUTER_X  = 120;  // overall footprint, mm
OUTER_Y  = 80;
HEIGHT   = 40;
WALL     = 2.0;  // side and divider thickness (5 perimeters at 0.4)
FLOOR    = 2.0;
ROUND    = 6;    // outer corner radius
DIVIDERS = 2;    // internal walls; 0 gives a single compartment

// --- derived -------------------------------------------------------------
inner_x = OUTER_X - 2 * WALL;
inner_y = OUTER_Y - 2 * WALL;
cells   = DIVIDERS + 1;
cell_x  = (inner_x - DIVIDERS * WALL) / cells;

assert(cell_x > 5, "too many dividers for this footprint");

difference() {
    cuboid([OUTER_X, OUTER_Y, HEIGHT], rounding = ROUND, edges = "Z",
           anchor = BOTTOM);

    // One pocket per cell. Each is cut taller than the tray so the top opens.
    for (i = [0 : cells - 1])
        translate([-inner_x / 2 + i * (cell_x + WALL) + cell_x / 2, 0, FLOOR])
            cuboid([cell_x, inner_y, HEIGHT], rounding = max(ROUND - WALL, 0.5),
                   edges = "Z", anchor = BOTTOM);
}

// printcad remix primitives.
//
// Every module here exists because the hand-written version of it shipped a
// defect. The comment above each one names that defect. None of them wrap
// BOSL2 — BOSL2 is installed and should be used directly for rounding,
// threads and attachment; this file is only the things BOSL2 has no opinion
// about, which are all about cutting against an imported mesh.
//
// Include with:  include <../../libs/printcad.scad>

PRINTCAD_EPS = 0.01;   // enough to break a coincident face, small enough to ignore


// A cube named by its two corners, with per-axis overshoot.
//
// CLAUDE.md's "never union or cut flush against a reference's own face" rule,
// as code. Mesh CSG resolves coincident faces unreliably: a clip built flush
// to an imported wall left a sliver that OpenSCAD bridged with degenerate
// triangles (upper_stretcher, 3 rebuilds), and a shave landing exactly on the
// deck plane opened 48 boundary edges (ws2812_jig, twice). `grow` pushes the
// box past the mesh in the axes you mean to overshoot in and leaves the
// others clear, so the cut lands in open air or solid material, never on a
// face.
module box(lo, hi, grow = [0, 0, 0]) {
    translate([lo[0] - grow[0], lo[1] - grow[1], lo[2] - grow[2]])
        cube([hi[0] - lo[0] + 2 * grow[0],
              hi[1] - lo[1] + 2 * grow[1],
              hi[2] - lo[2] + 2 * grow[2]]);
}


// Remove everything above z. `size` is the footprint being cleared (the
// reference's [dx, dy]); the cut overshoots by `over` in x, y and up.
//
// This is ws2812_jig's deck cut. Written by hand it is four numbers that must
// each carry the overshoot, and getting the Z one wrong in the other
// direction — starting the cut BELOW the deck — sliced clean through the
// plate and left 2 disconnected bodies. Here the floor is exactly z and only
// the top and sides overshoot, so it can only ever remove material above the
// plane you named.
module shave_above(z, size, over = 5) {
    box([0, 0, z], [size[0], size[1], z + over],
        grow = [over, over, 0]);
    // grow is zero in Z so the +over top is the only vertical reach; the
    // floor stays exactly at z.
}


// Sweep a 2D profile along X, from x0 to x1, overshooting `over` at each end.
//
// `profile` is written as (width, height) = (world Y, world Z) — the natural
// way to draw a cross-section. The rotate that maps it into place lives HERE
// and nowhere else.
//
// That mapping is the single most expensive mistake in this repo. After
// rotate([0,90,0]) the extrude's local +Z becomes world +X and its local +X
// becomes world -Z, so a hand-written profile's FIRST coordinate is the Z
// axis, not Y. Written the intuitive way round, every cut lands outside the
// material: ws2812_gauge shipped as a solid block with zero slots in it —
// watertight, single-body, on-spec, and completely useless. The same bug was
// found and fixed in ws2812_jig and not carried back to the gauge, which is
// why the transposition is a library function now instead of a comment.
module channel_along_x(profile, x0, x1, over = 5) {
    translate([x0 - over, 0, 0])
        rotate([0, 90, 0])
            linear_extrude((x1 - x0) + 2 * over)
                polygon([for (p = profile) [-p[1], p[0]]]);
}


// Sweep a 2D profile along Y, from y0 to y1. `profile` is (width, height) =
// (world X, world Z). Same transposition trap as channel_along_x, mirrored.
module channel_along_y(profile, y0, y1, over = 5) {
    translate([0, y0 - over, 0])
        rotate([-90, 0, 0])
            linear_extrude((y1 - y0) + 2 * over)
                polygon([for (p = profile) [p[0], -p[1]]]);
}


// Cross-section of a V-slot, as (width, height) = (Y, Z) for channel_along_x.
//
// Six points, not four: the taper runs bot_z -> top_z at its true slope, and
// a PARALLEL-SIDED cap carries the cut above the part without touching the
// taper.
//
// Putting the overshoot inside the taper instead — widening to `mouth` at
// top_z + over — silently dilutes the slope. ws2812_jig measured 0.64 mm at
// the top face where 1.60 mm was asked for: a 2.5x error that every integrity
// check passed, because the geometry was perfectly valid and simply wrong.
//
// `sink` drops the V's floor below the nominal bottom rather than stopping on
// it. Bottoming out exactly on a plane that is also a cut face opened 48
// boundary edges; it also gives a wire relief below the pinch so it seats on
// the taper rather than on a flat floor.
//
// `wedge_frac` is never zero — a true point is a single unprintable line and
// the slicer rounds it off unpredictably.
function vslot_profile(mouth, wedge_frac, top_z, depth, sink = 0.3, over = 5) =
    let (wedge = mouth * wedge_frac,
         bot_z = top_z - depth - sink,
         cap_w = mouth + 2 * over)   // wide enough that the cap never pinches the V
    [[-mouth / 2,  top_z],
     [-wedge / 2,  bot_z],
     [ wedge / 2,  bot_z],
     [ mouth / 2,  top_z],
     [ cap_w / 2,  top_z + over],
     [-cap_w / 2,  top_z + over]];


// A V-slot swept along X, centred on y = yc. The whole cross-section is one
// polygon so mouth and wedge form a continuous void with no seam for a wire
// to catch on.
module vslot_along_x(yc, x0, x1, mouth, wedge_frac, top_z, depth,
                     sink = 0.3, over = 5) {
    translate([0, yc, 0])
        channel_along_x(vslot_profile(mouth, wedge_frac, top_z, depth,
                                      sink = sink, over = over),
                        x0, x1, over = over);
}


// Cut children() — a 2D shape — `depth` into a face.
//
// A top-face engraving is NOT mirrored: a 2D shape extruded and subtracted
// from the top reads correctly from above exactly as written. printcad's own
// lint used to demand a mirror() here and got it backwards, which is how
// ws2812_gauge shipped with every label reversed. mirror([1,0,0]) is correct
// only for a cut read from BELOW — a bed-face engraving — or for artwork
// already authored in a mirrored frame.
//
// Confirm either way with ./cad probe <part> --map, not by eye.
module engrave(depth, face = "top") {
    if (face == "bottom") mirror([1, 0, 0]) linear_extrude(depth) children();
    else                                    linear_extrude(depth) children();
}


// A text label cut `depth` into a face, centred at `at`.
module engrave_label(txt, size, depth, at = [0, 0], face = "top") {
    translate([at[0], at[1], 0])
        engrave(depth, face = face)
            text(txt, size = size, halign = "center", valign = "center");
}

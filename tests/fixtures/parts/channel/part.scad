// Fixture: one V-slot cut along X by the library, on a plain slab.
//
// Guards the axis transposition in channel_along_x. Written by hand, the
// profile's first coordinate is world Z after rotate([0,90,0]), not Y —
// getting that backwards put every cut outside the material and shipped
// ws2812_gauge as a solid block with zero slots in it. That part was
// watertight, single-body and on-spec, so only a section scan caught it.
//
// spec.json asserts the slot is 1.6 mm wide at the mouth, that it is a
// through-channel, and that the fins either side of it and the plate beneath
// it are still solid. If the mapping transposes again, `slots` finds zero
// slots and the mouth point comes back solid.
//
// The include path is rewritten to an absolute one at test time: tmp_parts
// copies the fixture to a tmp dir, where ../../libs no longer resolves.
include <../../libs/printcad.scad>

slab   = [30, 20, 6];
mouth  = 1.6;
top_z  = 6;
depth  = 2.2;
yc     = 10;

difference() {
    cube(slab);
    vslot_along_x(yc, 0, slab[0], mouth, 0.18, top_z, depth);
}

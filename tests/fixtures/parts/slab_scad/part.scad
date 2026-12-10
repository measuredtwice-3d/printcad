// Test fixture: a flat slab with a through-hole, for checks that need one.
difference() {
    cube([30, 20, 4]);
    translate([15, 10, -1]) cylinder(d = 5, h = 6, $fn = 48);
}

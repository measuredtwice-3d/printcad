// dragon_egg — a scaled two-piece egg to hold the folding-wing dragon.
//
// Each half is built in its print pose (assembled orientation, base / rim
// on z = 0). `half` picks which: 0 = bottom (flat base, collar up),
// 1 = top (dome, socket at the rim). The egg's assembled frame has the split
// at z = 0; the bottom is lifted so its flat base sits on the bed.
//
// The two downloaded eggs (Dragon Egg - Large, egg-openable-big-thinner)
// have a ~91-95 mm widest cavity and an 85 mm opening: made for wingless
// dragons on the A1. This keeps their look (rows of pointed scales, split at
// the equator) and sizes the cavity for the folded dragon. NOTES.md.

half = 0;
base_style = 0;     // bottom ~14 mm: 0 plain band, 1 scales shrinking to
                    // ~1 mm relief at the bed (Dragon Egg - Large), 2 full
                    // scales to the bed (egg-openable-big-thinner)

$fn = 160;

// ---- the dragon, folded: hand-measured, see NOTES.md
dragon_len = 115;   // along the egg's axis
dragon_dia = 90;    // across

// ---- cavity (inner ellipsoid halves, split at the equator)
b_in  = 51;         // inner radius at the equator -> 102 mm across
a_lo  = 72;         // inner semi-length below the split
a_hi  = 84;         // inner semi-length above (pointier top)
wall  = 4.4;        // shell thickness; the joint is cut into it

// outer ellipsoid halves
b_out  = b_in + wall;
a_lo_o = a_lo + wall;
a_hi_o = a_hi + wall;

// ---- flat base under the bottom half
base_r = 34;        // the shell's slope here is just under 45 deg
z_base = -a_lo_o * sqrt(1 - pow(base_r / b_out, 2));   // ~ -62.4
floor_t = 2.4;
z_floor = z_base + floor_t;

// ---- joint: collar on the bottom, socket in the top
collar_t   = 2.0;   // five lines on a 0.4 nozzle
collar_h   = 8;
fit_clear  = 0.25;  // radial: a snug slip fit
socket_h   = collar_h + 0.3;
// The collar sits 1.5 mm inside the cavity wall so the top keeps a real wall
// behind the twist-lock slots (1.8 mm) with its rim set back for the petals.
// Opening 99 mm: still 9 mm over the dragon.
r_collar_i = b_in - 1.5;
r_collar_o = r_collar_i + collar_t;
r_socket   = r_collar_o + fit_clear;

// ---- twist lock: three lugs on the collar, L slots in the top's socket.
// The lug is a 45-deg trapezoid in section (its underside prints on the
// upright bottom half); the slot is the same trapezoid grown by lock_clear,
// so the slot's ceiling is 45 deg too (the top prints rim-down).
lug_n      = 3;
lug_deg    = 12;    // ~11 mm of arc
lug_proud  = 1.0;
lug_z      = 3;     // underside of the lug above the split
twist_deg  = 25;    // rotation from entry to locked
lock_clear = 0.3;
r_slot     = r_collar_o + lug_proud + lock_clear;

// ---- alignment ticks: a V groove on the top's band over each gate entry
// and one through the petals over each lug. Line them up, press down, twist
// clockwise (seen from above) to lock. Grooves, not raised ticks: a tick on
// the band would hit the petals' inner face on the way down.
// Every mark sits on a crown petal's centre line, where people line things
// up by eye: lugs, gate entries, band grooves and dots all at tick_ang +
// k*120. That needs the crown's petal count divisible by lug_n, hence the
// 10.4 mm scale pitch (33 petals). See crown_n below.
tick_depth  = 0.5;           // into the band; leaves >= 1.0 mm behind the slot
tick_spread = 1.4;           // half-width per mm of depth (~54 deg flanks)

// ---- seam: petals on the bottom rise past the split round a set-back band
// on the top, the way both downloaded eggs hide the join
band_h     = 13;    // plain band at the top's rim
band_inset = 0.8;   // how far the band is set back from the egg surface
petal_clear = 0.4;  // radial, band to the petals' inner face
petal_up   = 12;    // petal tips above the split

// ---- scales
row_deg   = 6;      // meridian step between rows (~8 mm at the equator)
scale_pitch = 10.4; // circumferential pitch: 33 in the crown and the row below
petal_th  = -3;     // ellipse parameter of the crown row's root
scale_th  = 1.6;    // thickness of a scale
scale_lift = 1.3;   // how far the tip stands off the shell

function r_at(z, a, b) = b * sqrt(max(0, 1 - pow(z / a, 2)));

// crown petal count and the angle of the first petal's centre line (the
// crown row is offset half a pitch)
crown_n  = floor(2 * PI * b_out * cos(petal_th) / scale_pitch);
tick_ang = 0.5 * 360 / crown_n;
assert(crown_n % lug_n == 0,
       str("crown has ", crown_n, " petals: not divisible by ", lug_n,
           ", so the marks cannot all sit on a petal centre"));

// Half of a solid ellipsoid of revolution, z in [z0, z1] (z0 < z1), as a
// profile polygon: radius from (a, b), split at the equator.
module solid_profile(a, b, z0, z1, steps = 120) {
    pts = [for (i = [0:steps]) let(z = z0 + (z1 - z0) * i / steps)
               [r_at(z, a, b), z]];
    rotate_extrude()
        polygon(concat([[0, z0]], pts, [[0, z1]]));
}

module shell_bottom() {
    difference() {
        solid_profile(a_lo_o, b_out, z_base, 0);
        // cavity, overshooting the rim
        translate([0, 0, 0]) solid_profile(a_lo, b_in, z_floor, 0.01);
        translate([0, 0, -0.01]) cylinder(r = r_at(0.01, a_lo, b_in), h = 1);
    }
    // collar: rises above the split, its inner face flush with the cavity
    // at the equator; lead-in chamfer on its outer top edge
    difference() {
        translate([0, 0, -1])
            rotate_extrude() polygon([
                // inner foot chamfered: the 0.3 mm the collar stands proud of
                // the cavity was a flat ring overhang
                [r_collar_i + 1.9, 0], [r_collar_o, 0],
                [r_collar_o, collar_h + 1 - 0.8],
                [r_collar_o - 0.8, collar_h + 1],
                [r_collar_i, collar_h + 1],
                [r_collar_i, 1.9]]);
    }
    lugs();
}

function lug_profile(g) = [   // (r, z) section; g grows it into the slot
    // starts 0.3 inside the collar, so the 45 deg flanks start 0.3 lower:
    // flanks measured from the collar face came out 52 deg
    [r_collar_o - 0.3,          lug_z - 0.3 - g],
    [r_collar_o + lug_proud + g, lug_z + lug_proud],
    [r_collar_o + lug_proud + g, lug_z + lug_proud + 1],
    [r_collar_o - 0.3,          lug_z + 2 * lug_proud + 1.3 + g]];

module lugs() {
    for (k = [0:lug_n - 1]) rotate([0, 0, k * 360 / lug_n + tick_ang - lug_deg / 2])
        rotate_extrude(angle = lug_deg, $fn = 360) polygon(lug_profile(0));
}

// L slot: an entry straight up from the rim, then a run round by twist_deg.
// The lug enters at the slot's start angle and locks at its end.
module lock_slots() {
    a_w = lug_deg + 2 * lock_clear / r_collar_o * 180 / PI * 2;
    pr  = lug_profile(lock_clear);
    top = pr[3][1];
    for (k = [0:lug_n - 1]) rotate([0, 0, k * 360 / lug_n + tick_ang - a_w / 2]) {
        // entry: up from the rim to the lug height, roof chamfered 45 deg
        rotate_extrude(angle = a_w, $fn = 360) polygon([
            [r_socket - 0.2, -0.01], [r_slot, -0.01],
            [r_slot, pr[2][1]], [r_socket - 0.2, top]]);
        // run: carries the lug round to its locked position
        rotate_extrude(angle = a_w + twist_deg, $fn = 360)
            polygon(concat([[r_socket - 0.2, pr[0][1]]], [pr[1], pr[2]],
                           [[r_socket - 0.2, top]]));
    }
}

// Outer surface of the top half less the band set-back: the band runs from
// the rim to band_h, then a 45 deg return to the full surface.
function band_inset_at(z) = z <= band_h ? band_inset
                          : max(0, band_inset - (z - band_h));
function r_band(z) = r_at(z, a_hi_o, b_out) - band_inset_at(z);

// The top half is pointed: where the ellipse gets flatter than 45 deg it
// carries on as a 45 deg cone. An elliptical dome's cavity ceiling was
// ~2400 mm2 of steep overhang on the first build; the cone prints unsupported
// and gives the egg its point.
function t_tan(a, b) = (a / b) / sqrt(1 + pow(a / b, 2));
function z_tan(a, b) = a * t_tan(a, b);
function r_tan(a, b) = b * sqrt(1 - pow(t_tan(a, b), 2));
function apex(a, b)  = z_tan(a, b) + r_tan(a, b);
function r_pt(z, a, b) = z <= z_tan(a, b) ? r_at(z, a, b)
                                          : max(0, r_tan(a, b) - (z - z_tan(a, b)));

module pointed_profile(a, b, z0, steps = 160) {
    z1 = apex(a, b);
    pts = [for (i = [0:steps]) let(z = z0 + (z1 - z0) * i / steps)
               [r_pt(z, a, b), z]];
    rotate_extrude() polygon(concat([[0, z0]], pts));
}

module shell_top() {
    difference() {
        pointed_profile(a_hi_o, b_out, 0);
        pointed_profile(a_hi, b_in, -0.01);
        // socket for the collar; its roof chamfered 45 deg back to the
        // cavity so it prints without an inward ledge
        translate([0, 0, -0.01])
            rotate_extrude() polygon([
                [0, 0], [r_socket, 0], [r_socket, socket_h],
                [r_socket - (r_socket - b_in + 2), socket_h + (r_socket - b_in + 2)],
                [0, socket_h + (r_socket - b_in + 2)]]);
        lock_slots();
        top_ticks();
        // the band the bottom's petals stand round
        rotate_extrude() polygon(concat(
            [for (i = [0:40]) let(z = -0.01 + (band_h + band_inset + 0.02) * i / 40)
                [r_band(z), z]],
            [[b_out + 10, band_h + band_inset + 0.01], [b_out + 10, -0.01]]));
    }
}

// A V groove along z at angle `ang`, its bottom at radius r0 (z = z0) to
// r1 (z = z1), opening outward.
module tick_groove(ang, z0, r0, z1, r1) {
    rotate([0, 0, ang]) hull() {
        translate([0, 0, z0]) linear_extrude(0.01)
            polygon([[r0, 0], [r0 + 4, 4 * tick_spread], [r0 + 4, -4 * tick_spread]]);
        translate([0, 0, z1]) linear_extrude(0.01)
            polygon([[r1, 0], [r1 + 4, 4 * tick_spread], [r1 + 4, -4 * tick_spread]]);
    }
}

module top_ticks() {
    for (k = [0:lug_n - 1])
        tick_groove(k * 360 / lug_n + tick_ang,
                    -0.01, r_band(0) - tick_depth,
                    band_h, r_band(band_h) - tick_depth);
}

// Bottom tick: a raised dot on the petal over each lug. A groove down the
// outside through the petals and scales was tried first and looked like
// damage (user, 2026-12-16).
dot_r = 1.4;
dot_z = 3;          // above the split, on the petals' fullest part
module bottom_dots() {
    for (k = [0:lug_n - 1]) rotate([0, 0, k * 360 / lug_n + tick_ang])
        translate([b_out + 1.3, 0, dot_z]) sphere(r = dot_r, $fn = 24);
}

// Cut from the petals: a straight cylinder at the band's rim radius plus
// petal_clear. Not the band's own curve: the top goes on straight down, so
// its widest point (the rim) has to pass the petal tips. Following the curve
// in, the tips caught the rim on the way down (collision test, 5 mm3).
module band_keepout() {
    translate([0, 0, 0]) cylinder(r = r_band(0) + petal_clear, h = petal_up + 5);
}

// The crown: the bottom's top row of scales, stretched so the tips stand
// petal_up past the split. Same teardrop, same row spacing and half-pitch
// offset as every other row, so the row below overlaps its roots the way
// the rest do. Hand-shaped petals on a row cut flat at the split did not
// blend in (user, 2026-12-16).
module petals() {
    a = a_lo_o; b = b_out; th = petal_th;
    r = b * cos(th); z = a * sin(th);
    tl = sqrt(pow(b * sin(th), 2) + pow(a * cos(th), 2));
    scale_ring(r, z, -b * sin(th) / tl, a * cos(th) / tl,
               a * cos(th) / tl, b * sin(th) / tl, 1, petal_up - z);
}

// One scale in its local frame: u up the meridian, v round, w out.
// A flattened teardrop, root sunk into the shell, tip lifted off it.
// f scales the relief (lift and thickness) for shallow scales near the bed.
module scale_local(len, wid, f = 1) {
    hull() {
        translate([0, 0, -0.2])
            scale([wid * 0.42, wid / 2, scale_th * f / 2]) sphere(1, $fn = 14);
        translate([len * 0.45, 0, scale_lift * f * 0.5])
            scale([len * 0.35, wid * 0.42, scale_th * f / 2]) sphere(1, $fn = 14);
        translate([len, 0, scale_lift * f])
            sphere(0.4, $fn = 8);
        // keel: fills the scale down into the shell, so nothing is left
        // under a lifted tip — no trapped voids between overlapping scales,
        // and the tip prints as a wedge rather than an overhang
        translate([len * 0.5, 0, -1.8])
            scale([len * 0.5, wid * 0.4, 0.3]) sphere(1, $fn = 14);
        translate([len, 0, -1.8]) sphere(0.3, $fn = 8);
        // root fairs back into the shell instead of curling under: the
        // lowest row on the bottom half overhung by its round root
        translate([-wid * 0.42 - 3, 0, -1.8]) sphere(0.3, $fn = 8);
    }
}

// Rows of scales over one half. th is the ellipse parameter angle:
// z = a sin(th), r = b cos(th); the tangent and normal follow from it.
// n0 / phi0 apply to the first row only (see scale_ring).
module scales(a, b, th0, th1, n0 = 0, phi0 = 0) {
    n_rows = floor(abs(th1 - th0) / row_deg) + 1;
    for (i = [0:n_rows - 1]) {
        th = th0 + sign(th1 - th0) * i * row_deg;
        r  = b * cos(th);
        z  = a * sin(th);
        // tangent (dr, dz) up the meridian, outward normal (nr, nz)
        tl = sqrt(pow(b * sin(th), 2) + pow(a * cos(th), 2));
        dr = -b * sin(th) / tl;   dz = a * cos(th) / tl;
        nr =  a * cos(th) / tl;   nz = b * sin(th) / tl;
        scale_ring(r, z, dr, dz, nr, nz, i, f = relief_at(z),
                   n0 = i == 0 ? n0 : 0, phi0 = i == 0 ? phi0 : 0);
    }
}

// Relief factor by height: full everywhere, except base_style 1, where it
// falls to 0.4 (~0.9 mm proud) over the bottom 24 mm.
relief_fade = 24;
function relief_at(z) = base_style != 1 ? 1
    : min(1, 0.4 + 0.6 * (z - z_base) / relief_fade);
// lowest row's centre above the bed
function base_row_z() = base_style == 0 ? 14 : 2.5;

// One row of scales round the axis at (r, z), tangent (dr, dz) up the
// meridian, outward normal (nr, nz); odd rows offset half a pitch.
// n0 > 0 forces the count; phi0 turns the whole row.
module scale_ring(r, z, dr, dz, nr, nz, i, len_max = 13, f = 1, n0 = 0, phi0 = 0) {
    n  = n0 > 0 ? n0 : max(5, floor(2 * PI * r / scale_pitch));
    wid = 2 * PI * r / n * 1.2;
    len = min(len_max, 1.6 * wid);
    for (k = [0:n - 1]) {
        phi = phi0 + (k + (i % 2) * 0.5) * 360 / n;
        c = cos(phi); s = sin(phi);
        multmatrix([[dr * c, -s, nr * c, r * c],
                    [dr * s,  c, nr * s, r * s],
                    [dz,      0, nz,     z    ],
                    [0, 0, 0, 1]])
            scale_local(len, wid, f);
    }
}

// Rows on the top's 45 deg cone, carrying on the ellipse rows' numbering.
module scales_cone(a, b, i0) {
    zt = z_tan(a, b);
    step = 7;
    for (j = [1:floor((apex(a, b) - zt - 6) / step)]) {
        z = zt + j * step - 3;
        scale_ring(r_pt(z, a, b), z, -sqrt(0.5), sqrt(0.5),
                   sqrt(0.5), sqrt(0.5), i0 + j);
    }
}

module bottom() {
    union() {
        shell_bottom();
        difference() {
            union() {
                // rows below the crown; tips that rise past the split keep
                // their shape and are trimmed only by the band's clearance,
                // never cut flat at the split
                intersection() {
                    // rows stop ~10 mm up: a plain foot band, where the shell
                    // leans out at ~45 deg and any scale on it overhangs
                    scales(a_lo_o, b_out, petal_th - row_deg,
                           asin((z_base + base_row_z()) / a_lo_o));
                    // scales reaching the bed stand on it, flush: cut at
                    // z_base + 0.6 they would leave a ledge over air
                    translate([-200, -200, z_base]) cube([400, 400, 200]);
                }
                petals();
                bottom_dots();
            }
            band_keepout();   // nothing may reach the top's band
        }
    }
}

// The top's first row sits right on the band's edge, with as many scales as
// the crown, turned so that once locked (the top turned twist_deg clockwise)
// each one sits in the notch between two petal tips. Its roots fill the
// notches above the tips. Started 8 mm above the band, it left a plain belt
// round the egg above the petals (user, 2026-12-16).
top_row0_up = 4;   // first row's centre above the band's return
top_th0 = asin((band_h + band_inset + top_row0_up) / a_hi_o);
top_th1 = asin(t_tan(a_hi_o, b_out)) - 2;

module top() {
    union() {
        shell_top();
        difference() {
            intersection() {
                union() {   // intersection() takes every child: rows grouped first
                    scales(a_hi_o, b_out, top_th0, top_th1,
                           n0 = crown_n, phi0 = twist_deg);
                    scales_cone(a_hi_o, b_out,
                                floor((top_th1 - top_th0) / row_deg));
                }
                translate([-200, -200, 0]) cube([400, 400, 200]);   // the lowest scales stand on the bed
            }
            // the first row's roots must not stand on the band: the petals
            // slide past it. Above the band the cut flares out at 50 deg, so
            // the clipped roots get a chamfered underside: a flat cut left
            // 64 mm2 of ledge facing the bed (the top prints rim-down).
            let(zt = band_h + band_inset + 0.01)
            rotate_extrude() polygon(concat(
                [for (i = [0:40]) let(z = -0.01 + (zt + 0.01) * i / 40)
                    [r_band(z), z]],
                [[r_band(zt) + 10, zt + 12], [b_out + 30, zt + 12],
                 [b_out + 30, -0.01]]));
        }
    }
}

if (half == 0) translate([0, 0, -z_base]) bottom();
else top();

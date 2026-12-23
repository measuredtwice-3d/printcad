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

// ---- size. The first print (inner radius 51, lengths 72 / 84, 4.4 mm
// shell) had room all round the dragon: the user asked for 1.5 mm off the
// radius, the lengths scaled to match, and a thinner shell to save filament
// and time (2026-12-17). The shell is joint_wall thick round the split, where
// the collar, socket and lock slots are cut, exactly as printed; wall
// everywhere else, the difference taken from the inside.
egg_k      = 49.5 / 51;          // the 1.5 mm, as a scale on the first print
joint_wall = 4.4;
wall       = 3.2;
b_j    = 51 * egg_k;             // inner radius at the joint -> 99 mm across
b_out  = b_j + joint_wall;       // outer radius at the equator
a_lo_o = 72 * egg_k + joint_wall;    // outer semi-lengths below / above
a_hi_o = 84 * egg_k + joint_wall;    // the split (pointier top)

// cavity (inner ellipsoid halves, split at the equator)
b_in = b_out - wall;
a_lo = a_lo_o - wall;
a_hi = a_hi_o - wall;

// The joint ring: from the split, the cavity stays at b_j for joint_lo below
// (bottom) / joint_hi above (top), then opens out at 45 deg to the thin
// shell, so neither half has a ledge to print in the air.
joint_lo = 1;
module joint_keep_bottom() {
    rotate_extrude() polygon([[b_j, 0.02], [b_j, -joint_lo],
        [b_j + 10, -joint_lo - 10], [b_out + 5, -joint_lo - 10], [b_out + 5, 0.02]]);
}
module joint_keep_top(zj) {
    rotate_extrude() polygon([[b_j, -0.02], [b_j, zj],
        [b_j + 10, zj + 10], [b_out + 5, zj + 10], [b_out + 5, -0.02]]);
}

// ---- flat base under the bottom half
base_r = 34;        // the shell's slope here is just under 45 deg
z_base = -a_lo_o * sqrt(1 - pow(base_r / b_out, 2));   // ~ -57.6
floor_t = 2.4;
z_floor = z_base + floor_t;

// ---- joint: collar on the bottom, socket in the top
collar_t   = 2.0;   // five lines on a 0.4 nozzle
collar_h   = 8;
fit_clear  = 0.25;  // radial: a snug slip fit
socket_h   = collar_h + 0.3;
// The collar sits 1.5 mm inside the cavity wall so the top keeps a real wall
// behind the twist-lock slots (1.8 mm) with its rim set back for the petals.
// Opening 96 mm: the dragon sat 1.5-2 mm inside the first print's 99 mm
// opening, but it squeezes narrower (user, 2026-12-17).
r_collar_i = b_j - 1.5;
r_collar_o = r_collar_i + collar_t;
r_socket   = r_collar_o + fit_clear;
socket_roof_top = socket_h + (r_socket - b_j + 2);   // 45 deg roof, to b_j - 2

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
// on the top, the way both downloaded eggs hide the join.
// The band is the top's outside cut back to a plain cylinder up to just past
// the petal tips. The shell curves in to meet that cylinder by itself
// (z ~15), so there is no step. The first print had a 13 mm band set back
// 0.8 mm with a 45 deg return, round 12 mm petals: the band showed above the
// tips and the return read as a ring round the egg (user, 2026-12-17).
band_inset = 0.8;   // the band's set-back at the rim
band_r     = b_out - band_inset;
petal_clear = 0.4;  // radial, band to the petals' inner face
petal_up   = 16;    // petal tips above the split (the crown's teardrop is
                    // near its longest: len_max is 1.6 x its width, ~20 mm)
splay_deg  = 6;     // petals lean out by this from the egg's curve (user's
                    // idea, 2026-12-17): ~2 mm at the tips, room for the
                    // top's first row to stand out between them
band_top   = petal_up + 0.5;   // the top is kept inside band_lim below this
tick_h     = 6.5;   // alignment grooves run up the band this far: below the
                    // recess, behind the petals' overlap

// ---- scales
row_deg   = 6;      // meridian step between rows (~8 mm at the equator)
scale_pitch = 10.2; // circumferential pitch: 33 in the crown and the row below
                    // (10.4 on the first print's 1.5 mm wider egg)
petal_th  = -3;     // ellipse parameter of the crown row's root
scale_th  = 1.6;    // thickness of a scale
scale_lift = 1.3;   // how far the tip stands off the shell
scale_len  = 13;    // longest a scale gets (len_max); the crown's row 2 too
keel_h     = 0;     // keeled scales: the whole face rises to a crease up the
                    // middle, this much above the plain scale (0 = plain)
nested     = 0;     // 1: every row has the crown's count, so each scale sits
                    // between two of the row below all the way up; scales and
                    // row spacing shrink with the egg's girth. 0: rows count
                    // for themselves (scale_pitch), and drift out of step
nest_step  = 0.77;  // nested row spacing, as a fraction of the scale pitch
nest_end   = 10;    // nested rows on the top stop at this radius
row0_tilt  = 0;     // nested: the top's first row leans out by this from a
row0_sink  = 0;     // root sunk this deep, so its face clears the petals' limit
                    // by its own shape instead of being trimmed to it
cone_step  = 7;     // row spacing on the top's 45 deg cone
flare_out  = 10;    // band_cut's slope above the petal tips: out this far in
                    // 12 mm of height (deep scales want it gentle: at 10 they
                    // end in a ledge that reads as a ring round the egg)
cone_margin = 6;    // cone rows stop this far below the apex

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
        // cavity, overshooting the rim, less the joint ring
        difference() {
            union() {
                solid_profile(a_lo, b_in, z_floor, 0.01);
                translate([0, 0, -0.01]) cylinder(r = r_at(0.01, a_lo, b_in), h = 1);
            }
            joint_keep_bottom();
        }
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

// Outer surface of the top half on the band: the shell, cut back to band_r.
// The petals splay out by splay_deg, so the room inside them grows with
// height: band_lim(z) is the most the top may reach at height z. The top
// goes on straight down, so a point on it passes every petal height above
// where it ends up; with the petals leaning out, the tightest of those is
// the one level with it, and the limit can be a cone rather than a cylinder.
function band_lim(z) = band_r + max(0, z) * tan(splay_deg);
function r_band(z) = min(band_lim(z), r_at(z, a_hi_o, b_out));

// Everything on the top outside band_lim, from the rim to band_top: the
// petals stand round it, and the top goes on straight down and twists, so
// the whole ring has to be clear. Above band_top the cut flares out at
// 50 deg, so scale roots it clips get a chamfered underside rather than a
// flat ledge facing the bed (the top prints rim-down).
module band_cut() {
    rl = band_lim(band_top);
    rotate_extrude() polygon([
        [band_r, -0.01], [rl, band_top],
        [rl + flare_out, band_top + 12], [b_out + 30, band_top + 12],
        [b_out + 30, -0.01]]);
}

// The shell between the petal tips is sunk by recess_d, so the top's first
// row, which must stay inside band_lim there, still stands out of it in its
// own shape: the notches between the petal tips show scales, like every
// other row, not a plain band (user, 2026-12-17). It starts above the lock
// slots, behind the petals' overlap, so the wall behind the slots is as
// printed; a 45 deg ramp in at the bottom and a long fade out at the top
// leave no ledge facing the bed.
recess_d  = 0.8;
recess_z0 = 7.2;                 // above the slots' roofs (~6.6)
recess_z1 = band_top;            // full depth up to here
recess_z2 = band_top + 3;        // faded out by here
function recess_at(z) =
    z <= recess_z0 ? 0
  : z <= recess_z0 + recess_d ? z - recess_z0
  : z <= recess_z1 ? recess_d
  : z <= recess_z2 ? recess_d * (recess_z2 - z) / (recess_z2 - recess_z1)
  : 0;
module band_recess() {
    pts = [for (i = [0:80]) let(z = recess_z0 + (recess_z2 - recess_z0) * i / 80)
               [r_at(z, a_hi_o, b_out) - recess_at(z), z]];
    rotate_extrude() polygon(concat(pts,
        [[b_out + 30, recess_z2], [b_out + 30, recess_z0]]));
}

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
        // cavity less the joint ring, which runs up to the socket roof's top
        difference() {
            pointed_profile(a_hi, b_in, -0.01);
            joint_keep_top(socket_roof_top);
        }
        // socket for the collar; its roof chamfered 45 deg back to the
        // cavity so it prints without an inward ledge
        translate([0, 0, -0.01])
            rotate_extrude() polygon([
                [0, 0], [r_socket, 0], [r_socket, socket_h],
                [b_j - 2, socket_roof_top], [0, socket_roof_top]]);
        lock_slots();
        top_ticks();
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
                    tick_h, r_band(tick_h) - tick_depth);
}

// Bottom tick: a raised dot on the petal over each lug. A groove down the
// outside through the petals and scales was tried first and looked like
// damage (user, 2026-12-16).
dot_r = 1.4;
dot_out = 1.3;      // dot centre outside the shell: more for deeper scales
dot_z = 3;          // above the split, on the petals' fullest part
module bottom_dots() {
    for (k = [0:lug_n - 1]) rotate([0, 0, k * 360 / lug_n + tick_ang])
        // on the petal's face, which the splay has moved out
        translate([b_out + dot_out + (dot_z - a_lo_o * sin(petal_th)) * tan(splay_deg),
                   0, dot_z])
            sphere(r = dot_r, $fn = 24);
}

// Cut from the petals: the band's limit plus petal_clear, a cone opening
// upward at the splay angle. Not the band's own curve: the top goes on
// straight down, so its widest point (the rim) has to pass the petal tips.
// Following the curve in, the tips caught the rim on the way down
// (collision test, 5 mm3).
module band_keepout() {
    h = petal_up + 5;
    rotate_extrude() polygon([[0, 0], [band_lim(0) + petal_clear, 0],
                              [band_lim(h) + petal_clear, h], [0, h]]);
}

// The crown: two ordinary rows of scales at the bottom's rim, splayed out
// by splay_deg, the upper one's tips standing petal_up past the split. Same
// teardrop, length and half-pitch offset as every other row, so the rows
// overlap the way the rest do. History (users's eye each time):
//  - hand-shaped petals on a row cut flat at the split did not blend in
//    (2026-12-16);
//  - one row stretched to ~20 mm to reach petal_up was longer and, standing
//    free, much thicker than any other scale; the user suggested a second
//    row halfway up (2026-12-17).
// Row 1 sits on the shell, its centre below the split. Row 2 stands above
// the split on a skin that carries on from the shell at the splay angle,
// crown_skin outside the band's limit: its keel is cut back to that, so it
// is about as thick as a scale's relief, not a solid wedge.
crown_skin = 0.8;
function crown_skin_r(z) = band_lim(z) + petal_clear + crown_skin;
crown2_len = scale_len;   // the default scale length (scale_ring's len_max)
crown2_z   = petal_up - crown2_len * cos(splay_deg);   // row 2's centre
module petals() {
    a = a_lo_o; b = b_out; th = petal_th; s = splay_deg;
    r = b * cos(th); z = a * sin(th);
    tl = sqrt(pow(b * sin(th), 2) + pow(a * cos(th), 2));
    tr = -b * sin(th) / tl; tz = a * cos(th) / tl;   // up the meridian
    nr =  a * cos(th) / tl; nz = b * sin(th) / tl;   // outward normal
    // row 1: on the shell, offset half a pitch (its centre lines carry the
    // alignment dots)
    scale_ring(r, z, tr * cos(s) + nr * sin(s), tz * cos(s) + nz * sin(s),
               nr * cos(s) - tr * sin(s), nz * cos(s) - tz * sin(s),
               1, n0 = crown_n);
    // row 2: on the splayed skin, in row 1's notches
    scale_ring(crown_skin_r(crown2_z), crown2_z, sin(s), cos(s), cos(s), -sin(s),
               0, crown2_len, n0 = crown_n);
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
        // keel_h: points on the centre line above the plain face; the hull
        // draws the two sides up to them. A thin rib laid on the face was
        // tried first and read as a scratch (2026-12-22)
        if (keel_h > 0) for (q = [[0.15, scale_th * 0.6 + scale_lift * 0.15, 0.7],
                                  [0.6, scale_th * 0.5 + scale_lift * 0.6, 1],
                                  [0.97, scale_lift + 0.2, 0.5]])
            translate([len * q[0], 0, f * (q[1] + keel_h * q[2]) - 0.2]) sphere(0.2, $fn = 8);
        // root fill: fills the scale down into the shell, so nothing is left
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
module scale_ring(r, z, dr, dz, nr, nz, i, len_max = scale_len, f = 1, n0 = 0, phi0 = 0) {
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

// Nested rows (nested = 1). A row's height gives the next one's: nest_step
// pitches along the meridian, up (dir 1) or down (-1).
function nest_pitch(r) = 2 * PI * r / crown_n;
function mer(z, a, b) = z > z_tan(a, b) && z > 0 ? [-sqrt(0.5), sqrt(0.5)]
    : let(th = asin(max(-1, min(1, z / a))), v = [-b * sin(th), a * cos(th)]) v / norm(v);
function nest_next(z, a, b, dir) =
    let(r = z > 0 ? r_pt(z, a, b) : r_at(z, a, b))
    z + dir * nest_step * nest_pitch(r) * mer(z, a, b)[1];
function nest_rows(z, a, b, dir, zend) =
    (dir > 0 ? r_pt(z, a, b) < nest_end : z < zend) ? []
    : concat([z], nest_rows(nest_next(z, a, b, dir), a, b, dir, zend));
// `odd` is the first row's half-pitch offset, phi0 turns them all.
module nested_rows(a, b, zs, odd, phi0 = 0, tilt = 0, sink = 0) {
    for (i = [0:len(zs) - 1]) {
        z = zs[i];
        r = z > 0 ? r_pt(z, a, b) : r_at(z, a, b);
        t = mer(z, a, b); n = [t[1], -t[0]];
        d = i == 0 ? tilt : 0; k = i == 0 ? sink : 0;
        g = nest_pitch(r) / nest_pitch(b);
        t2 = t * cos(d) + n * sin(d); n2 = n * cos(d) - t * sin(d);
        scale_ring(r - k * n[0], z - k * n[1], t2[0], t2[1], n2[0], n2[1], i + odd,
                   len_max = scale_len * g, f = g * relief_at(z), n0 = crown_n, phi0 = phi0);
    }
}

// Rows on the top's 45 deg cone, carrying on the ellipse rows' numbering.
module scales_cone(a, b, i0) {
    zt = z_tan(a, b);
    step = cone_step;
    for (j = [1:floor((apex(a, b) - zt - cone_margin) / step)]) {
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
                    if (nested) nested_rows(a_lo_o, b_out,
                        nest_rows(nest_next(a_lo_o * sin(petal_th), a_lo_o, b_out, -1),
                                  a_lo_o, b_out, -1, z_base + base_row_z()), 0);
                    else scales(a_lo_o, b_out, petal_th - row_deg,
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
// round the egg above the petals (user, 2026-12-16). Now it nests the way
// every other row does: its bodies fill the notches and the petal tips
// reach ~4 mm past their centres. Below band_top they are held inside
// band_lim, standing out of the recessed band; above it, full height.
// Sitting higher (centre at band_top + 1.5 to + 5) it left a plain strip or
// a cut line between the tips: "there should be the shape of the next row
// of scales" (user, 2026-12-17).
top_row0_z = 12.3;   // first row's centre above the split
top_th0 = asin(top_row0_z / a_hi_o);
top_th1 = asin(t_tan(a_hi_o, b_out)) - 2;

module top() {
    difference() {
        union() {
            difference() { shell_top(); if (recess_d > 0) band_recess(); }
            intersection() {
                union() {   // intersection() takes every child: rows grouped first
                    // in the notches of the crown's row 2 once locked; row 2
                    // has no half-pitch offset, so this row takes one
                    if (nested) nested_rows(a_hi_o, b_out,
                        nest_rows(top_row0_z, a_hi_o, b_out, 1, 0), 1,
                        phi0 = twist_deg, tilt = row0_tilt, sink = row0_sink);
                    else {
                    scales(a_hi_o, b_out, top_th0, top_th1,
                           n0 = crown_n, phi0 = twist_deg + 180 / crown_n);
                    scales_cone(a_hi_o, b_out,
                                floor((top_th1 - top_th0) / row_deg));
                    }
                }
                translate([-200, -200, 0]) cube([400, 400, 200]);   // the lowest scales stand on the bed
            }
        }
        band_cut();   // the petals slide past the band: nothing may stand on it
        // a sunk first row's roots reach through the wall behind the lock:
        // clear the socket and slots again
        if (nested) {
            lock_slots();
            translate([0, 0, -0.01]) cylinder(r = r_socket, h = socket_h);
        }
    }
}

if (half == 0) translate([0, 0, -z_base]) bottom();
else top();

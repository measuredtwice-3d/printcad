# dragon_egg

A two-piece scaled egg to keep the folding-wing dragon in. Our own design,
in the style of two MakerWorld eggs the user downloaded 2026-12-16
("Dragon Egg - Large", "egg-openable-big-thinner"). Those were measured and
rejected: both are ~112 mm outside with a ~91-95 mm widest cavity and an
85-86 mm opening. They were sized for wingless dragons, to fit an A1.

## The dragon

Hand measurement by the user, wings folded under and squashed up:
**~115 mm long, ~90 mm across** ("90 mm around" read as across, not
circumference). They found it hard to measure and asked for extra room on
the length. Not calipered: see `fit` if a first print is tight.

**After the first print (2026-12-17)**, the dragon in hand: folded the way
it is stored it fits in the top half with a bit of tail in the bottom.
Standing in the bottom half it is ~141 mm tall (75 mm above the collar's
top) and sits 1.5-2 mm inside the 99 mm opening, but squeezes to ~75 mm
across, standing taller. The user judged the first egg "far too big" and
asked for 1.5 mm off the radius, the length scaled to match, and a thinner
shell to save filament and time.

**After the second print (2026-12-17, the "now" column below):** the
user said it was "looking great". The seam is hidden, and the two crown rows
and the top's first row read as continuous scales. Folded, the dragon fits in
the bottom half alone and the top is empty, so there is "quite a bit of
space". The user expects to shrink it again. That's open, and no new size
has been chosen yet.

## Size

| | first print | now |
|---|---|---|
| opening (collar inside) | 99.0 | 96.0 |
| cavity at the joint | 102 | 99 |
| cavity, widest (thin shell) | 102 | 101.4 |
| cavity length, floor to apex | 156 | 152 |
| outside, egg body | ~111 Ø | ~108 Ø (~115 over the splayed crown) |
| outside, assembled height | ~165 | ~159 |
| shell | 4.4 | 3.2, 4.4 round the joint |
| filament / time (Studio) | 154 g / 9 h 12 m | 142 g / 8 h 34 m |

Everything is the first print × 49.5/51 (`egg_k`), with the shell thinned
from the inside away from the joint. Standing, the dragon has ~11 mm to the
apex, in the narrow point; folded, plenty.

## Decisions

- **Split at the equator, collar + twist lock.** A 2.0 mm collar (five
  lines) stands 8 mm above the bottom half, set 1.5 mm inside the cavity
  wall, into an 8.3 mm socket with 0.25 mm radial clearance. Three lugs
  (12°, 1.0 mm proud, 45° flanks) drop into L slots, and the top twists 25°
  to lock. The downloaded eggs, for comparison:

  | | collar wall | above the seam | radial clearance | lock |
  |---|---|---|---|---|
  | Dragon Egg - Large | 3.0 | ~9.5 | ~0.15 | twist, lugs ~2.6 proud |
  | egg-openable-big-thinner | ~1.5 | ~7 | ~0.3 | twist, lugs ~3.3 proud |
  | ours | 2.0 | 8 | 0.25 (slots 0.3) | twist, lugs 1.0 proud |

  Our lugs are shallower because our wall is thinner: 1.8 mm of top wall
  is left behind each slot. Collision-tested (manifold, scratch script):
  it goes on straight down at the entry angle, has zero overlap from 0 to
  −25° seated, collides at +2° and −27°, collides lowering at a wrong angle,
  and once locked lifts 0.3 mm and then holds.
- **Alignment marks.** At the centre of each lug and gate (k·120° + 6°).
  On the top, a V groove up the band, 0.5 mm deep, leaving at least 1.0 mm
  behind the slot. On the bottom, a raised dot (r 1.4) on the petal 3 mm
  above the split, trimmed by the same clearance zone as the petals.
  Line them up, press down, and twist clockwise seen from above to lock.
  The band mark is a groove, not a raised tick, because a tick there would
  hit the petals as the top goes on. A groove down the outside of the
  bottom, through the petals and two scale rows, was tried first; the user
  said it looked terrible, so it became the dots.
- **Seam: a splayed two-row crown, and the top's first row nests in it.**
  The bottom's rim carries two ordinary scale rows (same teardrop, 13 mm,
  half-pitch offset), splayed out 6° (`splay_deg`); the upper row's tips
  stand 16 mm past the split. The upper row sits on a skin 0.8 mm outside
  the clearance zone, so it is about as thick as any scale's relief. Round
  them, the top's band is kept inside a cone: band_r (0.8 in from the egg
  surface) at the rim, opening out at the splay angle. The top goes on
  straight down, so a point on it passes every petal height above where it
  ends up; with the petals leaning out the tightest is level with it, so a
  cone is enough. Anything on the bottom inside that cone + 0.4 is cut.
  The top's first row (33 scales, centre 12.3 mm above the split) sits in
  the upper row's notches once locked, and the tips overlap it by ~4 mm,
  like every other row. Below 16.5 mm it stays inside the cone, standing
  out of a 0.8 mm recess in the band (from 7.2 mm, above the lock slots,
  so the wall behind them is as printed; faded out by 19.5).
  How it got here, all from the user's eye:
  - hand-shaped petals over a row cut flat at the split: didn't blend;
  - one crown row stretched to 12 mm past the split, round a 13 mm band
    with a 45° return, the top's first row 4 mm above it: printed
    2026-12-16; the band showed above the tips and the return read as a
    ring round the egg;
  - petals 16 mm, band with no step, first row just above: still a cut
    line, or a plain strip, between the tips ("there should be the shape of
    the next row of scales");
  - first row nested in a recessed band, petals splayed (the user's idea):
    the stretched 20 mm petals looked long and, standing free, thick; the
    user suggested a second row halfway up.
  The clearance is never the egg's own curve: following it inward made the
  tips catch the top's rim as it went on (5 mm³ in the collision test).
  Collision test (2026-12-17): no contact going on or through the twist,
  stops at −27° / +2°, holds once locked. (In a scratch harness that loads
  egg.scad, set `$fn = 160`; at the default the coarse socket shows a false
  0.9 mm³ overlap at each lug.)
- **Thin shell, thick joint.** 3.2 mm everywhere but the joint, where the
  cavity stays at the first print's joint radius (49.5) from 1 mm below the
  split to the socket roof's top, then opens out at 45° to the thin shell
  (an overhang on the upright bottom, none on the rim-down top). So the
  collar, socket, slots and the 1.8 mm behind them are exactly as printed.
  Slicing at 3.2 vs 2.4 everywhere: 133 g / 8 h 08 vs 122 g / 7 h 34 (from
  147 g / 8 h 52 at 4.4); the user picked thinner, 3.2 was taken as the
  safer of the two. The scale keels sink 1.8 mm, leaving 1.4 mm to the cavity.
- **Pointed top.** An elliptical dome put ~2400 mm² of >45° overhang on
  the cavity ceiling. Both downloaded eggs have the same ceiling. Here the
  profile carries on as a 45° cone once the ellipse gets flatter than that,
  inside and out. That gives the point, +16 mm height, and a ceiling that
  prints unsupported.
- **Scales** are flattened teardrops with a keel down into the shell. Without
  the keel, the gaps under lifted tips left 100+ trapped zero-volume voids.
  The roots fair back into the shell, so nothing curls under.
- **Base: shallow scales to the bed** (`base_style = 1` in part.json).
  Scale relief fades to 0.4× (~0.9 mm proud) over the bottom 24 mm, the
  way Dragon Egg - Large does it. Three were rendered (process/03):
  plain band 221 mm² steep, shallow 170 mm², full 361 mm² with 129 mm² at
  60–70°. The user couldn't see a difference between shallow and full, so
  shallow it is. Scales reaching the bed are cut flush at the bed: cut
  0.6 mm above it, they would leave a ledge over air.
- Flat base Ø68 for the bed and for standing the egg up.

## The check

- **WARN overhang ~159 mm² / support agreement:** ~150 mm² on the roots
  of the shallow scales 2–3.5 mm above the bed (as on the first print,
  which needed no supports), ~3 mm² on the crown, and ~4 mm² of
  tessellation where the top's cavity turns into its 45° cone. The roots are ≤1 mm proud and sit
  right on the first layers. It prints unsupported in PLA; supports would scar every scale above them.
- The narrow-openings WARN from the dots (petal creases at seam + 3) went
  away when the crown became a real scale row and the pitch moved to 10.4
  (10.2 on the smaller egg, to keep 33 = 3 × 11 round the crown).
- The openings spec counts 3 at the collar: the crown's upper row overlaps
  into a closed ring there (~108), besides the 96 mm collar and the top.

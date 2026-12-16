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

## Size

| | mm |
|---|---|
| cavity, widest (equator) | 102 |
| opening (collar inside) | 99.0 |
| cavity length, floor to apex | 156 |
| outside, assembled | ~115 Ø × 165 (bottom 60 + top 104) |

A round-ended 115 × 90 blob clears the cavity by 4.5 mm (tightest at the collar). One that shape up
to ~125 mm long still fits, and an egg-shaped one up to ~130 mm. That was
checked against the profile numerically, not assumed.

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
- **Seam hidden the downloaded eggs' way.** The bottom's top row of
  scales is stretched into a crown that rises 12 mm past the split, round a
  plain band on the top's rim set back 0.8 mm (13 mm tall, 45° return).
  The crown is an ordinary scale row (same teardrop, same row spacing,
  half-pitch offset), and the rows below keep their tips. Nothing is cut
  flat at the split: anything rising past it is trimmed only by the band's
  clearance, a straight cylinder at the band's rim radius + 0.4. The first
  version had hand-shaped petals over a row sliced flat at the split, and
  the user saw it didn't blend. The clearance is a cylinder, not the egg's
  curve, because following the curve inward made the tips catch the top's
  rim as it went on (5 mm³ in the collision test). The downloaded eggs'
  petals flare outward for the same reason.
- **The top's first scale row sits on the band's edge** (centre 4 mm
  above the band's return), with 33 scales, as many as the crown. It is
  turned so that, once locked (top twisted 25°), each scale sits in the
  notch between two petal tips. The rows used to start 8 mm higher, and
  the assembled egg had a plain belt above the petals; the user spotted it
  in the slicer before the first print (2026-12-16). Where the roots reach
  the band they are cut by a 50° flare, not flat: a flat cut left 64 mm²
  of ledge facing the bed. Collision test redone: still no contact going on
  or twisting to lock, and it stops at −27° / +2°. (In a scratch harness
  that loads egg.scad with `use <>`, set `$fn = 160`. It is not inherited,
  and the coarse socket shows a false 0.9 mm³ overlap at each lug.)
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

- **WARN overhang 166 mm² / support agreement:** 69 mm² at 50–55° and
  80 mm² at 55–60°, on the roots of the shallow scales 2–3.5 mm above the
  bed, plus 17 mm² at 60–70° there and ~2 mm² on the crown, all on the
  bottom half; the top has none. The roots are ≤1 mm proud and sit
  right on the first layers. It prints unsupported in PLA; supports would scar every scale above them.
- The narrow-openings WARN from the dots (petal creases at seam + 3) went
  away when the crown became a real scale row and the pitch moved to 10.4.

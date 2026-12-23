# dragon_egg: how it was made

A two-piece scaled egg to hold a print-in-place folding-wing dragon,
designed in one conversation between a maker and Claude through printcad.
Each step below gives the prompt that drove it (quoted as typed), what was
measured, and what changed. Renders are numbered in order. Only steps from
the crown fix onward have a saved render: versioning started there.

## 1. Look for an existing model

> I need to find a dragon egg model that will fit our new folding wing
> dragon, its hard to measure but I think somthing with an internal space
> like 115x90 mm will work.

MakerWorld searches turned up several candidates (threaded, captive,
"fits 30 cm dragon"). MakerWorld blocks automated page reads, so no
cavity sizes could be confirmed. Claude asked for a download to measure.

## 2. Measure the downloads, then design our own

> when squished up and the wings folded undneath itseld it comes to like
> 115 long 90mm around the dragon, it might be worth doing a bit more
> headroom on the length [...] I have downloaded two models if you want to
> check and if they are not suitable make your own using the style from
> those models.

> most of these seem to be made for the wingless dragons [...] some are
> made to fit on the smaller A1 but we have more space on the PS2

Both downloaded eggs, sectioned every few mm: ~112 mm outside, a 91–95 mm
widest cavity, an 85 mm opening. A 90 mm dragon cannot get in. Our own
egg: 102 mm cavity, 156 mm long, rows of teardrop scales, split at the
equator.

What the checks caught on the way:
- **112 disconnected bodies:** zero-volume voids trapped under lifted scale
  tips. Fixed with a keel that fills each scale down into the shell.
- **~2400 mm² of steep overhang** on the inside of the domed top. The top
  became a 45° point instead: it prints unsupported and gives the egg its
  shape.
- **A bare top half:** the scale rows had gone into one `intersection()`,
  which keeps only where they overlap.

## 3. Compare the joint with the downloads

> how does your collar fit compared to the ones I downloaded and do you use
> the same method of hiding the seam as the other eggs which seem to have
> scales that grow above the seam line?

| | collar wall | above the seam | clearance | lock |
|---|---|---|---|---|
| Dragon Egg – Large | 3.0 | ~9.5 | ~0.15 | twist |
| egg-openable-big-thinner | ~1.5 | ~7 | ~0.3 | twist |
| ours then | 2.0 | 8 | 0.25 | none |

Both downloads hide the seam with petals that rise past it, standing
around a plain band set back on the top's rim.

## 4. Twist lock and petals

> yes

Three lugs, L slots, 25° twist. A collision test (both halves as meshes,
swept through twist and lift) found the petal tips catching the top's rim
on the way down: 5 mm³ of overlap. The petals' inner face was changed to
a straight cylinder. The test was proved by nudging: it collides at 2°
past either end of the twist.

## 5. Is it long enough? Alignment marks

> Is it tall enough if I have been rough with my 115 measurement?

The egg narrows at both ends, so the answer depends on the dragon's
shape. For 90 mm wide: egg-shaped up to ~141 mm long, round-ended
~131 mm, squarish ~112 mm.

> the bulk of the dragon the 90 cm is in the middle and its drastically
> narrower above and below the wing section

So it fits with room to spare. Grooves were added on the top's band over
each gate, and through the bottom's petals and scales over each lug.

> The inner groove is fine but the one on the outside of the scale looks
> terrible

> can you just add dots on the part of the scale

The outer groove became a raised dot on the petal.

## 6. The crown should blend in

> our petals designed to hide the seam do not seem to blend into the row
> below like all the other scales do [...] perhaps you have cut the top off
> the row below your petals which ruins the look.

That was the cause: the row below was sliced flat at the seam. The crown
is now an ordinary scale row, stretched upward. Nothing is cut flat, and
anything past the seam is trimmed only by the band's clearance.

![crown is a scale row](01-crown-is-a-scale-row.png)

## 7. Marks on the petal centre lines

> could we have the dots in the center line of the petals and change the L
> gates behind to line up with the dots, people naturally will use the peak
> of the petal to line it up

The crown had 34 petals, which three gates 120° apart cannot share. The
scale pitch went from 10 to 10.4 mm, giving 33 = 3 × 11. Lugs, gates,
grooves and dots now all sit on a petal's centre line, checked on the
mesh (petal tips at 5.4°, 125.4°, 245.5°; lugs at 5.5°, 125.5°, 245.6°).

![marks on petal centre lines](02-marks-on-petal-centre-lines.png)

## 8. Scales down to the base?

> do the other eggs have scales down to the base, I notice ours do not.

Measured: the Large egg runs shallow scales (1–1.7 mm) to the bed, the
thinner egg full scales (6–9 mm), ours a plain 14 mm band. Two options:

| base | steep overhang | worst |
|---|---|---|
| plain band | 221 mm² | 45–55° |
| shallow scales to the bed | 170 mm² | mostly 50–60° |
| full scales to the bed | 361 mm² | 129 mm² at 60–70° |

![base options close up](03-base-options-closeup.png)
![shallow](03a-option-shallow-scales-to-base.png)
![full](03b-option-full-scales-to-base.png)

> Couldn't actually see a difference between the full scales or shallow
> scales.

So shallow: the same look, half the overhang of full scales, and less
than the old plain band. The scales now run to the bed, fading to ~0.9 mm
of relief at the bottom.

![shallow scales to the base](04-shallow-scales-to-base.png)

## 9. A gap above the band

Spotted in the slicer, on the top half, before the first print:

> just above that collar, it looks like there is a blank space, like a flat
> space that should have scale. So I'm worried that if we put the two halves
> together, the bottom petals might not cover up the space there. So it might
> need another like half row of scales generating on the top half of the egg.

Rendered assembled and locked, the worry was right. The top's first row
started 8 mm above the band, but the petal tips reach only 12 mm past the
seam. That left a plain belt round the egg, plus the band showing in the
notches between the petal tips.

The first row now sits 4 mm above the band's return. It has 33 scales, as
many as the crown, turned by the 25° twist so that each one sits in a notch
between two petal tips once the top is locked. A first try at 6 mm barely
changed the look. At 2 mm the roots were cut flat at the band and looked
square. The cut at the band's edge flares out at 50°. Cut flat, it left
64 mm² of ledge facing the bed, since the top prints rim-down. Now the top
half has no overhang at all.

The collision test was run again: no contact on the way down or through
the twist, and it stops at −27° and +2°, as before. (A scratch harness that
loads `egg.scad` with `use <>` must set `$fn = 160`. It is not inherited,
and the coarse socket shows a false 0.9 mm³ overlap at each lug.)

![the top's first row fills the seam](05-top-first-row-fills-the-seam.png)

## 10. After the first print: the seam, the size, the shell

Printed in SUNLU silk tri-colour, both halves.

> It's finally printed, it looks good, but I'm seeing a few things that I
> want fixed on it, mainly around the size of the collar or adding more
> scales in, as it's not really hiding the join.

From the user's photos: the petal tips stopped 2–3 mm short of the top's
scales, a plain strip of band showed between them, and the band's 45°
return read as a ring round the egg.

**Size.** The dragon, standing in the bottom half, reached 75 mm above the
collar (~141 mm tall), sat 1.5–2 mm inside the 99 mm opening, and squeezed
to ~75 mm across.

> I want to make the changes by bringing the radius in by 1.5 mm

> if we shrink the radius to make it a tighter fit shouldn't the height
> scale down too

Everything scaled by 49.5/51: opening 96, cavity 152 long (from 156).

**Seam**, in four tries, each judged from a render of the closed egg:

1. Petals to 16 mm, the band with no step, the top's first row just above:
   a cut line across the first row, or a plain strip.
   > there should be the shape of the next row of scales, even if you
   > don't see it
2. First row lowered into the notches, the band recessed 0.8 mm round it,
   so its scales stand out while staying clear of the petals.
   > If needs be, you can splay the green row out a little bit
3. Petals splayed 6°: the clearance becomes a cone, and the first row
   gets real relief as it rises. But the one stretched petal row was now
   ~20 mm long and, standing free, thick.
   > It might make sense to put on another faux row of scales halfway up
4. Two ordinary 13 mm rows, both splayed, the upper one on a thin skin.
   The spacing is even from base to point.

**Shell.**
> would it also be possible to make the egg a little thinner, it used a
> lot of filament and print time.

Sliced: the shell's surfaces print solid and the inside sparse, so most
filament is walls and scales. 3.2 mm saves ~10%, 2.4 mm ~17%. The shell is
3.2 mm except round the joint, which stays 4.4 so the collar, socket and
lock are as printed. Result: 142 g / 8 h 34 m, from 154 g / 9 h 12 m.

Collision test rerun after every step: it goes on straight down, twists
25° to lock, holds, and stops 2° past either end.

![two-row crown, first row nested](06-two-row-crown-nests.png)

## 11. The second print

Printed 2026-12-17 in the same SUNLU silk tri-colour.

> New egg finished and looking great, still looks like we have quite a bit
> of space, we can probably shrink it a bit more

From the user's photos:

- **Seam.** The two splayed crown rows run straight into the top's first
  row, which sits between their tips. There's no band and no ring line, so
  the join reads as more scales.
- **Fit.** Folded the way it's stored, the dragon now lies in the bottom
  half alone (after the first print it filled the top half, with a bit of
  tail in the bottom). The top goes on over nothing.
- **Next.** Shrink again. Nothing has changed yet. The lock, socket and
  1.8 mm behind the slots scale with `egg_k`, so the collision test has to
  be rerun after any change.

## 12. The third print: a bigger egg, deeper scales

Printed 2026-12-23 in SUNLU silk tri-colour, for a different dragon: a crystal
dragon printed at 110%. The part below isn't in this repo as an example, but it
is `egg.scad` with parameters only.

> It almost fits in the very first egg that we made before we shrunk it, the
> tail curve up very well but the front leg and head do need a larger egg.

- **Size.** `egg_k` 1.15: the first print + 15%. Opening ~114 mm, 187 mm tall
  closed. The lock and collar keep their own dimensions.
- **Rows.** `nested`: every row has the crown's 21 scales, each between two of
  the row below. Before, rows counted for themselves and drifted out of step,
  and the gap at the join was 19 mm against 11-17 elsewhere.
- **Scales.** Deeper and fewer (`scale_pitch` 18.3), with thin edges rising to a
  crease (`keel_h`). A thin rib read as a scratch; height added on top looked
  chunky.
- **Checks.** No overlap going on or turning to lock, and it holds when pulled.
  Sinking the top's first row had put scale roots in the lock slots (19 mm³);
  `egg.scad` now clears the slots again.
- **Print.** 0.24 mm layers, outer wall 60 mm/s, flow cap 16 mm³/s, 15%
  lightning infill, 230 °C: 6 h 23 m and 158 g as sliced.

> The print came out fantastically, I think this is the best shine we have had
> so far and the dragon fits in the egg too!

![third print](../../../docs/images/dragon-egg/third-print-photos.jpg)

Parameters for both halves (`half` 0 is the bottom, 1 the top; the bottom also
takes `base_style` 1):

```json
{"egg_k": 1.15, "base_r": 39.5, "scale_pitch": 18.3, "scale_len": 23,
 "row_deg": 10, "scale_lift": 2.4, "scale_th": 1.2, "keel_h": 1.0,
 "nested": 1, "row0_tilt": 4, "row0_sink": 1.2, "petal_up": 23,
 "petal_th": -9.2, "top_row0_z": 14.4, "splay_deg": 3, "flare_out": 2,
 "recess_d": 0, "cone_step": 12, "cone_margin": 16, "dot_out": 4.1}
```

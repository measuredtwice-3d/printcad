---
name: fit
description: Getting a printed part to fit a real object and a real hand: gauge prints and the rules tying a gauge to its part, shared source for parts that must match, calipers over photos, tracing outlines, measured profiles, finger purchase and seat clearances. Use when a part mates with, holds or locates a real object, when planning a gauge, or when a measurement is ambiguous.
---

# Fitting real objects and real hands

## Parts that must match, and gauges

**A fix found in one part is swept across every part that shares the code, and
two parts carrying a "must match" comment must share a file instead.** A
rotated-extrude axis bug was found and fixed in `ws2812_jig` and never carried
back to `ws2812_gauge`, which shipped as a solid block with zero slots in it.
The shared geometry now lives in `libs/ws2812_slot.scad` and both parts include
it; `./cad check` WARNs when a part and its gauge share no source file, and
WARNs on `duplicate module` when any two parts define the same module body —
not just a gauge pair. The desiccant family shipped one slot field three times,
each copy under a "MUST MATCH" comment, because the gauge rule only ever
compared a part with its own gauge and three siblings sat outside it.

**A gauge includes the same source as its part and declares the same feature
kinds in its spec.** `libs/jot_bot.scad`, `libs/ws2812_slot.scad` and a part's
generated `object.scad` are the pattern — the gauge includes the *part's* file,
so the two cannot test different geometry. `./cad check` WARNs on a >50 g part
that declares `fits`/`retains`/`slots` with no gauge sibling (paired by name
stem: `micro_tray`/`micro_gauge`, `jot_holder`/`jot_gauge`), on a gauge
that shares no source with its part, and on a gauge whose spec omits a feature
kind the part declares. That last one is the very first gauge on this project,
which put its test wall on the closed end of a slot and would have validated
nothing.

## Getting a part to fit a real object

Learned the expensive way, on a part with a hard deadline.

**Print a gauge before a long print.** A 13 g, ten-minute slice of the critical
feature catches fit problems that would otherwise surface 85 g in. Check that the
gauge actually exercises the risky feature — the first one written here put its test
wall on the closed end of a slot and would have validated nothing.

**Photos give you shape and questions. Calipers give you numbers.** A cutout read as
"8–9 mm" from a reference photo measured 24.8 mm. Acting on the photo estimate would
have left an unfiltered hole through the middle of a solar filter. Use photos to work
out what to ask about; never let one drive a dimension.

**A caliper that wasn't zeroed is wrong by the same amount on every reading**
(outside jaws, inside jaws, depth rod), so when one number turns out wrong,
the rest from that session are suspect too. The cheap cross-check is the
photos' proportions: they can't give a size, but a ratio between two calipered
numbers that the photo contradicts is a question to ask before the gauge.
`wreath_hanger`'s first gauge was built on 11.2 / 14.3 for faces that were
26 / 30; the photo ratio already disagreed (2026-12-13).

**Trace for shape, caliper for size.** A photo read a microscope's base as
circular; calipers said oval. Modelled as a true ellipse it was still wrong — a
diagonal caliper read 119.5 mm where the ellipse implied 125.7, so the real base
is flattened and the model was ~6 mm tight across the corners. So: pencil-trace
the outline on paper, `./cad trace <image> --hull --stretch-to W,D` (the hull
because a pencil trace of a convex object wobbles inward; `--stretch-to` scales
each axis so the extents match the calipers), and caliper both axes **and a
diagonal**. `--overlay` writes the outline over the source image so you can see
whether it landed.

**Record the profile at three heights minimum, in `object.json`.** Two numbers
are a straight line, and the line is what the microscope fell through. Height
above the object's contact face, width, depth — measured, not interpolated.

**A chamfer quoted as "1 inch" is a length, not a height.** Read as the flare
height it gave 14.7° where the real chamfer is 32.8° and finished by 10 mm. Say
which you are reading it as before cutting anything — the same habit that turned
"the gap" from a standoff into a lateral distance in one line instead of after a
reprint.

**Check the outside too.** The inner opening being right proves nothing about the
outer wall. `micro_gauge`'s funnel sectioned perfectly correct at every level and
the foot ring around it, sized off the wrong profile, overhung the bed — a
side-on look at the slicer preview caught in seconds what every inner-feature
measurement missed. `bed skirt` and `orientation` are the outside's checks; a
side-on `./cad probe --section` is how you look at it yourself.

**Absorb unknowns into tolerance rather than chasing them.** A window sized to clear
any aperture spacing from 60–73 mm meant that measurement never had to be taken at
all. Cheaper than a round trip and more robust than a precise number.

**Get it against the real object early.** Three separate failures on that part — a
folded arm levering the card out, the rim bridging on brow and nose, the card
floating in an oversized slot — were invisible in CAD and obvious within seconds of a
physical test. A prototype print is not wasted time.

**When the user proposes a mechanism, take it seriously.** "Should it be a slot all
the way through", "goggles are taller at the sides", "will my nose be in the way" —
each was right, and each produced better geometry than what it replaced.

**Say how you are reading an ambiguous measurement before acting on it.** One number
described as "the gap" was nearly taken as a standoff when it was a lateral distance.
Naming the interpretation got it corrected in one line instead of after a reprint.

**Under a deadline, make the fallback safe before attempting the upgrade.** Finish
and test the working version first, then spend the remaining time on the better one.

## Fit for the hand

A part can be dimensionally perfect and still be one you cannot use.

- **Anything lifted out needs a finger purchase.** A 2.8 mm card standing on
  edge in a 4.8 mm slot cannot be pinched out, however deep the slot is correct.
- **A card leaning on a plinth needs 25–30 mm of plinth**, not 8. Eight
  millimetres left 90 mm of card cantilevered off a stub.
- **A finger notch is sized at fingertip depth, not at the rim.** A V tapering
  to a point is 17 mm wide where you cannot reach and nothing where you can;
  parallel sides, 25 mm, are what a finger actually gets into.
- **0.1 mm total clearance on a 60 mm plate is a jam, not a fit.** A 59.5 mm
  plate in a 59.6 mm seat does not go in; 59.0 mm does.
- **A locating seat for a real object gets +1.0 mm per side.** Tight enough to
  be "correct" is how `micro_tray` v1 became scrap.
- **...but not between two faces the part rests on.** A hanger stepping over a
  door top rests on two surfaces 20 mm apart. Play in that step lifts one span
  off its surface: 21 for 20 floated the upper span 1 mm and put 3.2 mm under
  the frame instead of 2.2 (`parts/wreath_hanger`, 2026-12-13). Play goes
  where it's room around the object, not into a stack of resting faces.

Clearance numbers for holes and mating printed parts are in the `fdm-design` skill.

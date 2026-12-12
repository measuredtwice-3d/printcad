---
paths:
  - "**/*.scad"
---

# OpenSCAD traps

Most remixes live here, and every line below shipped.

- **File-scope assignments hoist, but they evaluate in file order.** A variable
  *derived* from one declared below it is `undef`, and every feature built on it
  collapses silently — `jot_holder` v4 built and passed with most of itself
  missing. A bare forward reference is fine; it is the derivation that breaks.
  `./cad build` now fails on the warning rather than printing it.
- **A millimetre offset is `offset(r=)`, never a number added to `scale()`.**
  Scaling a long, narrow outline by a factor that gives the right offset on the
  short axis gives the wrong one on the long axis; `micro_gauge`'s wall collapsed
  to nothing along it.
- **After `rotate([0,90,0])` the profile's first coordinate is world Z**, not Y.
  Written the intuitive way round, every cut lands outside the material —
  `ws2812_gauge` shipped as a solid block with zero slots. Use
  `channel_along_x`/`channel_along_y`, where the transposition lives once.
- **An overshoot belongs in a parallel cap, never inside a taper.** Widening a V
  to its mouth width *above* the part dilutes the slope: 1.60 mm asked for,
  0.64 mm delivered at the top face, a 2.5× error that every integrity check
  passed. That is what `vslot_profile`'s six points are for.
- **Never cut or union flush to a face of an imported mesh.** Use `box(grow=)`
  and overshoot every axis you are not clipping in. A shave landing exactly on
  the deck plane opened 48 boundary edges twice on `ws2812_jig`; a fill flush in
  x left the hairline sliver on `upper_stretcher` that the hole-margin check
  found much later.
- **A loft is a `hull()` of thin slices, and its sections must be offset
  *outward* for wall thickness, not scaled.** Same reason as `offset(r=)` above,
  one dimension up.
- **Small-scale grooves make inverted shells.** A tab-keying groove left 8 of
  them at every offset tried. Declare `"bodies": 1` so it FAILs instead of
  warning.
- **`projection(cut=true)` is the honest way to lift a silhouette from a mesh** —
  the actual cross-section at a height, rather than an outline you drew to look
  like one.

## printcad's own primitives

**Cut with the primitives in `libs/printcad.scad`, not hand-rolled slabs.** Every
module there exists because the hand-written version shipped a defect, and the
comment above each one names it: `box(lo, hi, grow=)` is a cube by corners with
per-axis overshoot; `shave_above(z, size)` removes everything above a plane
without ever reaching below it; `channel_along_x`/`_y` sweep a `(width, height)`
profile with the axis transposition in exactly one place; `vslot_along_x` keeps
its overshoot in a parallel cap outside the taper; `engrave_label` cuts text into
a face with the mirror on the correct side. BOSL2 is not wrapped — use it directly
for rounding, threads and attachment.

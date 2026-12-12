---
name: remix
description: Remixing a downloaded .3mf/.stl into a printcad part: ./cad new --remix, ref_bounds.scad, check-ref and Bambu Studio repair, measuring with ./cad probe, overshoot-and-trim, rebuild-as-code vs keep-the-mesh, never scaling the reference. Use whenever a part starts from someone else's model.
---

# Remixing an existing model

Starting from someone else's model (a downloaded `.3mf`/`.stl`) rather than a blank
part is a different workflow, not a shortcut on the usual one — it still ends at
`parts/<name>/`, going through `./cad`, same as anything else.

**Start with `./cad new <name> --remix <file>`.** It refuses a reference that is
not watertight (`--force` overrides, and the part will not print), bakes the mesh
to `parts/<name>/reference.stl` so trimesh and OpenSCAD's `import()` agree — an
STL carries no transform, a repaired 3MF often does — and writes
`ref_bounds.scad`, a `part.scad` that already imports it, `spec.json`,
`print.json`, and a `NOTES.md` whose measurement table was taken from the mesh
rather than estimated from a render.

**Never write a bound by hand.** `ref_bounds.scad` is generated at `repr(float)`
precision as `ref_x0..ref_z1` plus a `reference()` module that lands the mesh's
minimum corner on the origin — one name for the envelope everywhere, so a remix
never re-derives it or invents a fourth wrapper for the same `import()`. A remix
clips and subtracts against that envelope, so a bound rounded to 2 dp puts the cut
planes microns off the real walls and OpenSCAD bridges the sliver with degenerate
triangles: writing `91.72` for a true `91.71629333` cost three rebuilds on
`parts/upper_stretcher`. The generator makes that paste impossible.
`./cad check-ref <path> --emit` prints the same block for a mesh you are not
scaffolding.

**Check `./cad check-ref <path>` before importing anything.** A model downloaded
from the wild is often not watertight — a microscopic export artefact, not a design
flaw. If it fails, the fix is **Bambu Studio's repair** (open the file, let it
auto-repair or right-click → Fix Model Errors, save back to the same path), not
hand-patching triangles in trimesh — that was tried once on this project and Bambu
Studio's repair fixed in one click what trimesh's own repair functions could not.

**Measure it with `./cad probe`, not a scratchpad script.** Every mode replaces a
script that was written, used once and thrown away, so the next question started
from nothing. `--section z=a..b` gives every interior ring at a height with its
size, centroid and margin to the outer wall; `--scan axis=x at=.. z=..` gives void
runs across the part; `--scan-top` answers "is the channel filled"; `--map z=..
--box ..` prints an ASCII containment map from +Z; `--widths z=..` reports the
narrowest void and solid run, which is how you know an engraving will print at a
0.4 mm nozzle; `--bodies` and `--points` and `--meta` (a 3MF's plates, objects and
print settings) do what they say. All of it in model coordinates, `--json` for
machine use.

**Cut with the primitives in `libs/printcad.scad`, not hand-rolled slabs.** Every
module there exists because the hand-written version shipped a defect, and the
comment above each one names it: `box(lo, hi, grow=)` is a cube by corners with
per-axis overshoot; `shave_above(z, size)` removes everything above a plane
without ever reaching below it; `channel_along_x`/`_y` sweep a `(width, height)`
profile with the axis transposition in exactly one place; `vslot_along_x` keeps
its overshoot in a parallel cap outside the taper; `engrave_label` cuts text into
a face with the mirror on the correct side. BOSL2 is not wrapped — use it directly
for rounding, threads and attachment.

**Never union a fill flush against a reference's own face — overshoot and trim.**
Mesh CSG resolves coincident faces unreliably. Build the added material past the
edge with `box(grow=)`, then remove the excess with a separate `difference()`,
which cuts a fresh face instead of merging onto an existing one. Overshoot in
*every* axis you are not clipping in: `upper_stretcher`'s channel fill was flush
in x, and the hairline sliver it left was only found much later, by the
hole-margin check.

**A watertight mesh is not proof of a good one.** `./cad check` drops degenerate
triangles *before* judging integrity, exactly as a slicer does — so it correctly
reported 6 boundary edges on a mesh that plain `trimesh.is_watertight` called
closed, because zero-area slivers were papering over the hole. When a hand-rolled
trimesh check disagrees with `./cad check`, `./cad check` is right.

**Decide rebuild-as-code vs. keep-the-mesh before writing anything.** If the shape
is simple enough to describe (mostly boxes, slots, dividers), rebuilding it as
parametric `part.py`/`part.scad` is worth it — you can tune dimensions precisely and
adjust it by describing the change rather than re-sourcing a model. If the value is
in geometry too fussy to reproduce faithfully (organic detail, an embossed logo,
hand-sculpted curves), keep the original mesh untouched and only add or subtract
material around it — mesh boolean ops on an `import()`ed reference are OpenSCAD/BOSL2
territory, not build123d's.

**Never scale a reference mesh to force a size fit.** Scaling shrinks functional
features along with the footprint — a card slot sized for a real cartridge, or an
embossed logo's relief depth and line width, both degrade or stop fitting/printing
correctly. If the mesh doesn't land on a clean size (a gridfinity `42n − 0.5`
footprint, a target envelope), resize the *thing you're adding* — a base, a frame,
a riser — around the untouched mesh instead.

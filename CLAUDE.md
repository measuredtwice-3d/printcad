# printcad

Turning ideas into printable parts, on a Bambu P2S with AMS. Claude writes the model as
code; the pipeline measures it and renders it; Claude reads the measurements and iterates.
Slicing and printing happen in Bambu Studio by hand — this project stops at a good 3MF.

The lessons below name the parts they were learned on (`micro_tray`, `spirit_box`,
the desiccant family, `ws2812_jig` and others). Those parts are not in this
repository, only the tool and a few worked examples are, but every lesson
stands: read a part name as "a part where this went wrong".

## The loop

```bash
./cad all <part>          # build -> check -> render
./cad build <part>        # source -> out/<part>/part.3mf (geometry + print settings)
./cad check <part>        # -> out/<part>/report.json, printability verdict on stdout
./cad view <part>         # -> out/<part>/views.png: two isometrics, front, top, in filament colours
./cad show <part>         # push to the OCP CAD Viewer panel: high-res, sectioned, cropped
./cad web [part]          # browser viewer of the built 3MF: filament colours, plates,
                          #   sections, measuring, WARN locations; reloads on every build
./cad check-ref <path>    # is a reference mesh watertight enough to import into a part?
./cad new <name>          # scaffold parts/<name>/; --remix <mesh> starts from a download
./cad probe <part>        # measure a built part: sections, scans, containment maps
./cad fins <part>         # breakaway support fins for a tilted part -> fins.stl
./cad trace <image>       # pencil trace or line art -> an OpenSCAD polygon
./cad sweep               # check every part, diff against tests/baseline.json
./cad list                # what parts exist
./cad --timing <cmd>      # where the seconds went (also PRINTCAD_TIMING=1)
```

**Every part lives at `parts/<name>/`, worked through `./cad`.** Before writing any
geometry code, run `./cad list` — it is cheap, confirms you are in the repo root,
and shows whether the part already exists. If `parts/<name>/` does not exist, create
it with `part.py` or `part.scad` before writing a single line of geometry. Never
build a part as a standalone script in the scratchpad: outside `./cad build`,
`emit()` never fires, so nothing reaches the OCP CAD Viewer panel or `out/<name>/`,
and there is no `part.3mf` to hand the user for Bambu Studio. Loose exploration
(trying a profile, plotting a curve) is fine in the scratchpad, but the moment it is
a real candidate, move it into `parts/<name>/part.py` and start running it through
`./cad build` — do not keep iterating on it outside the pipeline.

**After every change, run `./cad all <part>`.** `report.json` is the cheap,
mandatory check — always read it. `views.png` costs real tokens as an image; reach
for it only when a *shape* question remains that numbers can't settle: new geometry,
a fillet or curve, anything not already pinned down by `spec.json`. A part that only
changed a dimension `report.json`/`spec.json` already covers doesn't need a fresh
render. Numbers first, pixels only when numbers can't settle it.

For anything the user should actually *see* mid-iteration, prefer the OCP CAD Viewer
push — `emit()` does this automatically on every `./cad build`, at 0.01 mm
tessellation, and it's cheap because it's not a token cost at all (it goes straight
to the panel, not through the model's context). Don't render one-off debug PNGs per
sub-feature and read them back one at a time — that's the expensive path and it
doesn't even show the user anything the viewer wouldn't. If the viewer panel isn't
open or isn't updating, that's a `cad-viewer` skill problem to fix, not a reason to
fall back to ad-hoc image rendering.

Never tell the user a part is ready without a passing `check` in the same turn.

`fail` means the part is wrong — a hole in the surface, off the plate, or off spec.
`warn` is advisory and needs judgement, not reflexive suppression: the gridfinity
reference bin trips both the thin-wall and overhang warnings by design and prints
perfectly. Say why a warning is acceptable rather than tuning the threshold to hide it.

The overhang check reports `overhang_bridge_mm2` (near-flat, within 10° of horizontal
— a floor sitting a few mm above another surface, generally fine unsupported over a
short span) separately from `overhang_wall_mm2` (genuinely steep, the case that
actually needs support or a reorient) alongside the combined total. When asked
whether a part needs supports, read that split, not just the combined percentage —
a part can show a large "overhangs" number that is almost entirely bridge, which is
a different answer than the same number being almost entirely wall.

**Bridge area is not bridge span.** The `bridges` check measures the span: how far
the bead travels through air across each flat ceiling, the short way, located like
`thin_bounds`. It WARNs past 15 mm, says "redesign" past 25 mm (PLA on the P2S), and
WARNs on a flat cantilever reaching past 3 mm or a flat underside with nothing under
it. `"max_bridge": 15` in `spec.json` makes a longer span a FAIL. A region is held
where the surface carries on downward past its edge: a wall, a chamfer, the next facet
of an arch. A grille hole's wall rises, so it holds nothing. A horizontal bore's crown
is therefore a short bridge. spirit_box's 35.5 mm micro:bit ceiling was called "a
bridge the P2S handles" from the area alone; laid flat again, the check reads it at
35.5. When a part's supports are on, the WARN says so first: the check cannot see
where the slicer puts them, so confirm in the preview. The measurement follows
earthtojake/text-to-cad (MIT).

**A check that could not run says NOT CHECKED, never nothing.** It WARNs, and FAILs
when `spec.json` declared the value it enforces. The wall-thickness check used to
swallow a ray-engine failure and leave no line at all, so a declared `min_wall` FAIL
could vanish without trace. Write any new measurement the same way: catch the
failure and report it with `_not_checked`, rather than returning early.

**A WARN that carries coordinates is a location, not a statistic.** The
thickness check reports `thin_bounds`; the hole-margin check names the hole and
its centre; the skirt check gives both footprints. Go and look at the place
before explaining the number away. `micro_gauge`'s 63 % thin-wall WARN was
written off in NOTES.md as a ray artefact for weeks; `thin_bounds` put it at
z ≤ 0.1 across the funnel mouth, which is where a real 0.1 mm membrane was
sitting waiting for the slicer to print a floor over the opening.

**A WARN on the face people look at is the appearance, not noise.**
`WanderingInn-bookmark`'s thin-wall WARN sat entirely in its 0.6 mm art layer
and was accepted as "what engraving line art costs". `crucifix_double`'s 5.6 %
was read as surface detail. Both printed with detail closed up and the face
covered in single dots of plastic. On a 0.4 mm nozzle, relief or engraved art
finer than about two lines prints as specks: the bookmark's art layer is 184
islands, 22 too thin for one line, and a crucifix half has up to 636 islands
in one layer. Section the show face and count the islands too thin to draw
before accepting the WARN. Redraw the detail to the nozzle (strokes and ribs
≥ 0.45 mm, crest tops ≥ 0.8 mm) or print it on the 0.2 mm nozzle, where the
limit is 0.25 mm (see Printer). On a part built from colour objects the art
is invisible to the checks, which measure the assembled solid: section each
colour object yourself (`WanderingInn-bookmark-klbkch/NOTES.md` has the count).

**After adding or changing a check — or anything in `lib/` or `libs/` — run
`./cad sweep` and read the diff.** It rechecks every part against
`tests/baseline.json`. A WARN that appears or disappears on a part you did not
touch is the review list, not noise. Never tune a threshold to make the diff go
away: say why the WARN is acceptable in that part's `NOTES.md`, or declare the
expectation in its `spec.json`. `./cad sweep --build --baseline` records a new
baseline once the diff has actually been read.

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

## Layout

```
parts/<name>/part.py      build123d source     ] exactly one of these, or a
parts/<name>/part.scad    OpenSCAD source      ] "source" in part.json, or an
                                                ] "objects" list in part.json
parts/<name>/part.json    optional: {"source": ..., "params": {...}} for .scad parts,
                           or {"objects": [...]} for a multi-object part
parts/<name>/spec.json    optional: asserted dimensions and features
parts/<name>/object.json  the real object this part mates with, calipered once
parts/<name>/object.scad  generated from object.json by ./cad build; never edit
parts/<name>/print.json   optional: print intent, overrides, filament, and the
                           part's colours (see "Handing a part to the user")
parts/<name>/NOTES.md     what it is for, what it mates with, measurements taken
parts/<name>/references.json  this directory holds reference meshes other parts
                           remix from, not a part — nothing to build, and
                           `./cad sweep` skips it (see parts/RUB_spool/)
out/<name>/                generated; safe to delete, never edit by hand
out/<name>/part.3mf        every part — geometry plus the P2S print settings, and
                           what keeps objects separate on a multi-object part
```

`part.json` lets a part *be* a library file plus parameters, with no wrapper:

```json
{
  "source": "libs/gridfinity-rebuilt/gridfinity-rebuilt-bins.scad",
  "params": {"gridx": 2, "gridy": 1, "gridz": 3}
}
```

`params` are passed as OpenSCAD `-D` overrides, so any top-level variable in the
source can be set. Use this rather than copying a library file to edit it.

`part.json` can instead declare `"objects"` — several independently-built `.scad`
sources assembled into one `out/<name>/part.3mf`, each kept as its own solid rather
than boolean-unioned into one mesh:

```json
{
  "objects": [
    {"name": "base_and_holder", "source": "base_and_holder.scad"},
    {"name": "logo_badge", "source": "logo_badge.scad", "params": {"depth": 0.6}}
  ]
}
```

Reach for this when two pieces belong in the same file but should not be forced
into one watertight solid — a multi-island embossed logo unioned onto a curved
surface reliably leaves fragments unmerged (see `parts/switch_case/NOTES.md`).
`./cad check` and `./cad view` read the `.3mf` and
measure/show each object individually as well as the assembly as a whole.
An object made of parts (a colours split, an `assemble` inlay) is measured
for size, walls, sections and holes as the one solid it prints as. Its parts
are merged first: face to face, they turned every colour edge into two
coincident rings, read inlay layers as thin walls, and took a check from
seconds to seven minutes.
Multi-object parts are OpenSCAD-only today — no build123d equivalent exists, since
this is specifically for keeping independent solids apart, which build123d's own
`emit()` has no concept of either.

`spec.json` turns intent into a hard check:

```json
{"x": 60.0, "y": 17.32, "z": 6.5, "tolerance": 0.2,
 "bodies": 1, "min_wall": 0.8, "min_gap": 0.45,
 "points":   {"LED seat open": [[30.0, 8.66, 3.6], "void"]},
 "openings": {"LED pocket": {"z": 3.6, "count": 1, "min": [9.8, 9.5]}},
 "fits":     {"recess": {"object": "@object.json", "depth": 12.0}},
 "retains":  {"wheel dish": {"min_depth": 7.5}},
 "slots":    {"wire slots": {"count": 4, "width": 1.56, "at_z": 6.3,
                             "along": "x", "at": 12}},
 "contacts": {"origin": "model", "points": [[x, y], ...]}}
```

Any key may be omitted. Every coordinate is in **model** coordinates — the
part's own frame, exactly as written in `part.scad`/`part.py`. A mismatch is a
`fail`, not a warning. A part whose `spec.json` declares nothing at all gets a
WARN saying `./cad check` cannot fail it on size or on any feature; a gauge that
declares only `fits` has chosen what it cares about and is left alone.

**Declare `points` rather than writing a containment script.** `mesh.contains()`
over named points is still the fastest way to assert that a hole is open, a wall
is solid and a cover actually covers — it just belongs in `spec.json`, where it
runs on every check and a failure says which named fact broke. Choose points
mid-material: a point exactly on a surface answers unreliably, and a point
inside a pocket void is not inside the plate beneath it.

**`openings` is how you prove the feature exists.** It sections at a height (or
across a range, for a through-feature) and fails on the wrong number of interior
rings or a largest ring under `min`. This is the check that replaces rendering
the top view to see whether the cut landed: a gauge that shipped with zero slots
was watertight, single-body and on-spec, and `openings` would have failed it on
the first build.

**`bodies` turns a chronic WARN into a FAIL on change.** An undeclared multi-body
part warns forever and a human re-adjudicates it every time; `"bodies": 4`
passes at four and fails at five, which is what a boolean quietly splitting
apart looks like. A small-scale groove on `micro_tray` left 8 inverted shells at
every offset tried — `"bodies": 1` is what catches that.

**`min_wall` makes a thin wall a FAIL** at the value the part actually needs,
rather than the global 0.8 mm default WARN.

**`min_gap` makes an opening the nozzle closes a FAIL.** The `narrow openings`
check is the thin-wall check's complement: it sections midway between every
pair of horizontal faces and finds openings narrower than the nozzle plus
0.05 (0.45 mm on the 0.4, 0.25 on the 0.2) — whole shapes that print shut, and strokes that close where they
narrow, located like `thin_bounds`. Corner rounding, specks under 0.05 mm²,
and anything narrow for only a sliver of height (a teardrop's point, a V's
pinch, a band under 0.3 mm) are not counted. spirit_box's dial lettering was
cut 0.3–0.4 mm wide, passed every other check, and printed partly shut. Declare
`min_gap` on any part that carries engraved text.

**If the part has a pocket something drops into, declare a `fits` block.** It
sections the pocket over its full depth and fails if the narrowest point cannot
admit the object:

```json
{"fits": {"microscope recess": {"object": [135.0, 120.0],
                                "clearance": 0.8, "depth": 10.0}}}
```

`object` is the thing's **maximum** width and depth — the widest it ever gets,
not its dimension at the floor. **Size a pocket to what must pass THROUGH the
opening, never to what ends up sitting inside it.** A recess here was once
tapered to match a microscope's chamfer measured at its base, giving a 127.3 mm
opening for a body 134.4 mm at its widest. Every other check passed, the part
printed perfectly over six hours, and the microscope could not be lowered into
it. The number that invalidated the design was already written in the part's
own NOTES.md. Declaring `fits` is how that gets checked rather than assumed.

For a **tapered** object add `"taper": [w, d]`, its width at the pocket floor:
the check walks the whole profile instead of testing one number, because a
cradle shaped to a tapered object is narrower than the object's maximum at every
depth *by design*. Two numbers are a straight line between them, and the line is
the thing that goes wrong — "1 inch chamfer" read as the flare height gave a
14.7° taper where the real chamfer is 32.8° and finished by 10 mm, and that
gauge let the microscope fall through. Use `"profile": [[h, w, d], ...]`
instead: the object's **measured** width and depth at several heights above its
contact face, walked level by level.

**Measure the object once, into `object.json`.** The microscope's constants
lived in the tray, again in the gauge under a "Must match" comment, and a third
time as `fits.object` in both specs; a number typed four times is four chances
to drift.

```json
{"name": "LeapFrog microscope",
 "profile": [[0.0, 121.1, 105.3], [10.0, 134.0, 118.8], [25.4, 134.4, 118.6]],
 "flare_height": 10.0, "clearance": 1.0, "diagonal_mm": 119.5,
 "outline": "base_outline.scad",
 "measured": "calipers, 2026-08-31, four angles"}
```

`./cad build` regenerates `parts/<name>/object.scad` from it — `obj_profile`,
the named constants, and `obj_w(h)`/`obj_d(h)` interpolators — which the part
and its gauge both `include`. `spec.json` then says
`{"object": "@object.json", "depth": 12.0}` and the checker expands the profile
and clearance out of the same file. A `TODO` key left in it keeps the part
WARNing until somebody picks up the calipers, which is the point.

## The checker has its own tests

```bash
./cad test          # regression tests for the checker and the tooling
```

`tests/` holds one case per defect that has actually shipped —
each one passed the checks of its day and cost a print. **When a part turns out
wrong in a way the checks missed, add the case here before fixing the part.**
A check with no test proving it fires is a check nobody has confirmed works.

Currently guarded, ~233 tests: a bridge measured by span, the short way, with grille
holes holding nothing, a chamfer and an arch's facets holding, a one-sided shelf read
as a cantilever and a resting body ignored (`bridges`, `max_bridge`,
`tests/test_bridges.py`); a check that cannot run reporting NOT CHECKED; a pocket
too small to admit its object (`fits`,
including `taper` and a measured `profile` table); a dish too shallow to hold
what it admits (`retains`); a channel narrower than designed, or cut clean
outside the material (`slots`); support points that are not coplanar
(`contacts`); named solid/void facts (`points`); the feature existing at all
(`openings`); an engraving narrower than the nozzle can leave open
(`narrow openings`, `min_gap`); a body count changing (`bodies`); the same module body defined in two parts
(`duplicate module`); a wall under `min_wall`, located
by `thin_bounds` and not confused by chamfer knife-edges or a neighbouring
solid; a screw hole with less than a diameter of wall to the edge; a part that
widens right above the bed (`bed skirt`); a mirrored top-face engraving (the
**corrected** rule); a part modelled the way it is used rather than the way it
prints (`orientation`); open surfaces; a surface folded back on itself, which
passes every closed-surface test and still makes the slicer fill a region in
(`folded surface`, in a wall: a fold lying flat in a horizontal face is
parallel to every slicing plane and is counted as `flat_folds`, not failed); a fatal OpenSCAD warning failing a real
build; the print-settings corrections; and one end-to-end pipeline test that
opens the built 3MF and asserts the preset suffix, the elefant-foot
compensation, the plate and the centring transform. Plus support agreement, the
gauge rules, the sweep itself, and the support-fin frame contract (`tests/test_fins.py`: fins computed in the plate frame must come back into the model frame and land ON the part, every wall body must reach the bed, the fins must stay their own object in the 3MF, and `--no-tines` must actually differ from the default — a fin with no tines is the buttress failure). And the colour plan (`tests/test_colours.py`): every per-filament setting widened to the filament count, plates laid out on Studio's grid, a split that comes out as two watertight parts, paint that selects nothing refused, and the G-code reader that judges a slice. The Studio round trip itself runs only with `PRINTCAD_STUDIO_TESTS=1`; `./cad check` runs the same slice on every colour part.

Two of those came from one afternoon on `parts/micro_tray`, both found by the
user looking at a slicer preview, neither by any check.

## Which engine

| | build123d (`part.py`) | OpenSCAD (`part.scad`) |
|---|---|---|
| kernel | B-rep (OpenCascade) | mesh CSG |
| fillets/chamfers | native, reliable | only via BOSL2, fussier |
| exports | STL (STEP available, off by default) | STL |

No default — pick per part on what the geometry actually needs. Reach for
build123d when fillets/chamfers matter or the shape is naturally a sketch-and-extrude
B-rep model. Reach for OpenSCAD when the geometry is a straightforward boolean stack,
when the design needs `hull()` or `minkowski()` (build123d has no 3D equivalent — its
`make_hull` is 2D sketch edges only), or when adapting somebody else's `.scad` model.
BOSL2 is installed at `~/.local/share/OpenSCAD/libraries/BOSL2` — `include
<BOSL2/std.scad>` gives you `cuboid(..., rounding=)`, `screw_hole()`,
`threaded_rod()`, and the attachment system.

STEP export is off by default (`emit(shape, step=True)` to turn it on for a part that
specifically needs it) — the normal loop is STL/3MF, fed back into printcad for
changes rather than edited in Fusion 360.

**Gridfinity** lives in `libs/gridfinity-rebuilt/`. Anything that stores or organises
things should default to it rather than a bespoke box — it is the standard the user is
committing to. Bins are `gridfinity-rebuilt-bins.scad` (`gridx`, `gridy`, `gridz` in
7 mm units, `enable_holes` for magnets); baseplates are
`gridfinity-rebuilt-baseplate.scad`. Grid pitch is 42 mm; a bin measures
`42n − 0.5` mm to leave fit clearance, so a 2×1 is 83.5 × 41.5 mm. Never re-derive
gridfinity geometry by hand.

A build123d part file ends with `emit(shape)`; `lib/cadkit.py` handles the export paths.
Run part scripts through `./cad build`, never directly — they need `PRINTCAD_OUT` set.

`emit()` also pushes the shape to the OCP CAD Viewer panel in VS Code, so the user sees
each iteration live while you work. It is best-effort — if the panel is closed the push
is discarded and the build still succeeds. Never let a viewer problem block a build, and
do not treat the viewer as your own feedback channel: yours is `report.json` plus
`views.png`, which work whether or not anyone is watching.

Pushes go out at 0.01 mm tessellation, not ocp_vscode's coarse 0.1 default, so a fillet
in the panel looks like the fillet that will print. `./cad show` is the same push on
demand, with a resolution, a geometric section or a crop to one feature — reach for it
when a part is nearly right and the question is what is happening at one corner. Its
`--render` writes a contact sheet of the *sectioned* shape, which is how you see inside
a part; `views.png` only ever shows the outside. See the `cad-viewer` skill, which also
covers what to check when the panel looks stale.

## Remixing an existing model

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

## build123d and OpenCascade traps

- **Fillet and chamfer before any cut that splits the edge loop.** A notch through a
  rim breaks it into separate loops and OCC will not fillet across the break. Two
  failures that looked like bad geometry were purely ordering.
- **Keep fillet radius under half the local wall thickness.** Two fillets meeting in
  the middle of a 2 mm wall degenerate the face and the operation fails.
- **Verify with point containment, not renders** — declared as `points` in
  `spec.json`, so it runs on every check. Scratchpad containment is exploration
  only; a fact worth asserting once is worth asserting on every build.
- A smooth contoured rim is easiest as a **cylinder subtraction**: choose the radius
  so the cylinder's surface sits at the depth you want on the centreline and meets
  the rim line at the edge, and it blends with no step. Same trick works for a
  saddle — one cut per wall.

## OpenSCAD traps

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

## Design rules for FDM

These are what stop a dimensionally-correct part from being useless.

**Fits and clearances** — FDM lays down ~0.4 mm beads and holes come out undersized:

| | dimension |
|---|---|
| M3 clearance hole | 3.4 mm |
| M3 heat-set insert | 4.0 mm (check the insert's spec) |
| M3 self-tapping into plastic | 2.6 mm |
| M4 clearance / insert | 4.5 / 5.6 mm |
| press fit (stays put) | nominal − 0.10 mm |
| sliding fit (moves freely) | nominal + 0.20 mm |
| loose fit / lid | nominal + 0.40 mm |
| clearance between mating printed parts | 0.3 mm minimum |
| locating seat for a real object | + 1.0 mm per side |

**Walls and features**
- Minimum wall 0.8 mm (two perimeters). Prefer 1.2–2.0 mm for anything structural.
- Nothing load-bearing thinner than 2 mm.
- Text embossed on a top face needs ≥ 0.6 mm relief and ≥ 5 mm cap height to be legible.
- **Engraved strokes need ≥ 0.45 mm of width** or a 0.4 mm nozzle prints them
  shut. A downloaded model's lettering often doesn't have it: widen it with
  `projection(cut=true)` at mid-depth, `offset(r=)`, and a re-cut, as
  `parts/spirit_box/front/dial.scad` does. Widening trades the plastic between
  strokes, so measure both before choosing an amount.
- **A `text()` engraving cut into the top face is NOT mirrored.** A 2D shape
  extruded and subtracted from the top reads correctly from above exactly as
  written; only a cut read from *below* — a bed-face engraving — takes
  `mirror([1,0,0])`. printcad's own lint used to demand the opposite, and was
  obeyed into a gauge whose every label printed backwards. Traced art is a
  separate question, because the trace may already be in a mirrored frame:
  check it with `./cad probe <part> --map`, do not assume either way.

**Orientation — the model must be posed as it prints**
- Put the largest flat face on the bed and set that face to `z = 0`. The checker
  measures bed contact area at `zmin`; a part floating above z=0 or resting on an
  edge will be flagged.
- Layer lines are the weak axis. Orient so that load runs *across* layers, not
  along the direction they peel apart.
- Overhangs past 45° need support. Prefer a chamfer over an overhang: a 45° chamfer
  under a boss prints unsupported where a square shelf does not.
- Holes printed vertically come out round; holes printed horizontally come out
  slightly droopy at the top. Teardrop them or plan to ream.

**Tilting a part 45° for layer strength.** Flat is the default and almost always
right. Tilt only when a part is **load-bearing across a box section** — a wall
printed flat is a stack of layers that can peel along its own length, and
rotating the section 45° makes the layers run diagonally across it so a load has
to cross layers rather than follow them. Both desiccant baskets are posed this
way because they carry a filament rack at one of three touch points.

The cost is real: a tilted box can touch the bed on almost nothing, so it needs
a sacrificial brace plus tuned tree supports, and it prints slower and heavier.
Do not tilt a part that is not carrying load — you buy layer direction and pay
in supports, filament and a fiddly first layer.

**Measure the bed contact, never quote it.** This section used to state a flat
"0.8 mm²" for a tilted box, and it was carried for weeks after it stopped being
true of any part in the repo: the cartridge was re-posed upright and the number
was left behind. `report.json`'s `bed_contact_mm2` is the only answer — it is
1676 mm² for the tube-posed cartridge and 493 mm² for the same part at 45°.

**`./cad fins <part>` generates the brace. Do not hand-write one.**

```bash
./cad build <part>     # fins are computed from the BUILT 3MF, so build first
./cad fins  <part>     # -> parts/<part>/fins.stl
./cad check <part>
```

Then add `fins.stl` as an entry in `part.json`'s `"objects"` list, so it stays a
separate solid that snaps off rather than being unioned into the part. Fins are
never wired in automatically: a part should not grow sacrificial geometry
without somebody deciding it should. Regenerate them after any geometry change,
or they brace the old shape.

**A brace is a gap AND a grab.** `buttress()` in `libs/print_buttress.scad` was
only the gap — a bare 1 mm triangle standing beside the part, joined through a
two-layer neck. In PETG that neck did not snap: it yielded, welded into the
shell, and had to be carved off. A fin adds the **grab**: horizontal **tines**,
exactly one layer height tall, that fuse into the part. Without them the part
falls *sideways away* from the brace. A tine lies in the layer plane, so it
prints as one continuous bead with no retraction and **bends** to a clean
fatigue break instead of tearing. The engine is `libs/support-fins/`
(gittrahan/support-fins, MIT); its numbers and rationale are in
`libs/support-fins/FIN-SPEC.md`. **`buttress()` is superseded — keep it only for
reading the parts that already shipped with it.**

**Fins do not serve every overhang, and the tool says so.** Roughly a third of
overhang regions have no face tall enough to stand a fin against; `./cad fins`
prints `unserved`, and that number is the answer, not a setting to turn up. On
`dessicant_cartridge_tilt45` it served 2 of 44 regions, because the other 42 are
a *field* of vent-slot roofs rather than a few propable overhangs — and
coverage/tine-density made no difference at all. A brace stops a part toppling;
it does not stop a slot edge curling mid-panel.

The matching support settings — and why `./cad check`'s bed-adhesion and
orientation warnings are *expected* on such a part — are in
`.claude/skills/print-settings/tilted-45.md`.

**Measure a tilted part in its print pose, not its model pose.** This is where
two separate readings of the same buttress went wrong: in the model frame it
looks like an isoceles triangle floating inside the shell, touching nothing;
applying the 3MF's placement transform stands it on the bed as a right triangle.
`./cad check` judges the modelled pose, so on a tilted part transform by the
print rotation before believing any overhang or bed-contact number.

`./cad fins` does this hop for you and it is the whole reason it works:
`lib/fins.py` applies the 3MF's placement transform before the engine sees a
triangle, and maps the fins back into model coordinates afterwards, because
that is the frame `part.scad` and `part.json`'s `"objects"` are written in.
Three frames — model, plate, and the engine's own origin-seated frame — and
`tests/test_fins.py` pins the round trip. Get a hop wrong and the fins are
watertight, on-spec, and nowhere near the part.

**Don't**
- Don't invent dimensions for something that mates with a real object. Ask the user
  to measure it with calipers. A guessed phone thickness produces a useless case.
- Don't model support material — the slicer generates it. The one exception is a
  deliberate sacrificial brace on a part posed off-flat, where the slicer has no
  way to know the part wants bracing at a particular place: generate it with
  `./cad fins` (above), never by hand. It goes in as its own object so it can be
  snapped off.
- Don't leave a part with < 100 mm² touching the bed and call it done; either add a
  base or declare a brim with `"adhesion": {"brim": 5}` in `print.json`.
- Don't hand over a mesh that is not watertight, whatever else looks right.

## Printer

Bambu P2S, 256 × 256 × 256 mm, AMS. A 0.4 mm nozzle by default, and a 0.2 mm
one for fine art: `"nozzle": 0.2` in `print.json` picks Bambu's 0.2 printer,
process and filament presets, and `./cad check` reads the nozzle back from
the 3MF, holding walls to 2 × nozzle and gaps to nozzle + 0.05. It prints
flow-limited at 2 mm³/s, two to three times slower than the 0.4. The
per-nozzle limits and intents are in `lib/print_intent.py` (`NOZZLES`); see
the `print-settings` skill. Other constants live in `lib/cadkit.py` (`BED_*`,
`DENSITY`) and `lib/inspect_mesh.py` (`OVERHANG_LIMIT_DEG`). Change them there,
not inline in a part.

Mass and filament figures in the report are **solid-volume** numbers — real usage at
15% infill is far lower. They are for comparing designs, not for buying filament.

## Handing a part to the user

`out/<part>/part.3mf` → drag into Bambu Studio → arrange, pick filament, slice, print.

The `.3mf` carries a full Bambu P2S profile as well as the geometry, so the part
arrives with its layer height, walls, infill and supports already set rather than
depending on whoever slices it to remember. A part chooses those by intent in
`parts/<name>/print.json` (`prototype`, `standard`, `quality`, `strength`, plus
any `overrides`); with no `print.json` it prints at `standard`. `filament`
names a Bambu preset and `filament_overrides` states the values a third-party
roll needs changed on top of it — the Giantarm PETG the desiccant family prints
with runs 240 °C because its label caps at 250 where the base preset runs 255.
`"support_interface": true` adds a second filament and prints the support
interface in the material the part is *not* — PETG against PLA, PLA against
PETG — so supports lift off instead of welding on. The settings that make that
safe are also the ones that stop it clogging the nozzle, and Bambu's P2S
defaults get three of them wrong; `./cad check` FAILs the dangerous
combinations. See the `print-settings` skill's `petg-interface.md`.
`"adhesion": true` is for a part that lifts: Bambu's own first-layer cooling for
warp-prone materials and its first-layer line, with an outer brim on request
(`{"brim": 5}`). See the skill's Adhesion section. Settings are
clamped to what the P2S can actually do — notably PLA's 21 mm³/s flow ceiling,
about 250 mm/s at a 0.2 mm layer, well under the gantry's 600 mm/s. Profiles are
generated from the installed Bambu Studio and cached in `out/.profiles/`; the
cache is fingerprinted against Studio itself, so an update regenerates it
automatically rather than silently serving old defaults. See the
`print-settings` skill.

**The presets in a built 3MF are named `<stock preset> - printcad`.** The
suffix is what makes Studio use the file's settings rather than its own; the
words are free. Anyone who opens the file sees them, so a part published
elsewhere can carry a neutral name: `PRINTCAD_PRESET_SUFFIX="- custom"`.
Changing it regenerates the cached profiles on the next build.

**Per-filament values come from the filament preset, not from Studio's
export.** `--export-settings` does not resolve them, even for slot 1. Until
2026-10-19 every printcad PLA part carried compiled-in defaults:
- minimum fan 20 % where Bambu PLA says 100 %;
- the aux fan off where it says 70 %;
- the overhang fan from 95 % where it says 50 %;
- the plate at 45 °C where it says 55 °C.

The suffixed preset id makes the file authoritative, so that is what printed.
`print_profile._apply_presets` now fills every slot from its own preset's
`inherits` chain. It was checked against a Bambu-saved P2S project with PLA
Basic and Matte: 110 of 112 per-filament values agree, and the other two are
formatting and a key no preset defines. Compare against a file Bambu itself
saved before trusting anything the export says.

**Multi-colour parts declare their colours in `print.json`** and arrive with
nothing to paint. `lib/colours.py` writes Bambu's own files into the 3MF:

```json
"colours": {
  "filaments": {"grey": "#8E9089", "black": "#161616",
                "gold": {"colour": "#F4A925", "preset": "Bambu PLA Silk+ @BBL P2S"}},
  "objects":   {"bar": "gold"},
  "plates":    {"dial": 2, "bar": 3},
  "splits":    [{"object": "dial", "above": 2.2, "to": "black"}],
  "paint":     [{"object": "badge", "filament": "gold", "facing": "up",
                 "boxes": [[x0, y0, z0, x1, y1, z1]]}],
  "assemble":  {"insert": ["insert_sky", "insert_ink"]}
}
```

- **`filaments`:** at most four on any one plate (one AMS), up to sixteen
  across plates, with spools swapped between plates. A slot uses the part's
  preset unless it names its own, as gold does above.
- **`objects`:** a whole object in another filament.
- **`plates`:** a mixing object gets a plate of its own, so it doesn't make
  the others swap every layer.
- **`splits`:** cut one object at a height into two parts of that object, the
  upper in another filament. That's a colour change by geometry: one swap, no
  plate to itself needed. Engraved lettering under a black face is one split
  just above the engraving floors (`parts/spirit_box`).
- **`paint`:** whole triangles by box and facing, as `paint_color`.
- **`assemble`:** several objects become the parts of one object, each in its
  own filament: an inlay. As separate objects, a part resting on another reads
  to the slicer as an unsupported overhang. Build each colour as its own
  object, overshoot the cut that makes room for it, and assemble them
  (`parts/WanderingInn-bookmark-klbkch`). A colour that prints face down
  changes only in the first few layers, so the purge stays small.

**One object can print differently from the rest.** `"object_overrides":
{"frame": {"outer_wall_speed": "25", ...}}` in `print.json` writes Bambu's own
per-object settings into the 3MF. It needs a colours plan, and works on an
object or an `assemble` group. A key the profile lacks is refused. First-layer
keys are refused too: sliced, Studio applied every per-object speed except the
first layer's, which is plate-wide, so those go in `overrides`
(`parts/WanderingInn-bookmark-klbkch`'s slow frame).

**`./cad check` slices every colour part with the Bambu Studio CLI** and FAILs
unless each plate uses the planned filaments and each split switches on the
first layer above it. It reports each plate's switches and their purge, and
WARNs past 100 on a plate; the spirit box's painted dial once sliced to 187.
It's cached by the 3MF's hash. Every failure on the way
here was silent: a file that sliced, in the wrong colours. So never call a
colour plan done without that check passing. Two things it taught:
- **Per-filament settings:** every per-filament setting must be as long as the
  filament list (`colours.widen`). Studio 2.07's export leaves ~50 one entry
  long, and slot 2 then printed only at top surfaces, with no prime tower.
- **Machine G-code:** printcad's profiles carry generic start/end G-code and an
  empty filament-change routine. The P2S keeps its real ones in
  `<printer> template *.json` files the export does not merge. The app
  restores them on opening, so parts print fine. The CLI does not, so the
  check puts them back (`colours.with_machine_gcode`) before slicing.

Per-layer colour changes (`custom_gcode_per_layer.xml`) are refused. Bambu
applies them only to plates whose objects each print in one filament, and to
the whole plate.

An STL is no longer written: it cannot carry any of this, which makes it the
wrong file to hand over.
Changes go back through printcad, not a Fusion 360 edit — describe what should change
and iterate on `part.py`/`part.scad` again.

Send files with SendUserFile so they surface in the conversation rather than only
being mentioned.

---
name: part-files
description: Reference for a part's JSON files: part.json (library source + params, multi-object parts), spec.json (points, openings, bodies, min_wall, min_gap, fits with taper/profile, retains, slots, contacts) and object.json (a calipered real object). Use when creating a part, when writing or editing any of those files, or when deciding how a part should prove a feature exists.
---

# part.json, spec.json and object.json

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
sources assembled into one `out/<name>/<name>.3mf`, each kept as its own solid rather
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

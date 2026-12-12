---
name: checks
description: How printcad's ./cad check measures and what its WARNs mean: the overhang bridge/wall split, bridge span, NOT CHECKED, WARN locations (thin_bounds), WARNs on a show face, ./cad sweep, and the checker's own regression tests. Use before accepting or explaining away any WARN, when deciding whether a part needs supports, and before adding or changing a check or anything in lib/ or libs/.
---

# Reading and changing the checks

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
limit is 0.25 mm (see Printer in CLAUDE.md). On a part built from colour objects the art
is invisible to the checks, which measure the assembled solid: section each
colour object yourself (`WanderingInn-bookmark-klbkch/NOTES.md` has the count).

**After adding or changing a check — or anything in `lib/` or `libs/` — run
`./cad sweep` and read the diff.** It rechecks every part against
`tests/baseline.json`. A WARN that appears or disappears on a part you did not
touch is the review list, not noise. Never tune a threshold to make the diff go
away: say why the WARN is acceptable in that part's `NOTES.md`, or declare the
expectation in its `spec.json`. `./cad sweep --build --baseline` records a new
baseline once the diff has actually been read.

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

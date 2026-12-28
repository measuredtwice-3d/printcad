# printcad

Turning ideas into printable parts, on a Bambu P2S with AMS. Claude writes the model as
code; the pipeline measures it and renders it; Claude reads the measurements and iterates.
Slicing and printing happen in Bambu Studio by hand — this project stops at a good 3MF.

The lessons here and in the skills name the parts they were learned on (`micro_tray`,
`spirit_box`, the desiccant family, `ws2812_jig` and others). Those parts are not in
this repository, only the tool and a few worked examples are, but every lesson
stands: read a part name as "a part where this went wrong".

## The loop

```bash
./cad all <part>          # build -> check -> render
./cad build <part>        # source -> out/<part>/<part>.3mf (geometry + print settings)
./cad check <part>        # -> out/<part>/report.json, printability verdict on stdout
./cad view <part>         # -> out/<part>/views.png: two isometrics, front, top, in filament colours
./cad show <part>         # push to the OCP CAD Viewer panel: high-res, sectioned, cropped
./cad web [part]          # browser viewer of the built 3MF: filament colours, plates,
                          #   sections, measuring, WARN locations; reloads on every build
./cad check-ref <path>    # is a reference mesh watertight enough to import into a part?
./cad new <name>          # scaffold parts/<name>/; --remix <mesh> starts from a download
./cad probe <part>        # measure a built part: sections, scans, containment maps
./cad fins <part>         # breakaway support fins for a tilted part -> fins.stl
./cad flush <part|x.3mf>  # add flush objects to a multi-colour plate; slice what they save and cost
./cad trace <image>       # pencil trace or line art -> an OpenSCAD polygon
./cad makerworld <part>    # print files MakerWorld accepts, for the P2S and P1S
./cad sweep               # check every part, diff against tests/baseline.json
./cad list                # what parts exist
./cad --timing <cmd>      # where the seconds went (also PRINTCAD_TIMING=1)
./cad doctor              # every dependency: ok / WARN / MISS, and the fix
./cad --version           # printcad version + commit, and the Bambu Studio it drives
```

**Every part lives at `parts/<name>/`, worked through `./cad`.** Before writing any
geometry code, run `./cad list` — it is cheap, confirms you are in the repo root,
and shows whether the part already exists. If `parts/<name>/` does not exist, create
it with `part.py` or `part.scad` before writing a single line of geometry. Never
build a part as a standalone script in the scratchpad: outside `./cad build`,
`emit()` never fires, so nothing reaches the OCP CAD Viewer panel or `out/<name>/`,
and there is no `<name>.3mf` to hand the user for Bambu Studio. Loose exploration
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

**A WARN is a place to go and look, not a number to explain away.** Never tune a
threshold to hide one: say why it is acceptable in the part's `NOTES.md`, or
declare the expectation in its `spec.json`. Load the `checks` skill before
accepting a WARN, before answering "does it need supports", and before touching a
check or anything in `lib/` or `libs/` (then run `./cad sweep`). When a part
turns out wrong in a way the checks missed, add the test case before fixing the part.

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
out/<name>/<name>.3mf      every part — geometry plus the P2S print settings, and
                           what keeps objects separate on a multi-object part
```

What goes in each JSON file: the `part-files` skill.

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

## Don't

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

`out/<part>/<part>.3mf` → drag into Bambu Studio → arrange, pick filament, slice, print.

**Everything about `print.json`** (intents, overrides, filament presets, silk,
support interface, adhesion, the profile cache, per-filament values) **is in the
`print-settings` skill. Colour plans are in its `colours.md`.** A colour plan is
never done until `./cad check` reports it sliced by Studio as planned.

An STL is no longer written: it cannot carry any of this, which makes it the
wrong file to hand over.

**The presets in a built 3MF are named `<stock preset> - printcad`.** The
suffix is what makes Studio use the file's settings rather than its own; the
words are free. Anyone who opens the file sees them, so a part published
elsewhere can carry a neutral name: `PRINTCAD_PRESET_SUFFIX="- custom"`.
Changing it regenerates the cached profiles on the next build.
Changes go back through printcad, not a Fusion 360 edit — describe what should change
and iterate on `part.py`/`part.scad` again.

Send files with SendUserFile so they surface in the conversation rather than only
being mentioned.

## Where the rest lives

Detail that used to sit here now loads only when the work needs it. Load the skill
before you start on what its row describes. Don't work from memory of the old file.

| Skill or rule | Load it when |
|---|---|
| `part-files` | creating a part; writing `part.json`, `spec.json` or `object.json` |
| `checks` | reading a WARN or FAIL, supports questions, changing a check or `lib/` |
| `fit` | the part mates with a real object or a hand; gauges; ambiguous measurements |
| `fdm-design` | holes, clearances, walls, text, orientation, tilting, fins |
| `remix` | the part starts from a downloaded `.3mf`/`.stl` |
| `print-settings` | `print.json`: intent, filament, silk, adhesion, supports; colours in `colours.md` |
| `cad-viewer` | the OCP viewer panel: sections, crops, stale or low-res display |
| `.claude/rules/openscad.md` | loads by itself when a `.scad` file is read |
| `.claude/rules/build123d.md` | loads by itself when a `part.py` is read |

---
name: fdm-design
description: FDM design rules for the P2S: the clearance and hole-size table, wall and text minimums, engraving width and mirroring, orientation, overhangs, teardrop holes, tilting a part 45 degrees and breakaway fins with ./cad fins. Use when designing or changing geometry: holes, fits between printed parts, text, walls, the pose on the bed, supports or bracing.
---

# Design rules for FDM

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
| locating seat for a real object | + 1.0 mm per side |

**Between two printed parts, choose the clearance per face by what the joint
does.** Make it tight, not loose: a file fixes a tight joint in a minute, but
a slack joint needs glue or a reprint.

| printed-to-printed fit | per face |
|---|---|
| friction / locking joint, silk PLA | 0.15 mm (proven) |
| friction / locking joint, PLA Basic / Matte | 0.20 mm (starting value) |
| sliding part that must move freely | 0.30 mm |

- **Silk 0.15:** a 158 mm dovetail key in SUNLU silk PLA at 230 °C, with a
  40 mm/s outer wall, was a true friction fit, snug with no rattle
  (2026-12-19). At 0.3 per face, the same joint had a lot of slack. Don't go
  below 0.15 on a long slide, because friction builds along the length.
- **Basic / Matte 0.20** is a reasoned starting value, not yet proven by a
  print. The faster outer wall (200 mm/s in `standard`) prints slightly less
  true than silk's 40, so allow a little more. Replace this note with the
  result once a Basic friction joint has printed.
- **Sliding 0.30:** a dovetail bar that has to run freely (PLA Basic).
- For a new filament, or a joint that would cost a long reprint, prove the
  value with a gauge first (see the `fit` skill).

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


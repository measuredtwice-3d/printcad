---
name: print-settings
description: Choose and write Bambu P2S print settings for a printcad part — layer height, walls, infill, supports, speeds — by intent (prototype, standard, quality, strength) into parts/<name>/print.json, clamped to what the P2S can actually do. Use when a part is about to be printed and the settings matter, when the user says a part is a prototype/needs to be strong/needs to look good, when asked how something should be sliced, when the user names the filament a part will print in (silk needs a slower outer wall), or when a check reports a support disagreement. Also when Bambu Studio is being upgraded, a new Studio release is out, or doctor says the Studio is untested (studio-upgrades.md).
---

# Choosing print settings for a part

Every `./cad build` writes `out/<part>/<part>.3mf` carrying a complete P2S slicer
profile, so a part arrives in Bambu Studio already knowing how it wants to be
printed. What this skill decides is *which* settings that should be.

Intent lives at `parts/<name>/print.json`, next to `spec.json` — a part's print
intent is as much a design decision as its dimensions, and belongs under version
control with the part rather than in whoever slices it that day.

```json
{
  "intent": "strength",
  "notes": "carries the full arm load across the corner"
}
```

Build, and the settings are in the file:

```
$ ./cad build bracket
  settings [strength] 0.20mm Standard @BBL P2S | 0.2mm layer, 4 walls, 40% infill, no supports
```

No `print.json` means `standard`. That is a real default, not a placeholder —
most parts should print at it.

## The four intents

| intent | layer | walls | infill | pattern | for |
|---|---|---|---|---|---|
| `prototype` | 0.24 | 2 | 10% | gyroid | fit checks, throwaway iterations |
| `standard` | 0.20 | 2 | 15% | gyroid | the default — most parts |
| `quality` | 0.12 | 3 | 15% | gyroid | visible surfaces, fine detail, text |
| `strength` | 0.20 | 4 | 40% | cubic | load-bearing, anything that would hurt if it snapped |

Reach for `prototype` on the gauge prints the `fit` skill argues for — a ten-minute
slice of the critical feature. Its job is to answer a fit question, not to be
kept, and at 0.24 mm it still measures true.

`strength` adds **walls before infill**. Perimeters carry far more load than
infill on an FDM part, so 4 walls beats raising density for the same added
mass. It also switches to cubic (stiff in all three axes, where gyroid is
softer) and slows the outer wall while running the nozzle 5 °C hotter — layer
adhesion is the weak axis, and that is what actually fails.

## Picking an intent without asking

Set the intent yourself from what the part is for; only ask when the answer
genuinely changes the design rather than just the settings.

| the part is… | intent | why |
|---|---|---|
| a fit gauge, a test coupon, a throwaway iteration | `prototype` | its job is to answer one question, then be binned |
| a baseplate, a bin, a bracket, most things | `standard` | the real default |
| carrying embossed or engraved detail | `quality` | fine layers resolve the edges |
| a visible object in a living space | `quality` | someone looks at it every day |
| load-bearing, or it hurts if it snaps | `strength` | walls before infill |
| a hinge, a clip, a threaded part | `strength` | layer adhesion is the failure mode |

Write a `notes` line saying *why*, in terms of the part rather than the numbers
— "the recess floor carries an engraved icon at 0.8 mm" is useful in six months,
"0.12 mm layers" is not (the intent already says that).

When a part has a gauge, they take different intents: the gauge is `prototype`
and the part it validates is whatever it deserves. That pairing is the common
case, with one exception.

**A gauge testing a layer-quantised feature prints at its part's layer height.**
When the answer the gauge exists to give depends on where the layers land — a
taper the wire wedges against, a thread, a snap — printing it at 0.24 mm and the
part at 0.12 mm means the gauge measured a different geometry than the part
will have. `ws2812_gauge` is `quality` for exactly this reason: its V-slot pinch
point is set by which layer the taper reaches a given width at. `micro_gauge`
stays `prototype` — a 12 mm funnel is not layer-quantised, and 0.24 mm still
measures true. Ask whether the feature's *fit* changes with layer height; if it
does not, `prototype`.

## What Bambu themselves vary — and what they never touch

Read off the seven P2S process profiles that ship with Studio
(`resources/profiles/BBL/process/*P2S.json`), which is evidence rather than
folklore:

| | across all seven profiles |
|---|---|
| `wall_loops` | **always 2** — never changed by quality tier |
| `sparse_infill_density` | **always 15%** — never changed either |
| `layer_height` | 0.08 → 0.24, the main lever |
| `top/bottom_shell_layers` | scaled so *thickness* stays constant, not count |
| `sparse_infill_pattern` | grid on Standard, gyroid on High Quality |
| `outer_wall_speed` | 200 mm/s Standard, **60 mm/s** High Quality |

Two things follow.

**Shell layers must move with layer height.** Bambu keeps roughly 0.8–1.0 mm of
solid top and bottom: 5 layers at 0.20 mm, 9 at 0.08 mm, 4 at 0.24 mm. Changing
layer height without changing shell count silently thins or fattens the solid
skin. Our presets already do this; keep it that way when adding one.

**Quality's real mechanism is slow outer walls, not thin layers.** 60 vs
200 mm/s is a 3× difference and is most of where surface finish comes from.
Thin layers help fine *detail*; slow walls help *finish*. A part wanting a clean
face but no fine detail is better served by dropping `outer_wall_speed` at
0.20 mm than by going to 0.12 mm.

**Where we deliberately depart from Bambu:** `strength` raises `wall_loops` to 4
and infill to 40%, `prototype` drops infill to 10%, and every part uses the
Arachne wall generator where Bambu's P2S processes use Classic
(`print_intent.HOUSE`). Bambu ships one profile
family for general use; a part known to be load-bearing or known to be
disposable can do better than a general default. That is a considered departure,
not an oversight — but it means these are the *only* keys where our presets
contradict Bambu's own judgement, so change them with a reason. Arachne stays
because every part here was designed and judged on it: it narrows its lines to
print thin lettering, crests and petals that Classic drops. A part that wants
Classic sets `"overrides": {"wall_generator": "classic"}`.

## PLA Basic vs Matte, and other filaments

**The filament picker handles it. Do not write filament settings by hand.**
Naming the filament is enough; Studio resolves temperatures, cooling, flow and
pressure-advance from its own profile.

A part names one when it matters:

```json
{"intent": "standard", "filament": "Bambu PLA Matte @BBL P2S"}
```

With no `filament` key a part gets `Bambu PLA Basic @BBL P2S`. Verified live:
building with Matte carries `filament_max_volumetric_speed` 22 rather than
Basic's 21, straight from Bambu's profile.

What actually differs between Basic and Matte on the P2S (24 keys; the ones with
consequences):

| | Basic | Matte |
|---|---|---|
| `impact_strength_z` | 13.8 | **6.6** |
| `filament_density` | 1.26 | 1.32 |
| `filament_max_volumetric_speed` | 21 | 22 |
| `additional_cooling_fan_speed` | 70 | 100 |
| `filament_prime_volume` | 30 | 45 |

**Matte is less than half as strong in the layer-adhesion axis** — the axis that
actually breaks. Never put a `strength` part in Matte without saying so: if the
user asks for Matte on something load-bearing, tell them plainly and let them
decide. Matte is a finish choice; Basic is the structural one.

Matte also runs the part-cooling fan harder and primes more, both of which
Studio handles once the filament is named.

`DENSITY` in `lib/cadkit.py` is 1.26 (Bambu's PLA Basic figure) and feeds only
the report's comparative mass. A part printed in Matte comes out ~5% heavier
than reported; not worth a second constant.

### Silk: slow the outer wall

**When the user says a part, or one colour of it, prints in a silk filament,
set the outer wall speed in `print.json` without being asked.** The silk
presets don't do it for you. `Bambu PLA Silk` and `Silk+ @BBL P2S` cap flow at
12 mm³/s, but neither sets `outer_wall_speed`, and the clamp still allows
about 140 mm/s at 0.2 mm. So a silk part keeps `standard`'s 200 mm/s, or
`quality`'s 60, and loses its shine and the colour split. Bambu's store pages
give the speed for each line:

| filament | preset to name | `outer_wall_speed` | source |
|---|---|---|---|
| PLA Silk Multi-Color (Dual Color and Gradient, e.g. Aurora Purple 13909) | `Bambu PLA Silk @BBL P2S` (Bambu ships no Multi-Color preset; these rolls print on Silk) | `"40"` | product page: "strongly recommended" |
| PLA Silk+ (e.g. the Candy Red/Green, Gold and Silver rolls) | `Bambu PLA Silk+ @BBL P2S` | `"50"` | product page: "for the best gloss" |

- **The whole part in silk:** `"filament"` plus `"overrides": {"outer_wall_speed": "40"}`.
- **One colour slot in silk:** give that slot its preset in `colours.filaments`,
  then slow only the objects printed in it with `object_overrides`
  (`{"<object>": {"outer_wall_speed": "40"}}`). That way the other colours keep
  their own speed. A silk colour that comes from a `splits` entry shares its
  object with the other colour, so both halves get the slower speed.
- **Never make it faster.** If the intent is already slower (the bookmark
  frame's 25 mm/s), leave it alone.
- Say why in `notes` ("Silk Multi-Color: Bambu says 40 mm/s outer wall"), and
  check the build line shows the speed arrived.
- printcad can only name stock presets. If the user keeps their own Silk+
  preset (a cooler plate, no fans for the first layers), mention it when the
  part is Silk+ on the textured plate.
- Silk needs drying before use: Bambu says 55 °C for 8 h for Multi-Color. An
  AMS 2 Pro can do this.

## Overriding one setting

Intent is a starting point, not a straitjacket. `overrides` takes any key from
Bambu's own settings vocabulary and wins over the preset:

```json
{
  "intent": "quality",
  "overrides": {"enable_support": "1", "support_type": "tree(auto)"}
}
```

Use Studio's key names and its string-valued convention (`"4"`, `"40%"`, not
`4` or `0.4`). To use a different Bambu process profile as the base, set
`"process": "0.16mm Standard @BBL P2S"`.

**Filament-side values go in `filament_overrides`, not `overrides`.** Same
convention, applied last, and per-filament keys are lists — one entry per slot:

```json
{
  "filament": "Generic PETG @BBL P2S",
  "filament_overrides": {"nozzle_temperature": ["240"]}
}
```

That is how a third-party roll states numbers its base preset gets wrong — a
spool whose label caps below the preset's temperature cannot be expressed any
other way. Every value needs a source: the label, a measurement, or Bambu's own
chain. See **`third-party-filament.md`**, which also covers why picking a Bambu
profile by name similarity (`HF` is High Flow, not high quality) is how an
unknown roll gets asked to melt at twice the rate anything has established it
can.

## Different settings over part of the height

A thin or loaded band can print solid while the rest keeps its infill:

```json
{"height_ranges": {"egg_bottom": [{"from": 62, "to": 92, "set": {"wall_loops": "6"}}]}}
```

Heights are in the part's model frame, objects are named as in `part.json` (a
single-object part goes by its own name), and `set` takes process keys. Studio
shows each as a Height Range Modifier, and its CLI and MakerWorld honour it too.
It costs far less than more walls everywhere: on `parts/santa_egg_strong` 54
minutes and 28 g made the petal band solid, where 5 walls over that half took 2
hours and 81 g. `lib/heights.py` refuses a range that misses the object or sets a
key Studio doesn't know.

## Stay inside what the P2S can do

Settings are clamped to the machine in `lib/print_intent.py`, and any clamp is
reported at build time rather than applied silently. The limits that bite:

| | |
|---|---|
| layer height | 0.08–0.28 mm (0.4 nozzle), 0.04–0.14 mm (0.2 nozzle) |
| max speed X/Y | 1000 mm/s |
| PLA flow ceiling | 21 mm³/s (0.4 nozzle; 2 mm³/s on the 0.2, see below) |
| build volume | 256 × 256 × 256 mm |

**The flow ceiling is the one that catches people out.** The gantry moves at
1000 mm/s, but the hotend only melts 21 mm³/s of PLA. At a 0.42 mm line and
0.2 mm layer that is about **250 mm/s** — so asking for 500 mm/s walls is asking
for something the machine physically cannot do, and the slicer would quietly
slow it down. Never quote a speed to the user without checking it against
`print_intent.speed_ceiling(layer_height)`.

Thinner layers raise that ceiling (less material per mm), which is why `quality`
can afford detail without being as slow as it looks.

## Standard or High Flow hotend

Every 3MF names its hotend in `nozzle_volume_type`, and each filament's values
are that hotend's half of Bambu's pairs (`print_profile._select_volume_type`).
The hotend is read from Studio's own record, `nozzle_volume_types` in
`BambuStudio.conf` (found under `/mnt/c/Users/*`, `$WIN_USER` first), per
machine preset, from the printer's own report or the choice in Studio's Prepare
tab: a 0.4 may be Standard or **High Flow**; the 0.2 is always Standard (Bambu
makes no 0.2 High Flow). With no record, Standard.
`PRINTCAD_NOZZLE_VOLUME=standard` or `high flow` overrides it for one build.
The file ends in a `# MD5 checksum` line, so read it with
`print_profile.read_studio_conf`, never plain `json.loads`: until 2026-12-16
that parse failed silently and the record was never read.

Which Studio printcad drives (Linux engine or Windows), which versions are
tested, and the check to run on every Studio upgrade: **`studio-upgrades.md`**.

- **Why it matters:** until 2026-12-15 every 3MF said Standard. Studio opened
  it on the wrong hotend, and switching to High Flow made Studio drop the
  file's own filament (`... - printcad`) for the stock preset, losing every
  filament override (seen on crystal_dragon: 225 °C back to 220).
- **What differs:** PLA Basic melts 21 mm³/s on Standard, 40 on High Flow;
  Matte 22/40 and flow ratio 1.01/0.98; Bambu's process speeds are
  200–300/500–600 mm/s. Silk is 7.5 or 12 on both. Proven by Studio slice:
  `yoto_label_jig_1colour` 1 h 15 m 32 s Standard, 1 h 10 m 40 s High Flow.
- **The order of a pair** is in `fdm_filament_template_direct_dual`, pulled
  in by `include`; `fdm_filament_common` says Standard alone, so read the
  template first (`_included_variants`).
- **Not changed:** `print_intent`'s flow ceiling stays at the Standard 21
  mm³/s, so the speeds printcad sets itself are clamped conservatively.
  Speeds it leaves alone are Bambu's High Flow ones.

## Printing on the 0.2 mm nozzle

A part chooses its nozzle in `print.json`: `"nozzle": 0.2`. The default is 0.4.
Only 0.4 and 0.2 are supported; `print_intent.nozzle_of` refuses anything else.
Each intent has its own 0.2 table (`PRESETS_02`), built on Bambu's own 0.2
processes. It keeps the same shell thickness in millimetres as the 0.4 does:
two 0.4 walls are 0.8 mm, four 0.22 walls are 0.88 mm.

| intent | Bambu process | layer | walls | infill | top / bottom |
|---|---|---|---|---|---|
| `prototype` | 0.12mm Balanced Quality @BBL P2S 0.2 nozzle | 0.12 | 4 | 10% | 6 / 4 |
| `standard` | 0.10mm Standard @BBL P2S 0.2 nozzle | 0.10 | 4 | 15% | 8 / 6 |
| `quality` | 0.08mm High Quality @BBL P2S 0.2 nozzle | 0.08 | 5 | 15% | 8 / 6 |
| `strength` | 0.10mm Standard @BBL P2S 0.2 nozzle | 0.10 | 7 | 40% cubic | 10 / 8 |

`quality` also slows the outer wall to 60 mm/s and the top surface to 100 mm/s.
`strength` runs the nozzle 5 °C over the loaded filament's own temperature
(PLA Basic 220 → 225, PETG Basic 250 → 255), on either nozzle. Until
2026-12-19 it was a fixed 225, which sent PETG Basic parts out 25 °C under
Bambu's preset (an AMS sync in Studio may have masked it on the printer). A
part's own `nozzle_temperature` in `overrides` or `filament_overrides` wins.

- **Limits** (Bambu's `Bambu Lab P2S 0.2 nozzle.json`): layer 0.04–0.14 mm, line
  width 0.22 mm (first layer 0.25 mm), first layer 0.1 mm thick.
- **Flow is the limit.** PLA Basic, Matte, Silk and Silk+ all cap at 2 mm³/s on
  the 0.2, a tenth of the 0.4's 21–22. A 0.22 × 0.08 mm line tops out at about
  113 mm/s and the clamp uses that. Prints are slow: the Klbkch bookmark frame
  went from 1 h 39 m on the 0.4 to 4 h 13 m on the 0.2, and each art insert from
  about 45 m to 2 h 12 m (Studio slice, 2026-11-02).
- **Filament names stay nozzle-free** (`"Bambu PLA Matte @BBL P2S"`).
  `print_profile.filament_for` swaps in each preset's `... 0.2 nozzle` variant
  and raises `ProfileUnavailable` if Bambu ships none. A 0.4 preset on a 0.2
  machine would ask for 22 mm³/s from a hotend that melts 2.
- **Checks follow the nozzle**, read from the 3MF's `nozzle_diameter`
  (`inspect_mesh.nozzle_of`): wall floor 2 × nozzle (0.4 mm at 0.2), narrow
  openings floor nozzle + 0.05 (0.25 mm at 0.2). `report.json` carries `nozzle_mm`.
- **Layer-boundary heights move.** At 0.2 `quality` they are 0.1 + 0.08 k; at
  0.4 `quality` they were 0.2 + 0.12 k.
- **Do not carry a first-layer line-width override across.** A 0.5 written for the
  0.4 is wrong on a 0.2 part; Bambu's 0.2 base sets 0.25.
- **Colour parts work.** `./cad check` slices them with the Studio CLI exactly as
  at 0.4. The machine G-code templates come through the machine chain's `include`
  lists, because the 0.2 printer has no template files named after itself.

## Printing a part tilted

A part posed at 45 degrees prints with its layers running diagonally across the
section, so no wall is a single layer plane and a load has to cross layers
rather than follow them. Worth it on anything load-bearing; the cost is that the
part touches the bed on almost nothing and needs tree supports tuned to release
cleanly. The full recipe, reverse-engineered from a model that does this, is in
**`tilted-45.md`** next to this file — including why each support number is what
it is, and how to read `./cad check` on a part whose modelled pose is not its
printed one.

## Supports

A support printed in the part's own material welds to it. A support whose
**interface** prints in the other material (PETG against a PLA part, PLA
against a PETG one) lifts off in one piece and leaves a near-flat face — ask
for it with `"support_interface": true` in `print.json`.

The settings that make that work are also the settings that stop it clogging
the hotend, and Bambu's own P2S defaults have three of them wrong: the recipe,
the clog mechanism, and the model-shape questions that decide whether it is
worth the filament changes are in **`petg-interface.md`** next to this file.
`./cad check` FAILs a two-material interface that would clog.

`./cad check` warns when a part has genuinely steep overhang but its settings
say `enable_support=0`. Read the split before acting, as the `checks` skill says: a large
`overhang_mm2` that is almost entirely `overhang_bridge_mm2` is near-flat
bridging and prints fine unsupported — the gridfinity base does exactly this.
Only `overhang_wall_mm2` is a real support case.

When it is real, prefer **reorienting the part** over switching supports on.
Supports cost time, filament, and surface finish on the face they touch. A
chamfer under a boss prints unsupported where a square shelf does not.

## Adhesion

A part that lifts at the corners, or lets go of the plate part-way through,
asks for help in `print.json`:

```json
{"adhesion": true}
{"adhesion": {"fans": true, "brim": 5}}
```

`true` turns on `fans` and `first_layer`. Each group is opt-in because each
costs something:

| group | sets | numbers from | cost |
|---|---|---|---|
| `fans` | part fan off, both aux fans at 0, for the first 3 layers, in every filament slot | Bambu's own PETG HF, ABS and PAHT-CF presets; PLA's stop the part fan for 1 layer and run the aux fans at 40 % | the first 0.6 mm print softer, so not for face-down art |
| `first_layer` | first-layer line at Bambu's width (0.5 mm on the 0.4, 0.25 on the 0.2); first-layer infill at the first-layer wall speed (50 or 40 mm/s, not 105 or 50) | the part's own Bambu process chain | a slower first layer on a big footprint |
| `brim` | outer brim, width in mm (`true` gives 5), 0.1 mm off the part | Bambu's own `brim_width` and `brim_object_gap` | has to be cut off |

The part's own `overrides` still win over any group.

- **The P2S aux fans are run by the printer's layer-change template**, from
  `first_x_layer_fan_speed`, `close_additional_fan_first_x_layers` and
  `additional_cooling_fan_speed`. Studio 2.9's `optional_*` fan keys drive a
  second aux fan the P2S does not have, and do nothing here.
  `tests/test_adhesion.py` slices a two-filament part and reads both fans off
  the G-code.
- **No brim ears.** Studio draws them only at points placed by hand with its
  brim-ears tool, so a file that asks for `brim_ears` prints no brim at all.
- **A declared outer brim settles the bed-adhesion WARN** (under 100 mm² on the
  plate). `auto_brim` does not, because Studio decides for itself whether to
  print one.
- **Not included:** a hotter plate, because Bambu's PLA presets already run the
  plate at 55 °C against a 45 °C softening point; and a thicker first layer,
  because it moves every layer boundary that colour splits and engraving floors
  are placed against.

## Multi-colour parts

Colours are print intent too, so they live in the same `print.json`, under
`"colours"`. `colours.md` in this skill has the
schema; `lib/colours.py` writes it into the 3MF and `parts/spirit_box` is the
worked example. What matters when choosing settings:

- **A slot can be its own preset.** Plain `"#RRGGBB"` uses the part's
  `filament`; `{"colour": ..., "preset": "Bambu PLA Silk+ @BBL P2S"}` loads
  that preset into the slot, and its temperatures, flow and cooling come from
  its own preset (`print_profile._apply_presets`). Keep to one material family
  on a plate: PLA Basic, Matte and Silk mix; PETG beside PLA is the
  support-interface job, not a colour.
- **Slow one object, not the whole project.** `object_overrides` sets process
  values on one object (or `assemble` group): the bookmark frame prints at
  25 mm/s walls and a 20 mm/s top while its inserts keep the quality preset's
  speeds. First-layer speeds are plate-wide in Studio and go in `overrides`.
  Verify with the slice: `./cad check` reports each plate's estimated time.
- **Four on a plate, more across plates.** One AMS is four spools. A part with
  three plates can name seven filaments, and the user loads each plate's four
  before sending it.
- **`colours` and `"support_interface": true` cannot be combined.** Both claim
  the second filament slot; the build stops and says so.
- **Prefer a split or a plate of its own over a per-layer change.** Per-layer
  changes are refused: Bambu applies them only when every object on the plate
  prints in one filament, and then recolours the whole plate. A `splits` entry
  is one change on one object, and anything that mixes gets its own plate so
  single-colour objects don't swap every layer.
- **Black over a light colour covers in about three layers; light over dark
  shows through.** Put the dark filament on top when a split is meant to make
  engraved floors stand out.
- **A colour plan isn't done until `./cad check` says `sliced by Studio as
  planned`.** It slices with the Studio CLI and reads the filament switches
  out of the G-code. A plan that only builds has proved nothing: every wrong
  result found on the way here sliced without complaint.

## Opening the file in Studio

Two things reliably go wrong when handing a part over, and both look like the
settings failed rather than the file being opened wrong:

**Open Project, not drag-and-drop.** Studio only adopts a 3MF's embedded process
via **File → Open Project** into an empty session. Dragging a 3MF onto a plate
that already has a project loaded imports the *geometry only* and keeps the
current process — so the part silently slices at whatever the last part used.
Tell the user "New Project first, then Open Project" whenever you hand over a
file whose settings matter.

**The process shows as `<preset> - printcad`.** That suffix is deliberate and
load-bearing, not a cosmetic tag. Studio resolves `print_settings_id` against
its installed presets, and *on a match it loads that preset's values and
silently discards the file's own*. Established A/B with two files carrying
identical settings and differing only in the name: the stock name opened with
Classic walls and no ironing, the suffixed name opened with Arachne and ironing
exactly as written. `lib/print_profile.py` appends `PRESET_SUFFIX` and sets
`inherits` to the stock preset, so the file is authoritative.

**On a multi-colour part, map the filaments to AMS slots.** The 3MF names each
filament and its colour, but which tray holds it is the printer's business.
Tell the user to check the plate count, that a split object shows as two parts,
and the number of filament changes on the plate preview.

Never "fix" a part by telling the user to save a modified Studio preset — that
masks a settings-delivery bug in the pipeline behind a per-machine workaround.
If a setting is not arriving, check `print_settings_id` carries the suffix, then
diff the built config against the cached profile:

```bash
python -c "import json,zipfile; d=json.loads(zipfile.ZipFile('out/<part>/<part>.3mf').read('Metadata/project_settings.config')); print(d['print_settings_id'], d.get('wall_generator'))"
```

## Quoting print time

**Do not estimate a print time from mass.** Grams do not predict minutes: a
large thin ring is nearly all perimeter, which is slow travel-heavy printing,
while a compact solid of the same mass is fast. A "20 minute" figure given from
18 g here turned out to be 50 minutes on the plate. If the user needs a number,
say it has not been sliced, or ask them to slice it.

What *can* be said from first principles is the flow ceiling, and it is
counter-intuitive enough to be worth explaining:

| intent | layer | speed ceiling | flow |
|---|---|---|---|
| `prototype` | 0.24 | 208 mm/s | 21 mm³/s |
| `standard` | 0.20 | 250 mm/s | 21 mm³/s |
| `quality` | 0.12 | 417 mm/s | 21 mm³/s |

Every profile is pinned to the same 21 mm³/s, so **extrusion time for a given
volume is identical at any layer height**. Halving the layer height does not
double the print — thin layers put down less per millimetre, so the machine is
allowed to move proportionally faster and the two effects cancel. What actually
costs time is per-layer overhead (layer changes, travel, retractions), which is
why `quality` is a much smaller premium than it looks, and why `prototype` is
fast because it extrudes *less plastic* (2 walls, 10% infill), not because it
moves quicker.

## Files for MakerWorld

```
./cad makerworld <part>                                  # P2S and P1S
./cad makerworld <part> --printer P1S --filament "SUNLU Silk PLA+"
```

writes `out/<part>/<part>_makerworld_<printer>.3mf` and slices each to prove it.
Don't upload the part's own 3MF: MakerWorld refuses its `- printcad` filament
name. These carry Bambu's own preset names with the changes declared, for the
Standard hotend. Uploading is the user's call.

- **The P1S file is built from Bambu's P1S presets**, not the P2S's renamed: the
  process of the same layer height (`0.24mm Standard` is `0.24mm Draft` there)
  and the same filament's preset for that printer. MakerWorld offers it to the
  X1 and other P1 printers as well.
- **No-print corner:** those beds lose 18 x 28 mm at the front left. A layout
  that covers it is turned 90°; one that can't be is refused.
- **`--filament`** is for a roll with a real preset on that printer and none on
  the P2S. All of Studio's third-party presets (SUNLU, Polymaker, eSUN ...) are for
  other printers, and the build refuses a filament that isn't made for the
  printer, because Studio would swap it on opening.
- A P1S file is sliced, never printed: say so in the listing.

## The profile cache

Profiles are generated by driving Bambu Studio and cached under `out/.profiles/`,
keyed by process and filament. A key longer than 200 characters keeps its first
150 and appends a 16-hex SHA-1 of the full key (seven 0.2 colour presets made a
297-byte file name and the build died with Errno 36). The cache carries a fingerprint of the installed
Studio (app binaries plus the bundled profile version, which move separately), so
**a Studio update invalidates it automatically** — the next build says
`Bambu Studio changed since this profile was cached — regenerating` and takes the
slow path once. There is nothing to clear by hand.

If Studio is not installed, the build still produces a valid geometry 3MF and says
so; only the settings are missing, and a colour part WARNs that it could not be
sliced to verify.

## Where the values come from

**Studio's `--export-settings` reads only the preset file it is handed, not what
that file `inherits`.** The rest comes back as Studio's compiled-in defaults,
which look plausible. This was found four separate times (elephant foot and the
bed, filament values, the 0.2 nozzle, then on 2026-12-28 about 40 process keys in
every 0.4 part) because each fix patched only the values that had been noticed.

Now `print_profile._apply_bases` lays the whole machine and process chain over
the export, `_apply_presets` does the filaments, and `with_machine_gcode` puts in
the printer's own G-code. `tests/test_bambu_presets.py` holds about 300 values to
projects saved by Studio itself. **Never confirm a Bambu value by reading it out
of a printcad 3MF:** `LINE_WIDTH` was once set to 0.4 because "all 34 built 3MFs"
said so, and all 34 had the bug.

What it changed, rebuilt and sliced before and after:

| part | before | after |
|---|---|---|
| `l_bracket` | 34 m, 10.3 g | 33 m, 10.9 g |
| `spirit_box` plate 1 | 3 h 57, 103.8 g | 3 h 36, 109.2 g |
| `santa_egg_strong` | 7 h 23, 191.5 g | 7 h 39, 209.5 g |
| `wreath_hanger` | 45 m, 26.2 g | 48 m, 26.2 g |
| `fm1_knobs` (0.2 nozzle) | 4 h 47, 26.2 g | 4 h 48, 26.3 g |

Lines are 0.42 (outer) and 0.45 mm (inner and infill) for 0.4, the solid top is
1.0 mm for 0.6 (0.6 on `quality`), and supports lean on Bambu's own numbers. A
part keeps its old settings until it is rebuilt.

## Per-filament values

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

## Don't

- Don't tune settings to make a `./cad check` warning disappear — CLAUDE.md's
  rule about saying why a warning is acceptable applies here too.
- Don't set `enable_support` on a part whose overhang is all bridge.
- Don't invent key names. If unsure a key exists, check a generated profile:
  `python -c "import json,zipfile; print(sorted(json.loads(zipfile.ZipFile('out/<part>/<part>.3mf').read('Metadata/project_settings.config'))))"`
- Don't hand over settings you have not built — the numbers only reach the user
  through `./cad build`.
- Don't quote a print time you have not sliced, and don't infer one from grams.
- Don't tell the user to save a modified Studio preset to make a setting stick.
  That is a pipeline bug wearing a workaround; find out why the file is not
  authoritative instead.
- Don't hand-write filament settings (temperatures, cooling, flow, pressure
  advance). Name the filament and let Studio resolve them.
- Don't put a `strength` part in PLA Matte without flagging it — half the
  layer-adhesion strength of Basic.
- Don't print silk at the preset's outer wall speed. Multi-Color gets 40 mm/s
  and Silk+ gets 50 (see "Silk: slow the outer wall").
- Don't change layer height without moving the shell layers with it, or the
  solid skin silently changes thickness.

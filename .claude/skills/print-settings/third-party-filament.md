# Printing a filament Bambu has no profile for

Bambu ships profiles for its own rolls and a handful of `Generic` ones. A
third-party spool still has to print, and the wrong way to do it is to pick the
Bambu profile whose name looks closest.

## Name the nearest generic, then state the differences

```json
{
  "intent": "quality",
  "filament": "Generic PETG @BBL P2S",
  "filament_overrides": {
    "nozzle_temperature": ["240"],
    "nozzle_temperature_initial_layer": ["245"],
    "filament_max_volumetric_speed": ["10"]
  }
}
```

`filament` picks the base Studio resolves — temperatures, cooling, pressure
advance, the whole chain. `filament_overrides` is applied on top, last, after
the intent preset and the part's own `overrides`. Use Studio's key names and
its string-valued convention; per-filament keys are **lists**, one entry per
slot (`["240"]`, not `"240"`).

**Every value needs a source.** A number off the spool label is evidence; a
number that felt about right is how a roll gets run above its rated
temperature. Say in `notes` where each came from.

## Why not just pick the closest Bambu profile

Because the names describe formulations, not quality tiers.

| | Bambu PETG HF | Bambu PETG Basic | Generic PETG |
|---|---|---|---|
| nozzle | 245 | 250 | 255 |
| first layer | 230 | 245 | 255 |
| max flow | **21 mm³/s** | 15 | 12 |
| density | 1.28 | 1.25 | — |

**HF is High Flow.** It carries its own flow-calibration coefficients
(`hole_coef_*`, `counter_coef_*`, present in no other PETG profile) that
describe *that polymer's* die swell, and it is rated to melt nearly twice as
fast as Generic PETG. Putting an unknown roll on it asks that roll to melt at a
rate nothing has established it can, and under-melted PETG at high flow packs
the melt zone — the same failure the `petg-interface.md` clog came from.

`Generic PETG @BBL P2S` is the conservative ancestor and the one Bambu ships
for exactly this case. It is still not automatically safe: it runs **255 °C**,
which is above the rated maximum printed on some rolls.

## The suffix is what makes any of this work

`filament_overrides` would be inert without it. Studio resolves
`filament_settings_id` against its own installed presets and, on a match,
**loads that preset's values and silently discards the file's**. This is the
same mechanism already documented for `print_settings_id` in `SKILL.md`, and
the filament side of it went unfixed for a while: a `strength` part wrote
`nozzle_temperature 225` into the 3MF and Studio's dialog showed the stock 220.

`lib/print_profile.py::_finalise` now appends `PRESET_SUFFIX` to every entry in
`filament_settings_id`, so a part arrives naming
`Generic PETG @BBL P2S - printcad` and Studio treats the file as authoritative.
Two tests pin it: `test_filament_settings_id_carries_the_preset_suffix` and
`test_filament_overrides_reach_the_file`.

If a filament value is not arriving, check the suffix is on the id before
anything else — and never fix it by having the user save a modified Studio
preset, which hides a pipeline bug behind a per-machine workaround.

## The rolls this project has

### Giantarm PETG 1.75 mm "New White"

Bought before the P2S, sealed until 2026-09-11, then run through an AMS drying
cycle. Defined as `print_intent.GIANTARM_PETG` on
`GIANTARM_PETG_BASE = "Generic PETG @BBL P2S"`; the desiccant family prints
with it.

Off the label: `PETG 1.75 mm ± 0.03`, `325 m ± 10 m` per 1 kg,
**printing temp 220–250 °C**. The label states no bed temperature and gives no
drying advice.

| key | value | why |
|---|---|---|
| `nozzle_temperature` | `240` | Generic PETG's stock 255 is **above this roll's own 250 ceiling**. 240 sits inside the stated range with margin at both ends. |
| `nozzle_temperature_initial_layer` | `245` | Hotter for bed adhesion, still under the label's maximum — deliberately, and only by 5 °C. |
| `filament_max_volumetric_speed` | `10` | Under Generic's 12, far under HF's 21. An unknown roll is the wrong place to chase flow. |

**These are conservative placeholders, not calibrated values.** No temperature
tower has been run on this roll. If it strings, under-extrudes or delaminates,
that is a calibration result worth recording here — do not just nudge the
number.

What is *not* overridden, and why: bed temperature is left at Bambu's PETG
chain value (70 °C hot plate), because the label says nothing and Bambu's
figure is the better evidence. `filament_flow_ratio` is left alone — Studio
exports `1` for one filament and `0.98` for two, neither matching the `0.95`
in `Generic PETG @base`, and the rule producing those is not understood. Do not
override a value whose mechanism you cannot explain.

### SUNLU Silk PLA+ Tri-Color 1.75 mm (2026-12-15)

Sold in several colourways (e.g. Red/Yellow/Green, Blue/Green/Purple) —
coextruded, so one preset covers them all; colour is set per AMS slot.

Off the label: **205–215 °C at 50–100 mm/s, 215–230 °C at 100–200 mm/s**,
bed 50–60 °C, spool good to 70 °C.

A Studio user preset on `Generic PLA Silk @BBL P2S` can hold these values for
printing by hand, but printcad can't name a user preset, so a part states the
same differences itself:

```json
{
  "filament": "Generic PLA Silk @BBL P2S",
  "overrides": {"outer_wall_speed": "40"},
  "filament_overrides": {
    "nozzle_temperature": ["225"],
    "nozzle_temperature_initial_layer": ["225"],
    "textured_plate_temp": ["60"],
    "textured_plate_temp_initial_layer": ["60"]
  }
}
```

| key | value | why |
|---|---|---|
| `nozzle_temperature` | `225` | Chosen for gloss: silk shines more when hotter, so the upper band. The label's speed bands describe how fast the hotend can melt, not a ceiling for slow walls. 225 keeps 5 °C under the label's 230 max for stringing margin. Was 215 (the slow band) until 2026-12-15. |
| `nozzle_temperature_initial_layer` | `225` | Same as the rest of the print, inside the label's 205–230. |
| `textured_plate_temp` | `60` | The label's maximum: the most first-layer grip the roll allows, worth having in a cold room. |
| `outer_wall_speed` | `40` | Generic Silk's own description says 40–60 for gloss. Slower also keeps the tri-colour split clean. |

The 7.5 mm³/s flow cap is left alone. Nothing shows this roll melts faster.
There's no 0.2 nozzle variant of Generic PLA Silk, so these rolls print on
the 0.4 only. No temperature tower has been run yet. If it strings or overhangs droop, step down to 220 before changing anything else. If it's still dull, try 230 (the label max).

## Cautions for PETG generally

- **`filament_metal_stickiness` is `High`** on every PETG in Bambu's chain.
  PETG bonds hard to smooth PEI — use the textured plate, and do not squash the
  first layer chasing adhesion.
- **Drying.** `fdm_filament_pet` declares 65 °C for 12 h. PLA's default is
  40 °C, so an AMS cycle left on a PLA setting dries PETG poorly. Check which
  temperature actually ran.
- **`temperature_vitrification` is 70 °C** against PLA's 45 — PETG is the more
  heat-tolerant of the two, which matters for a part that sits in a warm room.

## Don't

- Don't pick a Bambu profile by name similarity. HF is a formulation, not a
  grade.
- Don't write a temperature above the spool label's stated maximum.
- Don't override a value you cannot source — label, measurement, or Bambu's own
  chain.
- Don't hand-write what naming the filament already resolves. Override the
  differences, not the whole profile.
- Don't treat conservative defaults as calibrated. Say which they are.

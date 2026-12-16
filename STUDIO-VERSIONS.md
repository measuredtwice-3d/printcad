# Bambu Studio versions

printcad asks Bambu Studio's own command line for each 3MF's print settings
and slices colour parts with it, so it depends on the Studio version. These
are the versions it is tested on. Another version works, but its settings may
differ in ways nothing here has checked: `./cad doctor` and `./cad --version`
say which Studio is being driven and whether it is tested.

| Studio | Profiles | Tested | Notes |
|---|---|---|---|
| 02.09.02.65 | 02.09.00.89 | yes (printcad 0.1.0) | current |
| 02.07.01.62 | 02.07.00.08 | until printcad 0.1.0 | no longer tested |

How a new version gets onto this list: `.claude/skills/print-settings/studio-upgrades.md`.

## 02.07.01.62 -> 02.09.02.65

**What changed for printcad**

- **A third P2S extruder variant**, "Direct Drive E3D High Flow", after Standard
  and High Flow: every per-variant process and filament list went from 2 entries
  to 3, machine limits from 4 to 6. Bambu's own values for the new variant copy
  High Flow's. printcad pads a part's 2-entry override with its last (High Flow)
  value, and finds the hotend by name, not position.
- **New per-filament keys** without the `filament_` prefix (effect_plate_temp,
  fins_extrude_safe_temp, impact_strength_z, override_process_overhang_speed,
  pre_start_fan_time and others). printcad now reads the set from the installed
  presets instead of a hand-kept list, which also caught eight keys missed
  since 2.7.
- **First-layer infill has its own width** (`initial_layer_infill_line_width`);
  `initial_layer_line_width` no longer covers it, and the export carries 0. The
  adhesion option sets both.
- **P2S machine speed limit 600 -> 1000 mm/s.** The flow limit is lower at any
  practical layer height.
- `nozzle_type` was removed from the machine profile; printcad never read it.
- **Fixed in Studio:** objects assigned to a filament other than the first
  printed at the first filament's temperature (Bambu #12010).

**New options worth trying** (not used by printcad yet):
`tree_support_tip_diameter`, `cross_part_color_penetration` (on by default;
colour plans slice as planned with it), prime-tower tuning
(`prime_tower_*`), `counterbore_hole_bridging`, `conformal_infill`,
`periodic_modifier`, `sub_top_surface_pattern` (default now monotonic).

**Proven:** unit and Studio-slicing tests; every example part rebuilt and
checked; a six-filament project saved by 2.9 itself compared key by key with
printcad's build; the Linux engine's export and slices matched Windows
Studio's to 0.04 g.

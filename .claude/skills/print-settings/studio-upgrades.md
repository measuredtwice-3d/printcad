# Upgrading Bambu Studio

printcad drives Bambu Studio's command line, and every Studio release can
change the settings it exports: list lengths, new per-filament keys, new
defaults, limits. The profile cache regenerates on its own when Studio changes
(`studio_fingerprint`), so a break arrives silently in the next build. Run
this check **before** upgrading the Studio you print from, or straight after.
Studio also updates its presets inside the app, separately from the app
version (AppData `system/` on Windows): treat that as an upgrade too.

## The check

1. **What's out:** `scripts/studio-watch.sh` lists releases, marking the installed,
   tested and already-reviewed ones.
2. **What changed:** `scripts/studio-watch.sh diff v<old> v<new>` fetches the new
   Linux engine if needed and writes `out/studio-diffs/<old>_to_<new>.md`: P2S
   presets added/removed, keys added/removed/changed, lists that changed length,
   config options added/removed, the release notes in between, and **flags** for
   what printcad depends on: per-filament keys `colours.per_filament_keys()`
   misses, machine limits vs `print_intent.MAX_SPEED_XY`, the hotend order in
   `fdm_filament_template_direct_dual*`. Read the flags first, then the notes.
3. **Fix and prove:** with the new version driven (`PRINTCAD_BAMBU_STUDIO` at the
   new engine, or after upgrading), run `./cad test`,
   `PRINTCAD_STUDIO_TESTS=1 ./cad test` and `./cad sweep --build`. Every change
   against the baseline must be explained before `--baseline` records it; every
   colour plan must still slice as planned.
4. **Ask Studio itself:** build a multi-colour part, open it in the new Studio,
   File > Save Project As, then
   `scripts/compare_saved.py out/<part>/<part>.3mf <saved>.3mf`. A key Studio
   saves once per filament that printcad doesn't widen, a list of the wrong
   length, or a value Studio changed on load is a finding. This found two
   things on 2.9 that the tests and the sweep had not.
5. **Refresh the ground truth:** save an untouched P2S project from the new Studio
   and update `tests/fixtures/studio_saved/` from it, so
   `tests/test_bambu_presets.py` compares with what that version saves.
6. **Record it:** add the version to `version.TESTED_STUDIO`, a section to
   `STUDIO-VERSIONS.md` (what changed, what printcad did about it, new options
   worth trying) and a line to `CHANGELOG.md`.

Copy an installed Studio's `resources/profiles/BBL` before upgrading it if no
Linux engine of that version exists, so step 2 has the old tree:
`PRINTCAD_STUDIO_SNAPSHOTS/<version>/install/BBL` (default `out/studio-snapshots`).

## Rules learned on 2.7 -> 2.9

- **Never index a per-variant list by position you assumed.** 2.9 added a third
  extruder variant (E3D High Flow) to every P2S list; look the hotend up by name
  in the included template's `filament_extruder_variant`.
- **Never trust a hand-kept key list.** Per-filament keys come from the
  installed filament presets (`colours.per_filament_keys`); the hand list only
  covers keys a Studio-saved project shows per filament that no preset defines.
- **Export list lengths lie.** With six filaments loaded, the export returned
  some per-filament lists two long; `_apply_presets` pads short lists, then gives
  each slot its own preset's value.
- **A 3MF should come from the Studio version that opens it.** `find_studio`
  uses the Linux engine only when its version matches the Windows Studio.

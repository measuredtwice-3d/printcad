# Changelog

What changed in each printcad release that a user would notice. Versions are
[SemVer](https://semver.org): before 1.0, a MINOR bump (0.2.0) may change
commands or file formats (`print.json`, `spec.json`, `part.json`); a PATCH
bump (0.1.1) only fixes. Each release names the Bambu Studio version it is
tested on ([STUDIO-VERSIONS.md](STUDIO-VERSIONS.md)).

## [Unreleased]

- **Fix: every 0.4 mm part carried about 40 wrong process settings.** Bambu
  Studio's `--export-settings` ignores what a preset inherits, so parts printed
  with Studio's built-in defaults: 0.4 mm lines where Bambu uses 0.42 and 0.45, a
  0.6 mm solid top for 1.0, and wrong support, ironing and seam values. Parts now
  get Bambu's own, checked against projects saved by Studio. **Rebuilding a part
  changes how it prints:** a little more plastic (up to 9% on the parts measured).
  The Arachne wall generator is kept on purpose; `"wall_generator": "classic"` in
  a part's `overrides` turns it off.
- `./cad makerworld <part>` writes print files MakerWorld accepts, for the P2S and
  the P1S, and slices each one to prove it.
- `print.json` `height_ranges` prints part of an object's height with other
  settings, such as a solid band where a part is thin.
- Third-party filament presets (SUNLU, Polymaker and others) are found, and a
  filament that isn't made for the printer is refused.
- 3MFs carry the printer's real start, end and filament-change G-code.
- Fix: the `strength` intent raised the nozzle to a fixed 225 °C (PLA's 220 + 5)
  whatever the filament, so a PETG part printed 25 °C under Bambu's own preset.
  It is now +5 °C over the loaded filament's own temperature.

## [0.2.0] - 2026-12-23

Tested with Bambu Studio 02.09.02.65.

- The dragon_egg example, revised after its first print: 1.5 mm smaller, a 3.2 mm shell (4.4 round the joint), and a splayed two-row crown that the top's first row nests into, hiding the seam. The README tells the story with renders of each try.
- `egg.scad` can now build a larger egg with deep, creased scales that line up from base to point (`nested`, `keel_h`, `scale_len` and others). The defaults still build the same example egg. The README story is shorter and ends with the third print, now on MakerWorld.
- New: `./cad flush` adds flush objects to a multi-colour plate, so the purge from colour changes prints something useful. It takes a part or any Bambu Studio project, finds room for the models you name, sets Studio's flush options on them, and slices to show the waste saved beside the extra filament and time. A part can list its own as `flush_objects` in `print.json`. The README has a worked example.

## [0.1.1] - 2026-12-16

Tested with Bambu Studio 02.09.02.65.

- Security: upgrades Pillow to 13.0.0, certifi, urllib3 and the OCP CAD Viewer
  (4.4.0), which drops tornado and Werkzeug altogether. Run `uv sync` after
  updating. The VS Code extension should be 4.4.0 too. The browser-only viewer
  is now a separate package:
  `uv run --with ocp-viewer python -m ocp_viewer --port 3939`.
- `./cad build` finds the OpenSCAD snapshot in `~/.local/bin` even when a
  shell leaves it off PATH (it used to fall back to Ubuntu's 2021.01 and grind
  through CGAL for minutes), and warns when the OpenSCAD it runs has no
  Manifold backend. `./cad doctor` shows which OpenSCAD it found and WARNs on
  a slow one. `PRINTCAD_OPENSCAD` picks one by hand.
- The build's settings line says when a part's `print.json` names no filament
  and Bambu PLA Basic is being used by default.
- README leads with remixing downloaded models, the gallery beside it, and the
  dragon egg's design conversation. It opens on six real parts made with
  printcad instead of the demo parts, and shows two real `views.png` sheets.
- The `l_bracket` and `cable_arch` examples are gone. `setup.sh` checks
  build123d directly and self-tests against `tray`.
- New example part `dragon_egg`: a two-part scaled egg with a collision-tested
  twist lock, and its full design record in `process/PROCESS.md`.

## [0.1.0] - 2026-12-16

The first public release. Tested with Bambu Studio 02.09.02.65.

- **The loop:** describe a part to Claude; it writes build123d or OpenSCAD in
  `parts/<name>/`, and `./cad all` builds, measures and renders it, handing back
  a 3MF that opens in Bambu Studio with the print settings already in it.
- **Checks on every build:** closed surface, bodies, build volume, mass, bed
  contact and first-layer lip, overhangs split into bridging and steep wall,
  bridge spans, wall thickness, narrow openings, hole margins, orientation,
  folded surfaces, support agreement, and whatever `spec.json` declares
  (dimensions, fits, retention, slots, contacts).
- **Print settings from Bambu Studio itself**, by intent (prototype, standard,
  quality, strength), clamped to what the P2S can do; 0.4 and 0.2 nozzles;
  Standard or High Flow hotend from Studio's own record; third-party filament
  recipes.
- **Multi-colour parts** declared in `print.json`: filaments per object, plates,
  height splits, inlays and surface paint, verified by a real Studio slice that
  fails unless every plate prints in the planned filaments.
- **Bambu Studio's Linux engine**, run headless in WSL or on Linux, so the full
  pipeline works without Windows; Windows Studio is used when versions differ.
- **Install:** `install.sh` one-liner, `setup.sh` (re-runnable), and
  `./cad doctor`, which checks every dependency and says how to fix what's
  missing. `./cad --version`; every 3MF records the printcad version and
  commit that built it.
- **Studio upgrades:** `scripts/studio-watch.sh` and `scripts/studio_diff.py`
  report what a new Studio release changes for printcad; the check is in
  `.claude/skills/print-settings/studio-upgrades.md`.
- **Examples:** colour knobs, cable arch, L bracket, tray, gridfinity bin and
  baseplate; a browser viewer (`./cad web`); a sweep over every part against a
  committed baseline; a publish guard for forks.

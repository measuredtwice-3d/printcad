# Setting printcad up

The short version is the README's Quick start: `install.sh`, or clone and run
`./setup.sh`, then `./cad doctor`. This page is the detail behind it.

## What this gives you

An agentic CAD loop. You describe a part in plain English, Claude writes it as
`build123d` (Python) or OpenSCAD source, and a pipeline **measures** the result —
watertight, dimensions against an asserted spec, wall thickness, overhangs split
into self-supporting bridge vs. genuine steep wall, bed contact area, mass. Claude
reads those numbers and iterates before showing you anything.

The point is that the agent gets **objective feedback**, not just its own opinion of
a render. That is what stops it confidently handing you a part with a hole in it.

## Where it runs

**Ubuntu 22.04 or newer on x86_64**, either natively or in **WSL2 on Windows**.
On Windows, open the folder in VS Code *through WSL* (`code .` from the WSL
shell, with the WSL extension) and run `claude` there; Bambu Studio for
printing stays on Windows, where you open the finished 3MF.

## What setup.sh installs

`./setup.sh` is safe to re-run; it skips what is there, so re-running is also
how to update. In order:

1. **System libraries** with `apt-get` (asks for sudo once): curl, git,
   libgl1, libglu1-mesa, libfontconfig1, fonts-dejavu-core, libwebkit2gtk-4.1-0
   (Bambu Studio's Linux build links it even headless), and Node.js where
   Ubuntu's package is 14 or newer (24.04+).
2. **uv** and the **Python environment** from `uv.lock` (uv fetches Python 3.12).
3. **OpenSCAD**, a nightly AppImage — much faster at rendering than the distro
   release, and every build shells out to it.
4. **BOSL2**, into OpenSCAD's library folder.
5. **Bambu Studio's Linux engine**, the AppImage from Bambu's GitHub releases,
   extracted to `~/.local/opt/bambustudio-<version>`. If Bambu Studio is
   installed on Windows, the same version (a 3MF should come from the Studio
   that opens it); otherwise the newest version printcad is tested on.
   `PRINTCAD_NO_LINUX_STUDIO=1 ./setup.sh` skips it.
6. A **self test** (one build123d and one OpenSCAD part), then **`./cad doctor`**,
   whose exit status setup.sh returns.

## ./cad doctor

One line per dependency: `ok`, `WARN` (optional, says what you'd gain) or
`MISS`, what it's needed for, and the exact command that fixes it. It exits 1
while anything required is missing. It is the authoritative list; this page
and the README follow it.

## Which Bambu Studio printcad uses

printcad asks Bambu Studio's command line for each part's full print profile
and slices colour parts with it. It looks for, in order:

1. `PRINTCAD_BAMBU_STUDIO`: a Studio directory of either kind, used as given.
2. The Linux engine whose version matches the Windows Studio, if any.
3. Windows Studio at `C:\Program Files\Bambu Studio` (seen from WSL), driven
   through `cmd.exe`, when no Linux engine matches its version.
4. With no Windows Studio, the newest Linux engine.

`PRINTCAD_STUDIO_ENGINE=linux` or `windows` forces the kind. `./cad --version`
says which one is in use. The Standard/High Flow hotend comes from Windows
Studio's own record (`BambuStudio.conf`); without one, Standard.
`PRINTCAD_NOZZLE_VOLUME=standard|high flow` overrides it.

Tested Studio versions and what each changed: [STUDIO-VERSIONS.md](STUDIO-VERSIONS.md).
Before upgrading Studio, run the check in
`.claude/skills/print-settings/studio-upgrades.md`.

## Make it yours

**`.claude/skills/`** — the important part. The skills hold the FDM design rules,
fitting real objects, remixing, print settings and reading the checks, and
Claude loads each when the work needs it. They are written for a Bambu P2S;
**read them and edit them for your printer.** Much of it was learned on prints
that failed; the fit and fdm-design skills are worth keeping whatever you print on.

**`CLAUDE.md`** — the agent's standing instructions: the workflow and the rules
that apply to every task. Other agents read [AGENTS.md](AGENTS.md) first.

**`lib/cadkit.py`** — `BED_*` and `DENSITY`. Set to your printer. The checker
fails a part that will not fit the plate, so a wrong bed size gives false failures.

**`lib/inspect_mesh.py`** — `NOZZLE`, `MIN_WALL`, `OVERHANG_LIMIT_DEG`,
`BRIDGE_LIMIT_DEG`. The thresholds behind the warnings.

## The example parts

`parts/` holds seven worked examples: `l_bracket` (build123d), `tray`
(OpenSCAD), a gridfinity bin and baseplate that are nothing but parameters in
`part.json`, `colour_knobs` (a six-filament colour plan), `cable_arch` (a
design its checks changed) and `dragon_egg` (a two-part egg with a twist lock,
whose `process/PROCESS.md` records the whole design conversation). `setup.sh` self-tests against the first two, so keep
those. Your own parts go alongside them; `./cad new <name>` scaffolds one.

## Gotchas

**Opening a 3MF.** Use File → Open Project in Bambu Studio; dragging it onto an
open project keeps that project's settings instead of the file's. From WSL,
`explorer.exe .` opens the current folder in Windows Explorer.

**Fonts.** OpenSCAD `text()` needs fonts installed in Linux; setup installs
DejaVu. Others: `sudo apt install fonts-<name>`.

**`out/` is generated.** Never edit it, safe to delete, gitignored.

**The viewer.** `views.png` and `./cad web` always work. The optional OCP CAD
Viewer panel needs VS Code attached to WSL, not opened natively on a network
path; see `.claude/skills/cad-viewer/`.

## Credits

See the README's Credits: gridfinity-rebuilt-openscad (Kenneth Hodson, MIT,
after Zack Freedman's Gridfinity), support-fins (MIT), BOSL2 (BSD-2), three.js
and three-mesh-bvh (MIT), build123d, OpenSCAD, trimesh, VTK, and Bambu Studio
(AGPL-3.0, downloaded from Bambu's releases, not included).

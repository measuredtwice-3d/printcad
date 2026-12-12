# Bootstrapping printcad on a new machine

For a Windows + WSL + VS Code + Claude Code setup, which is what this was built on.
Linux and macOS work too; only the WSL notes differ.

## What this gives you

An agentic CAD loop. You describe a part in plain English, Claude writes it as
`build123d` (Python) or OpenSCAD source, and a pipeline **measures** the result —
watertight, dimensions against an asserted spec, wall thickness, overhangs split
into self-supporting bridge vs. genuine steep wall, bed contact area, mass. Claude
reads those numbers and iterates before showing you anything.

The point is that the agent gets **objective feedback**, not just its own opinion of
a render. That is what stops it confidently handing you a part with a hole in it.

## Prerequisites

| | |
|---|---|
| Windows | WSL2 with Ubuntu 22.04+ |
| VS Code | with the **WSL** extension, opened *inside* WSL |
| Claude Code | `npm i -g @anthropic-ai/claude-code`, or the VS Code extension |
| Slicer | Bambu Studio on **Windows**, not in WSL, at its default `C:\Program Files\Bambu Studio` (or set `PRINTCAD_BAMBU_STUDIO` to the folder as WSL sees it, e.g. `/mnt/d/Bambu Studio`). printcad drives it from WSL to generate print profiles and to slice multi-colour parts in `./cad check`. Without it, builds still give a geometry-only 3MF and colour parts WARN unverified. |

Everything else `setup.sh` installs.

## Install

```bash
git clone --recurse-submodules https://github.com/measuredtwice-3d/printcad.git printcad
cd printcad
./setup.sh
```

If you cloned without `--recurse-submodules`, `setup.sh` fetches them anyway.

The script installs uv, the Python environment, an OpenSCAD **nightly** (much
faster at rendering than the distro release — it matters, every build shells out
to it), BOSL2, then self-tests by building one part in each engine.

## Then

1. Open the folder in VS Code **through WSL** (`code .` from the WSL shell).
2. Install the **OCP CAD Viewer** extension. `.vscode/settings.json` already
   points it at port 3939 and autostarts it. Every build pushes the shape to that
   panel at 0.01 mm tessellation, so you watch the agent iterate live.
3. Run `claude` in the repo root and describe a part.

## Make it yours

**`lib/cadkit.py`** — `BED_*` and `DENSITY`. Set to your printer. The checker
fails a part that will not fit the plate, so a wrong bed size gives false failures.

**`lib/inspect_mesh.py`** — `NOZZLE`, `MIN_WALL`, `OVERHANG_LIMIT_DEG`,
`BRIDGE_LIMIT_DEG`. The thresholds behind the warnings.

**`CLAUDE.md`** — the important one. This is the agent's standing instructions:
the workflow, the FDM design rules, the traps. It is written for a Bambu P2S and
for how this project works. **Read it and edit it** — it is the difference between
an agent that produces printable parts and one that produces plausible-looking
STLs. Much of it was learned the expensive way; the "traps" and "getting a part to
fit a real object" sections are worth keeping whatever printer you are on.

## The example parts

`parts/` holds six worked examples: `l_bracket` (build123d), `tray`
(OpenSCAD), a gridfinity bin and baseplate that are nothing but parameters in
`part.json`, `colour_knobs` (a six-filament colour plan) and `cable_arch` (a
design its checks changed). `setup.sh` self-tests against the first two, so keep
those. Your own parts go alongside them; `./cad new <name>` scaffolds one.

## Gotchas

**WSL and the viewer.** The OCP CAD Viewer runs in the VS Code window; VS Code must
be attached to WSL, not running natively on Windows against a network path. If the
panel stays blank, that is usually why — see `.claude/skills/cad-viewer/`.

**Slicing stays on Windows.** WSL has no printer access. The loop ends at
`out/<part>/<part>.3mf`, carrying the geometry and a full P2S profile; open it in
Bambu Studio on the Windows side with File → Open Project (dragging it onto an
open project keeps that project's settings). From WSL,
`explorer.exe .` opens the current folder in Windows Explorer.

**Fonts.** OpenSCAD `text()` needs fonts installed in WSL. `sudo apt install
fonts-dejavu` if text renders as boxes.

**`out/` is generated.** Never edit it, safe to delete, gitignored.

## Credits

Gridfinity geometry is [gridfinity-rebuilt-openscad](https://github.com/kennetek/gridfinity-rebuilt-openscad)
by Kenneth Hodson (MIT), vendored as a submodule. Gridfinity itself is Zack
Freedman's. BOSL2 is BSD-2. The support-fin engine in `libs/support-fins/` is
[gittrahan/support-fins](https://github.com/gittrahan/support-fins) (MIT). The bridge-span
measurement follows earthtojake/text-to-cad (MIT).

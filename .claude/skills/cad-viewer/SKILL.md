---
name: cad-viewer
description: Drive the OCP CAD Viewer panel in VS Code for a printcad part — push at high tessellation resolution, section or crop down to one feature, and diagnose a viewer that is not updating. Use when a part is nearly right and the question is what is happening at a specific corner, when a curve or fillet looks faceted in the panel, or when the user says the viewer is stale, low-res, or not showing their change.
---

# Driving the OCP CAD Viewer

The viewer is the user's window onto the part while you work. It is *their*
channel, not yours — `report.json` and `views.png` remain what you read, because
they work whether or not a panel is open. But a viewer showing a coarse or stale
model actively misleads the person watching, and a section view is often the
fastest way for the two of you to look at the same problem.

## The command

```bash
./cad show <part> [options]
```

It reads what `./cad build` already produced — `out/<part>/<part>.step` for a
build123d part, falling back to the `<part>.3mf` mesh otherwise — so it never
rebuilds and never changes a file. Safe to run repeatedly.

| option | what it does |
|---|---|
| `--detail MM` | target chordal error, default 0.01 mm |
| `--deviation D` | raw ocp_vscode deviation, overrides `--detail` |
| `--draft` | coarse and instant, for a mesh heavy enough to lag the panel |
| `--section AXIS=VAL[:low\|high]` | cut in geometry; `z=12` keeps everything below z=12, `z=12:high` keeps above |
| `--crop X0,Y0,Z0,X1,Y1,Z1` | keep only what is inside this box |
| `--view NAME` | `keep` (default), `iso`, `top`, `bottom`, `front`, `rear`, `left`, `right` |
| `--render PNG` | contact-sheet the sectioned shape — **this is the one you can read** |
| `--screenshot PNG` | capture what the panel is currently showing |
| `--clear` | empty the viewer first |

Negative numbers need the `=` form, or argparse eats them as flags:
`--crop=-24,-60,0,20,0,38`, not `--crop -24,...`.

## Resolution

ocp_vscode's default `deviation=0.1` is coarse enough that a fillet reads as a
chamfer and a 20 mm hole as a polygon. `emit()` and `./cad show` now push at
0.01 mm instead. The deflection actually applied is

```
chordal error (mm) = (xsize + ysize + zsize) / 300 * deviation
```

so `deviation` is a *relative* factor — the same number is coarser on a bigger
part. That is why `--detail` takes millimetres and inverts the formula for you;
prefer it over `--deviation`.

Measured on `solar_visor` (172 x 148 x 55 mm), to show what the numbers buy:

| setting | chordal error | vertices |
|---|---|---|
| ocp_vscode default, `--draft` | 0.125 mm | 3 206 |
| printcad default | 0.0125 mm | 11 460 |
| `--detail 0.005` | 0.0063 mm | 15 294 |

The first step is where the win is — 10x finer for 3.6x the geometry. Past that
it is diminishing: `--detail 0.005` adds a third more triangles for a difference
you will struggle to see, so spend it only on a specific curved feature you are
actually judging, usually alongside `--crop`.

Two things this does **not** fix, so do not reach for resolution when the real
cause is one of these: an STL that is genuinely faceted (the export tolerance in
`lib/cadkit.py` governs that, not the viewer), and a model that is simply wrong.

## Before you reach for a render at all

`./cad probe <part> --map z=<z> --box x0,y0,x1,y1` is the first thing to reach
for on a cut feature or an engraving, and it costs no image tokens. A render of
a 0.8 mm engraving is blank floor; a render of a slot bank looks identical
whether the slots are 1.60 mm or 0.64 mm wide. Thirty lines of ASCII
containment map show a label's handedness, a groove cut through it, and a glyph
running off the edge, all at once.

```bash
./cad probe ws2812_gauge --map z=1.35 --box 26,0,34,12.8   # do the labels read forward?
./cad probe micro_tray --widths z=2.6                      # will this engraving print?
./cad probe upper_stretcher --section z=0.5..7.4           # every interior ring, with margins
```

Section and crop in the viewer when the question is a *shape* — a fillet, a
blend, whether two solids merged. Probe when the question is a *fact*.

## Looking at one feature

Sections are cut in **geometry**, not in the viewer's clip sliders. The panel's
own clipping only applies while its Clip tab happens to be open, which makes it
useless to drive from a script — and a boolean cut can be rendered to a PNG as
well as shown, so you get to see it too.

```bash
# Is the interior wall actually 2 mm, and did the boss merge with the floor?
./cad show mr_case --section y=0:high --render section.png

# Just the corner boss that will not fillet, at 0.005 mm
./cad show mr_case --crop=100,-60,0,144,-20,38 --detail 0.005 --render boss.png
```

`--render` writes into `out/<part>/` for a relative path. Read it with the Read
tool — a section render is frequently the thing that settles a question
`views.png` cannot, because `views.png` only ever shows the outside.

## When the viewer is not updating

Work down this list rather than guessing:

1. **Is a panel open at all?** `./cad show <part>` prints the port it pushed to,
   or the reason it could not. Silence used to be the bug; it now always says.
2. **Was the part an OpenSCAD one?** Those had no way to push and the panel kept
   showing the previous part. `./cad build` now pushes the mesh for them too —
   it costs a few seconds to read the STL back as a shape.
3. **Did the build fail?** A failed build leaves the last good geometry on
   screen, which reads exactly like "it did not update". Check the build output.
4. **Stale objects in the tree.** `./cad show <part> --clear` empties it first.
5. **Wrong port.** The extension records its port in `~/.ocpvscode`;
   `lib/viewer.py` reads it from there. Override with `PRINTCAD_VIEWER_PORT`.

`PRINTCAD_NOVIEW=1` disables every push, for a batch run or when the panel is
in the way.

## Screenshots

`--screenshot` captures the panel as it stands — the user's camera, their
zoom, their tab. It is useful for looking at something *together* ("here is what
I am seeing"), and unreliable as a measurement: it is blank if the panel is not
rendered, and it does not honour a camera you asked for in the same call.

Never substitute it for `./cad check` and `./cad view`. A part is not ready
without a passing check in the same turn, and a screenshot is not a check.

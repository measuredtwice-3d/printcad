---
paths:
  - "parts/**/*.py"
  - "lib/cadkit.py"
---

# build123d and OpenCascade traps

- **Fillet and chamfer before any cut that splits the edge loop.** A notch through a
  rim breaks it into separate loops and OCC will not fillet across the break. Two
  failures that looked like bad geometry were purely ordering.
- **Keep fillet radius under half the local wall thickness.** Two fillets meeting in
  the middle of a 2 mm wall degenerate the face and the operation fails.
- **Verify with point containment, not renders** — declared as `points` in
  `spec.json`, so it runs on every check. Scratchpad containment is exploration
  only; a fact worth asserting once is worth asserting on every build.
- A smooth contoured rim is easiest as a **cylinder subtraction**: choose the radius
  so the cylinder's surface sits at the depth you want on the centreline and meets
  the rim line at the edge, and it blends with no step. Same trick works for a
  saddle — one cut per wall.

## emit() and the viewer

`emit()` also pushes the shape to the OCP CAD Viewer panel in VS Code, so the user sees
each iteration live while you work. It is best-effort — if the panel is closed the push
is discarded and the build still succeeds. Never let a viewer problem block a build, and
do not treat the viewer as your own feedback channel: yours is `report.json` plus
`views.png`, which work whether or not anyone is watching.

Pushes go out at 0.01 mm tessellation, not ocp_vscode's coarse 0.1 default, so a fillet
in the panel looks like the fillet that will print. `./cad show` is the same push on
demand, with a resolution, a geometric section or a crop to one feature — reach for it
when a part is nearly right and the question is what is happening at one corner. Its
`--render` writes a contact sheet of the *sectioned* shape, which is how you see inside
a part; `views.png` only ever shows the outside. See the `cad-viewer` skill, which also
covers what to check when the panel looks stale.

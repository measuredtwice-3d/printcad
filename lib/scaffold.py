"""./cad new <name> — start a part with the boring parts already right.

A remix always began the same way: check-ref the download, copy its bounds into
the part by hand, invent a reference() wrapper, guess a spec, and measure the
mesh in a scratchpad script whose numbers were never written down. Every one of
those steps has cost a cycle. Rounding a bound to 2 dp cost three rebuilds on
upper_stretcher; a fourth differently-named reference() wrapper is how two parts
stopped meaning the same thing by "the mesh".

So this writes them all: the baked reference.stl, ref_bounds.scad at full
precision, a part.scad that already imports it, a spec, a print.json, and a
NOTES.md whose measurement table was taken from the mesh rather than estimated
from a render.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import trimesh

import import_ref


def add_parser(sub) -> str:
    p = sub.add_parser(
        "new",
        help="scaffold parts/<name>/ — with --remix, from a downloaded mesh "
             "(baked reference, exact bounds, measured NOTES)",
    )
    p.add_argument("name", help="the part's name; becomes parts/<name>/")
    p.add_argument("--remix", metavar="MESH", type=Path,
                   help="a downloaded .stl/.3mf to build on top of")
    p.add_argument("--engine", choices=("scad", "py"), default="scad",
                   help="source language for a from-scratch part (default scad)")
    p.add_argument("--force", action="store_true",
                   help="accept a reference that is not watertight (it will not print)")
    return "new"


def run(args) -> int:
    import build

    part = build.PARTS / args.name
    if part.exists():
        print(f"  FAIL  parts/{args.name} already exists — pick another name")
        return 1

    if args.remix:
        return _remix(part, args.name, args.remix, args.force)
    return _from_scratch(part, args.name, args.engine)


# --- remix -----------------------------------------------------------------


def _remix(part: Path, name: str, mesh_path: Path, force: bool) -> int:
    if not mesh_path.exists():
        print(f"  FAIL  no such file: {mesh_path}")
        return 1

    ok, message = import_ref.check_watertight(mesh_path)
    print(("  ok  " if ok else "  FAIL") + "  " + message)
    if not ok and not force:
        print("\n  Refusing to scaffold on a non-watertight reference. Repair it "
              "in Bambu Studio first (see above), or pass --force if you know "
              "what the hole is.")
        return 1

    part.mkdir(parents=True)
    # Keep the download exactly as it arrived (gitignored), and bake what the
    # part actually import()s to STL. An STL carries no transform, so trimesh
    # and OpenSCAD agree on where the mesh is -- a repaired 3MF can carry one,
    # and then the checker measures a part the slicer will not see.
    shutil.copy2(mesh_path, part / f"source{mesh_path.suffix}")
    mesh = trimesh.load(str(mesh_path), force="mesh")
    ref = part / "reference.stl"
    ref.write_bytes(trimesh.exchange.export.export_mesh(mesh, None, file_type="stl"))

    (part / "ref_bounds.scad").write_text(import_ref.emit_bounds(ref))

    baked = trimesh.load(str(ref), force="mesh")
    (x0, y0, z0), (x1, y1, z1) = (tuple(float(v) for v in r) for r in baked.bounds)
    (part / "part.scad").write_text(_REMIX_SCAD.format(name=name))
    (part / "spec.json").write_text(json.dumps(
        {"x": round(x1 - x0, 2), "y": round(y1 - y0, 2), "tolerance": 0.2,
         "bodies": 1}, indent=1) + "\n")
    (part / "print.json").write_text(
        json.dumps({"intent": "standard", "notes": ""}, indent=1) + "\n")
    (part / "NOTES.md").write_text(_notes(name, mesh_path, baked))

    print(f"\n  wrote parts/{name}/: reference.stl, ref_bounds.scad, part.scad, "
          "spec.json, print.json, NOTES.md")
    print(f"  next: ./cad all {name}")
    return 0


_REMIX_SCAD = """\
// {name} — a remix. The reference mesh is imported untouched; this file only
// adds and removes material around it.
//
// Never scale the reference to force a size fit: scaling shrinks the features
// that make it work (a slot sized for a real cartridge, an embossed logo's
// relief) along with the footprint. Resize the thing you are adding instead.
//
// Never union a fill flush against a reference's own face either. Mesh CSG
// resolves coincident faces unreliably; build past the edge with box(...,
// grow=) and take the excess off in a separate difference(), which cuts a
// fresh face rather than merging onto an existing one.

include <../../libs/printcad.scad>
include <ref_bounds.scad>

$fa = 2;
$fs = 0.4;

difference() {{
    union() {{
        reference();

        // Added material, overshot past the edge it meets:
        // box([0, 0, 0], [20, ref_dy, 4], grow = [0, 2, 0]);
    }}

    // ...and trimmed back in the axis you overshot in:
    // shave_above(ref_dz, [ref_dx, ref_dy]);
    // box([-1, -1, -1], [ref_dx + 1, ref_dy + 1, 0]);
}}
"""


def _notes(name: str, source: Path, mesh) -> str:
    """The measurement table, taken from the mesh.

    "Measure it, don't estimate it from a render" — a cutout read as 8-9 mm
    from a photo measured 24.8 mm. These are the numbers a remix actually
    needs, written down once where the next session can read them.
    """
    import inspect_mesh

    (x0, y0, z0), (x1, y1, z1) = (tuple(float(v) for v in r) for r in mesh.bounds)
    zmid = (z0 + z1) / 2.0
    try:
        rings = inspect_mesh._section_rings(mesh, zmid)
    except Exception:
        rings = []
    try:
        holes = inspect_mesh._through_holes(mesh)
    except Exception:
        holes = []
    bed = _bed_contact(mesh, z0)

    lines = [
        f"# {name}",
        "",
        "What it is for, what it mates with. Fill this in.",
        "",
        "## The reference",
        "",
        f"Source: `{source}`, kept verbatim as `source{source.suffix}` (gitignored)",
        "and baked to `reference.stl` — an STL carries no transform, so trimesh",
        "and OpenSCAD agree on where the mesh is. A repaired 3MF can carry one,",
        "and then the checker measures a part the slicer will never see.",
        "",
        "Measured by `./cad new` from the baked mesh, not estimated from a render:",
        "",
        "| | |",
        "|---|---|",
        f"| bounds x | {x0!r} .. {x1!r} |",
        f"| bounds y | {y0!r} .. {y1!r} |",
        f"| bounds z | {z0!r} .. {z1!r} |",
        f"| size | {x1 - x0:.3f} x {y1 - y0:.3f} x {z1 - z0:.3f} mm |",
        f"| faces | {len(mesh.faces)} |",
        f"| watertight | {'yes' if mesh.is_watertight else 'NO — repair in Bambu Studio'} |",
        f"| bed contact at z={z0:.2f} | {bed:.0f} mm2 |",
        f"| openings at mid-height z={zmid:.2f} | {len(rings)} |",
    ]
    for ring in sorted(rings, key=lambda q: -q.area)[:6]:
        lines.append(f"| — opening at ({ring.cx:.1f}, {ring.cy:.1f}) | "
                     f"{ring.w:.2f} x {ring.h:.2f} mm, {ring.margin:.2f} mm to the edge |")
    lines.append(f"| through-holes | {len(holes)} |")
    for h in holes:
        lines.append(f"| — {h['dia']:.2f} mm at ({h['at'][0]:.1f}, {h['at'][1]:.1f}) | "
                     f"{h['min_wall']:.2f} mm of wall to the nearest edge |")
    lines += [
        "",
        "A hole with less than one diameter of wall to an edge is the way",
        "upper_stretcher's reference cracked in service; `./cad check` WARNs on it.",
        "",
        "## Decisions",
        "",
        "- rebuild-as-code or keep-the-mesh, and why:",
        "- what the added material is for:",
        "",
    ]
    return "\n".join(lines)


def _bed_contact(mesh, z0: float, tol: float = 0.05) -> float:
    """Area of the faces sitting on the bed — the same measure ./cad check
    uses, so the NOTES table and the report agree."""
    import numpy as np

    tris = mesh.triangles
    flat = np.all(np.abs(tris[:, :, 2] - z0) < tol, axis=1)
    return float(mesh.area_faces[flat].sum()) if flat.any() else 0.0


# --- from scratch -----------------------------------------------------------


def _from_scratch(part: Path, name: str, engine: str) -> int:
    part.mkdir(parents=True)
    if engine == "py":
        (part / "part.py").write_text(_SCRATCH_PY.format(name=name))
    else:
        (part / "part.scad").write_text(_SCRATCH_SCAD.format(name=name))
    (part / "spec.json").write_text(json.dumps(
        {"tolerance": 0.2, "bodies": 1,
         "fits": {"TODO name the feature": {"object": "@object.json", "depth": 10.0}}},
        indent=1) + "\n")
    (part / "print.json").write_text(
        json.dumps({"intent": "standard", "notes": ""}, indent=1) + "\n")
    # An empty object.json with a TODO marker, so the part WARNs on every check
    # until somebody has actually calipered the thing it mates with. A guessed
    # phone thickness produces a useless case; so does a guessed anything.
    (part / "object.json").write_text(json.dumps({
        "TODO": "caliper the real object",
        "name": "",
        "profile": [],
        "flare_height": 0.0,
        "clearance": 0.4,
        "measured": "",
    }, indent=1) + "\n")
    (part / "NOTES.md").write_text(_SCRATCH_NOTES.format(name=name))
    print(f"  wrote parts/{name}/: part.{engine}, spec.json, print.json, "
          "object.json, NOTES.md")
    print(f"  next: caliper the object into parts/{name}/object.json, then "
          f"./cad all {name}")
    return 0


_SCRATCH_SCAD = """\
// {name} —
//
// Model it the way it PRINTS, not the way it is used: largest flat face on the
// bed, at z = 0. A gauge modelled seat-down here shipped upside down once.

include <../../libs/printcad.scad>

$fa = 2;
$fs = 0.4;

cube([10, 10, 10]);
"""

_SCRATCH_PY = '''\
"""{name} —

Model it the way it PRINTS, not the way it is used: largest flat face on the
bed, at z = 0. The checker measures bed contact at zmin.
"""

from build123d import Box, Pos

from cadkit import emit

shape = Pos(0, 0, 5) * Box(10, 10, 10)

emit(shape)
'''

_SCRATCH_NOTES = """\
# {name}

What it is for, what it mates with.

## The object it fits

Calipered into `object.json` — measured once, generated into `object.scad`
(the geometry's constants) and into `spec.json`'s `fits` block (the checker's).
Never type a measurement into a second file under a "Must match" comment: that
is how one wrong number became four chances to drift.

Photos give you shape and questions; calipers give you numbers. A cutout read
as "8-9 mm" from a photo measured 24.8 mm.

## Decisions

-
"""

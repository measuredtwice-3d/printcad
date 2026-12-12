"""./cad fins — generate breakaway support fins for a built part.

This replaces hand-placed `buttress()` geometry (libs/print_buttress.scad).
The buttress was a bare right triangle standing beside the part: a GAP with no
GRAB. On the desiccant cartridge its two-layer neck did not snap — in PETG it
yielded, welded to the shell, and had to be carved off.

The engine vendored in libs/support-fins/ is gittrahan/support-fins (MIT), whose
spec (libs/support-fins/FIN-SPEC.md) is explicit about why a bare wall fails: a
fin is "a gap and a grab". The wall stands off 0.2 mm and props the part; the
TINES — horizontal bridges one layer height tall — fuse into it. Without them a
part falls sideways away from the fin. Because a tine lies in the layer plane it
prints as one continuous bead with no retraction, and it BENDS off to a clean
fatigue break instead of tearing.

THE PRINT POSE IS THE WHOLE POINT. A 3MF's <item transform> carries the plate
placement, so a part posed at 45 degrees reads as an untilted shape in its own
model frame. Fins generated there would brace nothing. Everything below works in
the PLATE frame: the transform is applied before the engine sees a triangle, and
the fins are mapped back into model coordinates only at the end, because that is
the frame parts/<name>/*.scad and part.json "objects" are written in.

Output is parts/<name>/fins.stl plus a report. It is NOT wired into the part
automatically: adding it as an object in part.json is a deliberate edit, so a
part never grows sacrificial geometry without somebody deciding it should.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import trimesh

PROJ = Path(__file__).resolve().parent.parent
ENGINE = PROJ / "libs" / "support-fins" / "engine" / "cli.mjs"


def _node() -> str:
    """Node is an extra dependency for this one command, so say so plainly
    rather than dying in a subprocess traceback."""
    exe = shutil.which("node")
    if not exe:
        raise SystemExit(
            "./cad fins needs Node.js (the fin engine is JavaScript).\n"
            "  install it, or skip fins and pose the part flat."
        )
    return exe


#: Objects that are themselves sacrificial, and must never be braced. Without
#: this, a second `./cad fins` run reads the fins baked into the built 3MF by the
#: previous run, treats them as part of the model, and braces the braces —
#: measured: 2 braces/0.68 cm3 became 6 braces/12.54 cm3 on one rebuild, and it
#: would grow again every time. The generated file is always named "fins".
SACRIFICIAL = {"fins"}


def posed_mesh(name: str) -> tuple[trimesh.Trimesh, np.ndarray]:
    """The part as it sits on the PLATE, plus the transform that got it there.

    trimesh.load(force="mesh") bakes in the scene graph's transform, which is
    exactly what we want here and exactly what ./cad probe deliberately avoids:
    probe reports model coordinates, fins must be computed in plate coordinates.
    Returns the 4x4 so fins can be mapped back afterwards.

    Any object in SACRIFICIAL is skipped: fins brace the PART, never a previous
    run's fins.
    """
    import cli

    path = cli._built_output(name)
    if not path.exists():
        raise SystemExit(f"{name}: nothing built yet — run ./cad build {name}")

    scene = trimesh.load(str(path), force="scene")
    # Compose the graph transform for each geometry, then concatenate. A part
    # with several objects braces as the assembly it prints as.
    parts, xf, skipped = [], np.eye(4), []
    for node in scene.graph.nodes_geometry:
        matrix, geom = scene.graph[node]
        if geom in SACRIFICIAL:
            skipped.append(geom)
            continue
        m = scene.geometry[geom].copy()
        m.apply_transform(matrix)
        parts.append(m)
        xf = matrix
    if skipped:
        print(f"  ignoring existing sacrificial object(s): {', '.join(skipped)}")
    if not parts:
        raise SystemExit(
            f"{name}: built file has no geometry to brace "
            f"(only {', '.join(skipped)})" if skipped else
            f"{name}: built file has no geometry")
    mesh = trimesh.util.concatenate(parts) if len(parts) > 1 else parts[0]
    return mesh, xf


def compute(name: str, opts: dict) -> dict:
    """Run the engine over the posed part; return its report and the fin mesh."""
    mesh, xf = posed_mesh(name)
    tri = np.asarray(mesh.triangles, dtype=np.float64).reshape(-1)

    with tempfile.TemporaryDirectory() as td:
        fin_in = Path(td) / "in.f64"
        fin_out = Path(td) / "out.f32"
        tri.tofile(fin_in)
        proc = subprocess.run(
            [_node(), str(ENGINE), str(fin_in), str(fin_out), json.dumps(opts)],
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            raise SystemExit(
                f"{name}: fin engine failed\n{proc.stderr.strip() or proc.stdout.strip()}")
        report = json.loads(proc.stdout)
        raw = np.fromfile(fin_out, dtype=np.float32)

    if raw.size == 0:
        report["mesh"] = None
        return report

    verts = raw.reshape(-1, 3).astype(np.float64)
    # seated -> plate: the engine centred the part on the origin, so undo that.
    off = report["offset"]
    verts -= np.array([off["x"], off["y"], off["z"]])
    # plate -> model: the part's own frame, which part.scad is written in.
    inv = np.linalg.inv(xf)
    verts = trimesh.transformations.transform_points(verts, inv)

    faces = np.arange(len(verts), dtype=np.int64).reshape(-1, 3)
    fins = trimesh.Trimesh(vertices=verts, faces=faces, process=True)
    report["mesh"] = fins
    return report


def run_base(args) -> int:
    """--base: a tapered skirt under the low end of a tilted part.

    Not the engine's job — see lib/basebrace.py for why the engine declines
    this part and what this builds instead.
    """
    import basebrace

    name = args.part
    # The brace is built in the MODEL frame, not the plate frame the engine
    # path uses. The tilt is baked into the mesh by the part's own pose(), so
    # the 3MF transform here is a pure plate translation and carries no
    # rotation — going out to plate coordinates and back would only move
    # --span/--at off the numbers the user reads out of ./cad probe.
    mesh, xf = posed_mesh(name)
    mesh = mesh.copy()
    mesh.apply_transform(np.linalg.inv(xf))
    rot = xf[:3, :3]
    if not np.allclose(rot, np.eye(3), atol=1e-6):
        raise SystemExit(
            f"{name}: the 3MF places this part with a rotation, so its model "
            "frame is not its print pose — --base assumes the pose is baked "
            "into the geometry (as pose() does). Bake the rotation, or brace "
            "it by hand.")
    lo, hi = mesh.bounds

    # Default to the bottom third by HEIGHT, expressed as the x span that
    # occupies on the underside — which is what "stop it snapping off the bed"
    # means on a tilted slab.
    third = lo[2] + (hi[2] - lo[2]) / 3.0
    if args.span:
        x0, x1 = (float(v) for v in args.span.split(".."))
    else:
        xs = np.arange(lo[0], hi[0], 1.0)
        low = [x for x in xs
               if (u := basebrace.underside(mesh, x)) is not None and u <= third]
        if not low:
            raise SystemExit(f"{name}: no underside below z={third:.1f} to brace")
        x0, x1 = min(low), max(low)

    ys = args.at if args.at else [float(np.mean([lo[1], hi[1]]))]
    braces, total = [], 0
    for y in ys:
        b, st = basebrace.build(mesh, x0, x1, y, layer=args.layer,
                                tine_pitch=args.tine_pitch)
        braces.append(b)
        total += st["tines"]
        print(f"  brace at y={y:.1f}: x {st['span'][0]:.1f}..{st['span'][1]:.1f}, "
              f"rises to {st['height']:.1f} mm, {st['tines']} tines")
    # Already in the model frame — see the note above; no transform back.
    brace = trimesh.util.concatenate(braces)
    dest = PROJ / "parts" / name / "fins.stl"
    brace.export(str(dest))
    print(f"  wrote {dest.relative_to(PROJ)}  ({len(brace.faces)} faces, "
          f"{brace.volume / 1000:.2f} cm3, {total} tines)")
    print("  add it to the part with an \"objects\" list in part.json so it "
          "stays a separate solid you can snap off.")
    return 0


def run(args) -> int:
    if args.base:
        return run_base(args)
    name = args.part
    opts = {
        "layerHeight": args.layer,
        "coverage": args.coverage,
        "tineDensity": args.tine_density,
        "bedPad": not args.no_pad,
        "tines": not args.no_tines,
    }
    report = compute(name, opts)
    st = report["stats"]

    print(f"fins {name}")
    print(f"  overhang regions {st['overhangRegions']}   unserved {st['unserved']}")
    print(f"  braces {st['braces']}   tines {st['tines']}")
    print(f"  fin faces {st['finTriangles']}   pad faces {st['padTriangles']}")
    if st.get("floating"):
        print(f"  WARNING: {st['floating']} piece(s) start in mid-air, "
              f"first drops {st['floatingDrop']:.2f} mm")

    mesh = report["mesh"]
    if mesh is None or st["finTriangles"] + st["padTriangles"] == 0:
        print("  no fins generated — the part already stands on the bed, or no "
              "overhang region has a face tall enough to stand a fin against "
              "(see FIN-SPEC.md: about a third of regions cannot take one).")
        return 0

    dest = PROJ / "parts" / name / "fins.stl"
    mesh.export(str(dest))
    print(f"  wrote {dest.relative_to(PROJ)}  ({len(mesh.faces)} faces, "
          f"{mesh.volume / 1000:.2f} cm3)")
    print("  add it to the part with an \"objects\" list in part.json so it "
          "stays a separate solid you can snap off.")
    return 0


def add_parser(sub) -> str:
    p = sub.add_parser("fins", help="generate breakaway support fins for a built part")
    p.add_argument("part")
    p.add_argument("--layer", type=float, default=0.2,
                   help="layer height; a tine MUST be exactly one layer (default 0.2)")
    p.add_argument("--coverage", type=float, default=0.5,
                   help="wide-face fin density, 0 sparse .. 1 dense (default 0.5)")
    p.add_argument("--tine-density", type=float, default=0.0,
                   help="extra tines, 0 .. 1 (default 0)")
    p.add_argument("--no-pad", action="store_true", help="skip the breakaway bed pad")
    p.add_argument("--no-tines", action="store_true",
                   help="gap only, no grab — this is the mode that FAILED; for comparison")
    p.add_argument("--base", action="store_true",
                   help="build a tapered base skirt under a tilted part's low end "
                        "instead of running the overhang engine (lib/basebrace.py)")
    p.add_argument("--span", metavar="X0..X1",
                   help="--base: the x span to brace (default: the bottom third)")
    p.add_argument("--at", type=float, nargs="+", metavar="Y",
                   help="--base: y plane(s) to stand braces in (default: the centreline)")
    p.add_argument("--tine-pitch", type=float, default=6.0,
                   help="--base: mm between tines up the rib (default 6)")
    return "fins"

"""Check a reference mesh (someone else's model, being remixed) before it is
used in a part — as an OpenSCAD import() or a build123d boolean input.

A non-watertight reference mesh is not a printcad bug to chase; it is almost
always a tiny export artefact in the original file. Bambu Studio's built-in
repair (right-click the model -> Fix Model Errors, or the automatic prompt on
import) fixes this reliably and is the right tool for it — do not spend a cycle
hand-patching triangles in trimesh first.

This also prints the mesh's bounds at FULL PRECISION, ready to paste into the
part. That is not a convenience: a remix subtracts and clips against the
reference's own envelope, and a bound rounded to 2 dp puts those cut planes a
few microns off the mesh's real walls. The resulting sliver gap is bridged by
degenerate triangles, so the export looks watertight to a casual trimesh check
while ./cad check correctly calls it open. On upper_stretcher, writing 91.72
for a true 91.71629333 cost three rebuilds.
"""

from __future__ import annotations

from pathlib import Path

import trimesh


def check_watertight(path: Path) -> tuple[bool, str]:
    """Load a reference mesh and report whether it is safe to use.

    Returns (ok, message). On failure, message explains what to do: open the
    file in Bambu Studio, let it repair, save back to the same path, re-run.
    """
    mesh = trimesh.load(str(path), force="mesh")
    if mesh.is_watertight:
        return True, (
            f"{path.name}: watertight, {len(mesh.faces)} faces — safe to use\n"
            + _bounds_block(mesh)
        )

    return False, (
        f"{path.name}: NOT watertight ({len(mesh.faces)} faces) — do not import "
        "this into a part yet.\n"
        "  Fix it in Bambu Studio: open the file, let it auto-repair (or "
        "right-click -> Fix Model Errors), then save back to the same path "
        "and re-run this check. Do not hand-patch the mesh in trimesh first —\n"
        "  Bambu Studio's repair is more reliable for the kind of microscopic "
        "export defect this usually is."
    )


def _bounds_block(mesh: trimesh.Trimesh) -> str:
    """The mesh's exact bounds, as constants to paste into the part.

    Printed at full float precision on purpose — see the module docstring. Round
    these and the envelope clip lands microns off the reference's own walls.
    """
    (x0, y0, z0), (x1, y1, z1) = (tuple(float(v) for v in row) for row in mesh.bounds)
    size = mesh.extents
    # repr() on a numpy scalar gives "np.float64(...)", which is not valid
    # OpenSCAD; float() first so these paste straight into a part.
    return (
        f"        size  {size[0]:.4f} x {size[1]:.4f} x {size[2]:.4f} mm\n"
        "        EXACT bounds — paste these, do not round:\n"
        f"          part_x0 = {x0!r};  part_x1 = {x1!r};\n"
        f"          part_y0 = {y0!r};  part_y1 = {y1!r};\n"
        f"          part_z0 = {z0!r};  part_z1 = {z1!r};"
    )


def emit_bounds(path: Path) -> str:
    """The full text of a ref_bounds.scad for `path`, ready to write into a part.

    One name for the reference everywhere — ref_x0..ref_z1 and a reference()
    module — so a remix never re-derives the envelope or invents a fourth
    wrapper name for the same import(). Values are repr(float): a bound
    rounded to 2 dp puts the clip planes microns off the mesh's real walls,
    and OpenSCAD bridges the sliver with degenerate triangles. Writing 91.72
    for a true 91.71629333 cost three rebuilds on upper_stretcher.

    reference() lands the mesh with its own minimum corner at the origin, so
    the part is modelled in coordinates the checker and spec.json agree on.
    """
    mesh = trimesh.load(str(path), force="mesh")
    # repr() on a numpy scalar gives "np.float64(...)", which is not valid
    # OpenSCAD; float() first, exactly as _bounds_block does.
    (x0, y0, z0), (x1, y1, z1) = (tuple(float(v) for v in row) for row in mesh.bounds)
    dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
    return f"""// Generated from {path.name} by ./cad check-ref --emit. Do not edit by hand.
//
// EXACT bounds, at full float precision, on purpose. A remix clips and
// subtracts against the reference's own envelope; a bound rounded to 2 dp
// puts those cut planes a few microns off the real walls, leaving a sliver
// gap OpenSCAD bridges with degenerate triangles - watertight to a casual
// check, open to ./cad check. Writing 91.72 for a true 91.71629333 cost
// three rebuilds on upper_stretcher.
//
// size  {dx:.4f} x {dy:.4f} x {dz:.4f} mm

ref_x0 = {x0!r};  ref_x1 = {x1!r};
ref_y0 = {y0!r};  ref_y1 = {y1!r};
ref_z0 = {z0!r};  ref_z1 = {z1!r};

ref_dx = {dx!r};
ref_dy = {dy!r};
ref_dz = {dz!r};

// The reference mesh, moved so its minimum corner sits at the origin.
module reference() {{
    translate([-ref_x0, -ref_y0, -ref_z0])
        import("reference.stl", convexity = 12);
}}
"""


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("path", type=Path, help="reference mesh to check (.stl/.3mf/.step)")
    args = ap.parse_args(argv)

    ok, message = check_watertight(args.path)
    print(("  ok  " if ok else "  FAIL") + "  " + message)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

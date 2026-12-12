"""Put a part in the OCP CAD Viewer, at a resolution and on a cut you choose.

``./cad all`` is the loop: it builds, measures and renders. This is the other
thing you need when a part is *nearly* right and the question is "what is
actually going on at that corner" — a fine tessellation, a section through the
feature, or a crop down to the one boss that will not fillet.

Sections are cut in geometry, not in the viewer's clip sliders. The viewer's
clipping only applies while its Clip tab happens to be open, which makes it
useless to drive from a script; a real boolean cut is deterministic, and it can
be rendered to a PNG as well as shown.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import viewer

PROJ = Path(__file__).resolve().parent.parent

AXES = {"x": 0, "y": 1, "z": 2}
BIG = 1e4


class Loaded:
    """A part's geometry plus how it was obtained."""

    def __init__(self, shape, kind: str, source: Path):
        self.shape = shape
        self.kind = kind  # "brep" or "mesh"
        self.source = source


def _out() -> Path:
    import build

    return build.OUT


def load(name: str) -> Loaded:
    """Prefer the STEP if a part opted into one: it is real B-rep, imports in
    milliseconds and sections cleanly. Otherwise fall back to the mesh —
    out/<name>/<name>.3mf, which every part now builds (see build.py); it reads back as one
    flattened shape here, since sectioning/cropping do not care that it was
    built from more than one object."""
    outdir = _out() / name

    def find(suffix: str) -> Path:
        # Part-named first, then the legacy part.* name (see build.output).
        for stem in (name, "part"):
            if (outdir / f"{stem}{suffix}").exists():
                return outdir / f"{stem}{suffix}"
        return outdir / f"{name}{suffix}"

    step, stl, threemf = find(".step"), find(".stl"), find(".3mf")

    if step.exists():
        from build123d import import_step

        return Loaded(import_step(str(step)), "brep", step)

    if threemf.exists():
        return Loaded(_read_mesh_shape(threemf), "mesh", threemf)

    # Only from an out/ directory built before parts switched to 3MF.
    if stl.exists():
        return Loaded(_read_mesh_shape(stl), "mesh", stl)

    raise SystemExit(f"nothing built for '{name}' — run './cad build {name}' first")


def _read_mesh_shape(path: Path):
    """A mesh file as a build123d shape, surviving the one file lib3mf will
    not read: a 3MF carrying zero-area triangles that repeat a vertex index,
    which build.py now strips before export but an older out/ may still hold.
    Rather than fail on the file, re-read it the way the checker does."""
    from build123d import Mesher

    try:
        return Mesher().read(str(path))[0]
    except Exception as e:
        import tempfile

        import trimesh

        import inspect_mesh

        mesh, dropped = inspect_mesh.clean_mesh(trimesh.load(str(path), force="mesh"))
        print(f"  show: {path.name} would not load as-is ({type(e).__name__}); "
              f"re-read with {dropped} degenerate triangles dropped — "
              f"rebuild the part to fix the file")
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td) / "clean.stl"
            mesh.export(str(tmp))
            return Mesher().read(str(tmp))[0]


def bounds(shape):
    bb = shape.bounding_box()
    return (bb.min.X, bb.min.Y, bb.min.Z), (bb.max.X, bb.max.Y, bb.max.Z)


def _keep_box(lo, hi, axis: int, at: float, side: str):
    """A box covering the half of the bounding box that survives the cut.

    Oversized in every direction except the cut face, so the intersection is a
    true half-space and does not also shave the part's own extremities.
    """
    from build123d import Box, Pos

    a = [lo[i] - BIG for i in range(3)]
    b = [hi[i] + BIG for i in range(3)]
    if side == "low":
        b[axis] = at
    else:
        a[axis] = at

    size = [b[i] - a[i] for i in range(3)]
    centre = [(a[i] + b[i]) / 2 for i in range(3)]
    return Pos(*centre) * Box(*size)


def section(shape, axis: str, at: float, side: str = "low"):
    """Cut away everything on one side of ``axis = at``."""
    idx = AXES[axis]
    lo, hi = bounds(shape)
    if not lo[idx] < at < hi[idx]:
        print(
            f"  note: {axis}={at:g} is outside the part ({axis} spans "
            f"{lo[idx]:.2f} to {hi[idx]:.2f}), so this cut removes nothing "
            f"or everything"
        )
    return shape & _keep_box(lo, hi, idx, at, side)


def crop(shape, box: tuple[float, float, float, float, float, float]):
    """Keep only what is inside an axis-aligned box — how you isolate one
    feature out of a part too big to read as a whole."""
    from build123d import Box, Pos

    x0, y0, z0, x1, y1, z1 = box
    size = (x1 - x0, y1 - y0, z1 - z0)
    if min(size) <= 0:
        raise SystemExit(f"--crop needs x0<x1, y0<y1, z0<z1; got {box}")
    centre = ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)
    return shape & (Pos(*centre) * Box(*size))


def parse_section(arg: str) -> tuple[str, float, str]:
    """``z=12`` or ``z=12:high`` -> ("z", 12.0, "low"/"high")."""
    spec, _, side = arg.partition(":")
    axis, _, value = spec.partition("=")
    axis = axis.strip().lower()
    if axis not in AXES or not value:
        raise SystemExit(f"--section wants AXIS=VALUE[:low|high], got '{arg}'")
    side = (side or "low").strip().lower()
    if side not in ("low", "high"):
        raise SystemExit(f"--section side must be 'low' or 'high', got '{side}'")
    return axis, float(value), side


def parse_crop(arg: str) -> tuple[float, ...]:
    parts = [float(p) for p in arg.replace(" ", "").split(",")]
    if len(parts) != 6:
        raise SystemExit("--crop wants six numbers: X0,Y0,Z0,X1,Y1,Z1")
    return tuple(parts)


def render_shape(shape, png: Path, title: str | None = None) -> Path:
    """Contact-sheet the shape by way of a throwaway STL. This is the output
    that does not depend on anyone having the viewer panel open."""
    import render as render_mod
    from build123d import export_stl

    import cadkit

    with tempfile.TemporaryDirectory() as td:
        stl = Path(td) / "section.stl"
        export_stl(
            shape,
            str(stl),
            tolerance=cadkit.STL_TOLERANCE,
            angular_tolerance=cadkit.STL_ANGULAR_TOLERANCE,
        )
        return render_mod.render(stl, png, title=title)


def show(
    name: str,
    *,
    detail: float | None = None,
    deviation: float | None = None,
    draft: bool = False,
    section_arg: str | None = None,
    crop_arg: str | None = None,
    view: str | None = None,
    screenshot: str | None = None,
    render_to: str | None = None,
    clear: bool = False,
) -> None:
    loaded = load(name)
    shape = loaded.shape
    label = name

    lo, hi = bounds(shape)
    print(
        f"show {name}  <- {loaded.source.relative_to(PROJ)} ({loaded.kind})\n"
        f"  bbox  x {lo[0]:.2f}..{hi[0]:.2f}   y {lo[1]:.2f}..{hi[1]:.2f}   "
        f"z {lo[2]:.2f}..{hi[2]:.2f}"
    )

    if section_arg:
        axis, at, side = parse_section(section_arg)
        shape = section(shape, axis, at, side)
        label = f"{name}[{axis}{'<' if side == 'low' else '>'}{at:g}]"
        print(f"  section: keeping {axis} {'below' if side == 'low' else 'above'} {at:g}")

    if crop_arg:
        box = parse_crop(crop_arg)
        shape = crop(shape, box)
        label = f"{label}[crop]"
        print(f"  crop: {box}")

    # Resolution. deviation is relative to part size, so a target in mm is the
    # honest way to ask for it — see viewer.deviation_for.
    if draft:
        dev, ang = viewer.DRAFT_DEVIATION, viewer.DRAFT_ANGULAR_TOLERANCE
    elif deviation is not None:
        dev, ang = deviation, viewer.ANGULAR_TOLERANCE
    else:
        slo, shi = bounds(shape)
        span = sum(shi[i] - slo[i] for i in range(3))
        dev = viewer.deviation_for(span, detail if detail is not None else 0.01)
        ang = viewer.ANGULAR_TOLERANCE
        print(f"  detail: {(detail if detail is not None else 0.01):g} mm chordal error")

    if clear:
        viewer.clear()

    kw = {}
    if view and view != "keep":
        from ocp_vscode import Camera

        try:
            kw["reset_camera"] = Camera(view)
        except ValueError:
            raise SystemExit(
                f"--view '{view}' is not one of: keep, "
                + ", ".join(c.value for c in Camera)
            )

    viewer.push(shape, name=label, deviation=dev, angular_tolerance=ang, **kw)

    if render_to:
        png = Path(render_to)
        if not png.is_absolute():
            png = _out() / name / png
        print(f"  wrote {render_shape(shape, png, title=label)}")

    if screenshot:
        png = Path(screenshot)
        if not png.is_absolute():
            png = _out() / name / png
        got = viewer.screenshot(png)
        if got:
            print(f"  wrote {got}")

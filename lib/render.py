"""Render a built part to a PNG contact sheet: out/<part>/views.png.

VTK, offscreen over EGL: in this WSL it needs no DISPLAY, no Xvfb and no
driver setup (Mesa's EGL reaches the GPU through /usr/lib/wsl/lib). Every
triangle is drawn with a real depth buffer, so the sheet shows the mesh
the slicer gets, not a decimated approximation of it.

What makes it readable, each one a complaint about the old sheet:
- **Colour.** A 3MF is drawn in its filament colours, object by object and
  part by part, with painted triangles in their slot's colour. It reuses
  `web.read_3mf`, the reader the browser viewer uses.
- **Fitted.** Each view is scaled to fill its own panel, with a scale bar,
  because the views of one part are not the same size.
- **Model frame.** Objects sit where the source put them, not where the 3MF
  places them on separate plates. That keeps them close together, and it is
  the frame report.json reports locations in.
- **Edges.** Feature edges are drawn as lines, so a chamfer, a slot or an
  engraving shows its outline even edge-on.

If VTK cannot run, the old matplotlib sheet is drawn instead, because
rendering must never fail a build.
"""

from __future__ import annotations

import math
import os
from pathlib import Path

import numpy as np

# Straight to EGL: VTK otherwise tries X first and prints a WARN when it fails.
os.environ.setdefault("VTK_DEFAULT_OPENGL_WINDOW", "vtkEGLRenderWindow")

PANEL = (1100, 940)          # px per view
HEADER = 70                  # px for the title strip
CAPTION = 34                 # px for each panel's caption
MARGIN = 1.07                # room around the part inside its panel
BG_TOP, BG_BOTTOM = (0.97, 0.975, 0.98), (0.80, 0.83, 0.86)
PLAIN = "#B8BCC6"            # an STL has no filament

# caption, camera direction (towards the camera), view-up, the two axes spanned
VIEWS = [
    ("isometric, front left",  (-1.0, -1.35, 1.05), (0, 0, 1), None),
    ("isometric, back right",  (1.0, 1.35, 0.95),   (0, 0, 1), None),
    ("front  (X-Z)",           (0, -1, 0),          (0, 0, 1), (0, 2)),
    ("top  (X-Y)",             (0, 0, 1),           (0, 1, 0), (0, 1)),
]


# ---------------------------------------------------------------------------
# what to draw


def _hex(c: str) -> np.ndarray:
    c = c.lstrip("#")[:6].ljust(6, "0")
    return np.array([int(c[i:i + 2], 16) / 255 for i in (0, 2, 4)])


def _display(rgb: np.ndarray) -> np.ndarray:
    """Lift near-black toward grey: a black filament drawn black has no
    shading at all, and its shape disappears."""
    lum = float(rgb @ [0.2126, 0.7152, 0.0722])
    floor = 0.16
    if lum >= floor:
        return rgb
    t = (floor - lum) / (1 - lum)
    return rgb + (1 - rgb) * t


def _apply(verts: np.ndarray, tf: list[float]) -> np.ndarray:
    m = np.asarray(tf[:9], dtype=float).reshape(3, 3)
    return verts.astype(float) @ m + np.asarray(tf[9:12], dtype=float)


def _load(src: Path) -> tuple[list[dict], dict]:
    """Bodies to draw, each {verts, tris, rgb (Mx3 per triangle)}, plus info
    for the header. In model coordinates: component transforms applied,
    the <item> placement onto plates not."""
    if src.suffix.lower() == ".3mf":
        import web

        scene, meshes = web.read_3mf(src)
        fil = [_hex(c) for c in scene.get("filaments") or []]
        bodies = []
        for obj in scene["objects"]:
            for p in obj["parts"]:
                verts, tris, slots = meshes[p["mesh"]]
                if len(tris) == 0:
                    continue
                base = _hex(p["colour"])
                rgb = np.tile(base, (len(tris), 1))
                if slots is not None:
                    for s in np.unique(slots):
                        if 1 <= s <= len(fil):
                            rgb[slots == s] = fil[s - 1]
                bodies.append({"verts": _apply(verts, p["transform"]),
                               "tris": tris.astype(np.int64), "rgb": rgb})
        plates = len({o["plate"] for o in scene["objects"]})
        info = {"objects": len(scene["objects"]), "plates": plates,
                "filaments": len({tuple(np.round(b["rgb"][0], 3)) for b in bodies})}
        return bodies, info

    import trimesh

    mesh = trimesh.load(str(src), force="mesh")
    rgb = np.tile(_hex(PLAIN), (len(mesh.faces), 1))
    return ([{"verts": np.asarray(mesh.vertices, float),
              "tris": np.asarray(mesh.faces, np.int64), "rgb": rgb}],
            {"objects": 1, "plates": 1, "filaments": 1})


# ---------------------------------------------------------------------------
# VTK


def _polydata(body: dict):
    import vtk
    from vtk.util import numpy_support as ns

    pts = vtk.vtkPoints()
    pts.SetData(ns.numpy_to_vtk(np.ascontiguousarray(body["verts"]), deep=True))
    tris = body["tris"]
    cells = np.hstack([np.full((len(tris), 1), 3, np.int64), tris]).ravel()
    ca = vtk.vtkCellArray()
    ca.SetCells(len(tris), ns.numpy_to_vtkIdTypeArray(cells, deep=True))
    pd = vtk.vtkPolyData()
    pd.SetPoints(pts)
    pd.SetPolys(ca)
    colours = ns.numpy_to_vtk(
        np.ascontiguousarray((_display_rows(body["rgb"]) * 255).round().astype(np.uint8)),
        deep=True, array_type=vtk.VTK_UNSIGNED_CHAR)
    colours.SetName("rgb")
    pd.GetCellData().SetScalars(colours)
    return pd


def _display_rows(rgb: np.ndarray) -> np.ndarray:
    uniq, inv = np.unique(np.round(rgb, 4), axis=0, return_inverse=True)
    return np.array([_display(u) for u in uniq])[inv.ravel()]


def _actors(body: dict):
    import vtk

    pd = _polydata(body)

    normals = vtk.vtkPolyDataNormals()
    normals.SetInputData(pd)
    normals.SetFeatureAngle(32)     # smooth a tessellated curve, keep a real corner
    normals.SplittingOn()
    normals.ConsistencyOff()
    normals.AutoOrientNormalsOff()
    normals.ComputeCellNormalsOff()

    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputConnection(normals.GetOutputPort())
    mapper.SetScalarModeToUseCellData()
    mapper.SetColorModeToDirectScalars()
    surf = vtk.vtkActor()
    surf.SetMapper(mapper)
    prop = surf.GetProperty()
    prop.SetInterpolationToPhong()
    prop.SetAmbient(0.22)
    prop.SetDiffuse(0.78)
    prop.SetSpecular(0.18)
    prop.SetSpecularPower(28)

    edges = vtk.vtkFeatureEdges()
    edges.SetInputData(pd)
    edges.SetFeatureAngle(32)
    edges.FeatureEdgesOn()
    edges.BoundaryEdgesOn()          # an open surface's hole shows as a line
    edges.NonManifoldEdgesOff()
    edges.ManifoldEdgesOff()
    edges.ColoringOff()
    emap = vtk.vtkPolyDataMapper()
    emap.SetInputConnection(edges.GetOutputPort())
    emap.ScalarVisibilityOff()
    line = vtk.vtkActor()
    line.SetMapper(emap)
    lum = float(_display(body["rgb"][0]) @ [0.2126, 0.7152, 0.0722])
    line.GetProperty().SetColor(*((0.62, 0.64, 0.68) if lum < 0.3 else (0.10, 0.11, 0.13)))
    line.GetProperty().SetLineWidth(1.6)
    line.GetProperty().SetOpacity(0.85)
    line.GetProperty().LightingOff()
    return surf, line


def _fit(camera, pts: np.ndarray, direction, up, aspect: float) -> float:
    """Aim a parallel camera along `direction` so `pts` fill the panel.
    Returns the parallel scale (half the panel height, in mm)."""
    d = np.asarray(direction, float)
    d /= np.linalg.norm(d)
    u = np.asarray(up, float)
    u = u - d * (u @ d)
    u /= np.linalg.norm(u)
    r = np.cross(u, d)
    pr, pu = pts @ r, pts @ u
    cr, cu = (pr.min() + pr.max()) / 2, (pu.min() + pu.max()) / 2
    half_w, half_h = (pr.max() - pr.min()) / 2, (pu.max() - pu.min()) / 2
    scale = max(half_h, half_w / aspect, 0.5) * MARGIN
    depth = pts @ d
    centre_d = (depth.min() + depth.max()) / 2
    focal = r * cr + u * cu + d * centre_d
    reach = float(depth.max() - depth.min()) + 10
    camera.ParallelProjectionOn()
    camera.SetFocalPoint(*focal)
    camera.SetPosition(*(focal + d * (reach + 10)))
    camera.SetViewUp(*u)
    camera.SetParallelScale(scale)
    camera.SetClippingRange(1.0, 2 * reach + 40)
    return scale


def _render_views(bodies: list[dict]) -> list[tuple[np.ndarray, float]]:
    """One RGB image per entry of VIEWS, with its parallel scale."""
    import vtk
    from vtk.util import numpy_support as ns

    w, h = PANEL
    ren = vtk.vtkRenderer()
    ren.GradientBackgroundOn()
    ren.SetBackground(*BG_BOTTOM)
    ren.SetBackground2(*BG_TOP)
    ren.UseFXAAOn()
    kit = vtk.vtkLightKit()
    kit.SetKeyLightIntensity(0.85)
    kit.AddLightsToRenderer(ren)

    vtk.vtkMapper.SetResolveCoincidentTopologyToPolygonOffset()
    vtk.vtkMapper.SetResolveCoincidentTopologyLineOffsetParameters(0, -6)
    for b in bodies:
        for a in _actors(b):
            ren.AddActor(a)

    win = vtk.vtkRenderWindow()
    win.SetOffScreenRendering(1)
    win.SetMultiSamples(8)
    win.SetSize(w, h)
    win.AddRenderer(ren)

    pts = np.vstack([b["verts"] for b in bodies])
    if len(pts) > 400_000:   # the fit only needs the hull's spread
        pts = pts[:: len(pts) // 400_000 + 1]

    out = []
    for _, direction, up, _ in VIEWS:
        scale = _fit(ren.GetActiveCamera(), pts, direction, up, w / h)
        win.Render()
        grab = vtk.vtkWindowToImageFilter()
        grab.SetInput(win)
        grab.SetInputBufferTypeToRGB()
        grab.ReadFrontBufferOff()
        grab.Update()
        img = grab.GetOutput()
        arr = ns.vtk_to_numpy(img.GetPointData().GetScalars()).reshape(h, w, 3)
        out.append((np.flipud(arr).copy(), scale))
    win.Finalize()
    return out


# ---------------------------------------------------------------------------
# the sheet


def _font(size: int):
    from PIL import ImageFont

    for name in ("DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        import matplotlib

        return ImageFont.truetype(
            str(Path(matplotlib.get_data_path()) / "fonts/ttf/DejaVuSans.ttf"), size)
    except Exception:  # noqa: BLE001
        return ImageFont.load_default(size=size)


def _nice(target: float) -> float:
    """The 1-2-5 length at or below `target`."""
    if target <= 0:
        return 1.0
    e = 10 ** math.floor(math.log10(target))
    for m in (5, 2, 1):
        if m * e <= target:
            return m * e
    return e


def _sheet(views, dims, title: str, note: str, png: Path) -> None:
    from PIL import Image, ImageDraw

    w, h = PANEL
    cols, rows = 2, (len(views) + 1) // 2
    sheet = Image.new("RGB", (cols * w, HEADER + rows * (h + CAPTION)), "white")
    draw = ImageDraw.Draw(sheet)
    big, mid, small = _font(30), _font(21), _font(18)

    draw.text((24, 16), title, fill=(20, 22, 26), font=big)
    dim = f"{dims[0]:.2f} x {dims[1]:.2f} x {dims[2]:.2f} mm"
    tw = draw.textlength(dim, font=big)
    draw.text((cols * w - tw - 24, 16), dim, fill=(20, 22, 26), font=big)
    if note:
        nw = draw.textlength(note, font=small)
        draw.text(((cols * w - nw) / 2, 24), note, fill=(110, 114, 120), font=small)

    names = "XYZ"
    for i, ((img, scale), (caption, _, _, span)) in enumerate(zip(views, VIEWS)):
        x0 = (i % cols) * w
        y0 = HEADER + (i // cols) * (h + CAPTION)
        if span:
            a, b = span
            caption = f"{caption}    {dims[a]:.2f} x {dims[b]:.2f} mm"
        draw.text((x0 + 16, y0 + 6), caption, fill=(40, 44, 50), font=mid)
        sheet.paste(Image.fromarray(img), (x0, y0 + CAPTION))

        # scale bar, bottom left: the views are not at one scale
        px_per_mm = h / (2 * scale)
        length = _nice(0.22 * w / px_per_mm)
        bar = length * px_per_mm
        bx, by = x0 + 24, y0 + CAPTION + h - 30
        draw.rectangle((bx, by, bx + bar, by + 5), fill=(30, 32, 36))
        for tx in (bx, bx + bar):
            draw.rectangle((tx - 1, by - 6, tx + 1, by + 5), fill=(30, 32, 36))
        label = f"{length:g} mm"
        draw.text((bx + bar + 10, by - 9), label, fill=(30, 32, 36), font=small)

    # panel dividers
    for c in range(1, cols):
        draw.line((c * w, HEADER, c * w, sheet.height), fill=(205, 208, 212), width=2)
    for r in range(1, rows):
        y = HEADER + r * (h + CAPTION)
        draw.line((0, y, sheet.width, y), fill=(205, 208, 212), width=2)

    png.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(png)


def render(src: Path, png: Path, title: str | None = None) -> Path:
    """Draw `src` (a built <name>.3mf, or an STL) to `png`."""
    src, png = Path(src), Path(png)
    title = title or src.parent.name
    try:
        bodies, info = _load(src)
        pts = np.vstack([b["verts"] for b in bodies])
        dims = pts.max(0) - pts.min(0)
        views = _render_views(bodies)
        bits = []
        if info["objects"] > 1:
            bits.append(f"{info['objects']} objects")
        if info["plates"] > 1:
            bits.append(f"{info['plates']} plates, shown as modelled")
        _sheet(views, dims, title, "   ·   ".join(bits), png)
        return png
    except Exception as exc:  # noqa: BLE001 — rendering never fails a build
        print(f"  [info] VTK render failed ({type(exc).__name__}: {exc}); "
              "drawing the matplotlib sheet instead")
        return _render_mpl(src, png, title)


# ---------------------------------------------------------------------------
# the fallback: matplotlib, slow and flat, but it has never failed to run


def _render_mpl(src: Path, png: Path, title: str) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import trimesh
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection

    mesh = trimesh.load(str(src), force="mesh")
    if len(mesh.faces) > 60_000:
        try:
            mesh = mesh.simplify_quadric_decimation(face_count=60_000)
        except Exception:  # noqa: BLE001 — slow but correct beats absent
            pass
    light = np.array([-0.35, -0.55, 0.76])
    light /= np.linalg.norm(light)
    shade = 0.38 + 0.62 * np.clip(mesh.face_normals @ light, 0, 1)
    colors = np.clip(np.array([0.31, 0.53, 0.75])[None] * shade[:, None], 0, 1)
    tris = mesh.vertices[mesh.faces]
    lo, hi = mesh.bounds
    dims = hi - lo

    fig = plt.figure(figsize=(11, 10), dpi=150)
    fig.suptitle(f"{title}    {dims[0]:.2f} x {dims[1]:.2f} x {dims[2]:.2f} mm", fontsize=13)
    for i, (elev, azim, caption) in enumerate(
            [(24, -58, "isometric"), (0, -90, "front (X-Z)"),
             (0, 0, "right (Y-Z)"), (89.9, -90, "top (X-Y)")], start=1):
        ax = fig.add_subplot(2, 2, i, projection="3d")
        ax.set_proj_type("ortho")
        ax.add_collection3d(Poly3DCollection(tris, facecolors=colors, edgecolors="none"))
        ax.view_init(elev=elev, azim=azim)
        c, reach = (hi + lo) / 2, float(dims.max()) / 2 * 1.1
        ax.set_xlim(c[0] - reach, c[0] + reach)
        ax.set_ylim(c[1] - reach, c[1] + reach)
        ax.set_zlim(c[2] - reach, c[2] + reach)
        ax.set_box_aspect((1, 1, 1))
        ax.set_title(caption, fontsize=10)
    png.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(png)
    plt.close(fig)
    return png

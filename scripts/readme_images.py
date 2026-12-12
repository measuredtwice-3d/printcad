"""Rebuild the README's images in docs/images/.

  examples.png      every example part, front-left isometric, in its filament
                    colours, on a transparent background so it reads in
                    GitHub's light and dark themes
  before-after.png  cable_arch built with CHANNELS = 1, with the ceiling
                    `./cad check` fails painted red, beside the ribbed arch
                    that clears it

Build the parts first:

    ./cad sweep --build
    .venv/bin/python scripts/readme_images.py
"""
import os
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
os.environ.setdefault("VTK_DEFAULT_OPENGL_WINDOW", "vtkEGLRenderWindow")
sys.path.insert(0, str(root / "lib"))

import numpy as np                                   # noqa: E402
import vtk                                           # noqa: E402
from PIL import Image, ImageDraw, ImageFont          # noqa: E402
from vtk.util import numpy_support as ns             # noqa: E402

import build                                         # noqa: E402
import inspect_mesh                                  # noqa: E402
import render as R                                   # noqa: E402

IMAGES = root / "docs" / "images"
LABEL = (128, 132, 140, 255)       # mid grey: legible on white and on GitHub dark
ISO = R.VIEWS[0][1]
INTO_TUNNEL = (-0.8, -1.5, -0.5)   # front left, below the ceiling, looking up into it


def shot(bodies, direction, size=(1400, 1050), fit=None) -> Image.Image:
    """One view of `bodies`, transparent background, cropped to the part.

    `fit` frames the camera on other points instead, so two shots framed on
    the same points share a scale."""
    w, h = size
    ren = vtk.vtkRenderer()
    ren.SetBackground(1, 1, 1)
    ren.SetBackgroundAlpha(0.0)
    ren.UseFXAAOn()
    kit = vtk.vtkLightKit()
    kit.SetKeyLightIntensity(0.85)
    kit.AddLightsToRenderer(ren)
    vtk.vtkMapper.SetResolveCoincidentTopologyToPolygonOffset()
    vtk.vtkMapper.SetResolveCoincidentTopologyLineOffsetParameters(0, -6)
    for b in bodies:
        for a in R._actors(b):
            ren.AddActor(a)
    win = vtk.vtkRenderWindow()
    win.SetOffScreenRendering(1)
    win.SetAlphaBitPlanes(1)
    win.SetMultiSamples(0)
    win.SetSize(w, h)
    win.AddRenderer(ren)
    pts = np.vstack([b["verts"] for b in bodies]) if fit is None else fit
    R._fit(ren.GetActiveCamera(), pts, direction, (0, 0, 1), w / h)
    win.Render()
    grab = vtk.vtkWindowToImageFilter()
    grab.SetInput(win)
    grab.SetInputBufferTypeToRGBA()
    grab.ReadFrontBufferOff()
    grab.Update()
    arr = ns.vtk_to_numpy(grab.GetOutput().GetPointData().GetScalars()).reshape(h, w, 4)
    win.Finalize()
    im = Image.fromarray(np.flipud(arr).copy(), "RGBA")
    return im if fit is not None else im.crop(im.getbbox())


def font(size):
    return ImageFont.truetype("DejaVuSans.ttf", size)


def grid(tiles, cols, tw, th, out: Path, label_h=48):
    """Tiles of (image, label, colour) on a transparent sheet."""
    rows = -(-len(tiles) // cols)
    sheet = Image.new("RGBA", (tw * cols, (th + label_h) * rows), (0, 0, 0, 0))
    d = ImageDraw.Draw(sheet)
    f = font(26)
    for i, (im, label, colour) in enumerate(tiles):
        x0, y0 = (i % cols) * tw, (i // cols) * (th + label_h)
        im = im.copy()
        im.thumbnail((tw - 70, th - 30), Image.LANCZOS)
        sheet.alpha_composite(im, (x0 + (tw - im.width) // 2, y0 + th - im.height - 8))
        w = d.textlength(label, font=f)
        d.text((x0 + (tw - w) / 2, y0 + th + 6), label, fill=colour, font=f)
    sheet.save(out, optimize=True)
    print(f"wrote {out.relative_to(root)} {sheet.size}")


def part_bodies(part):
    out = root / "out" / part
    f = out / f"{part}.3mf"
    return R._load(f if f.exists() else out / "part.3mf")[0]


def examples():
    parts = [("colour_knobs", "colour_knobs · six filaments, two plates"),
             ("cable_arch", "cable_arch · fixed by a check"),
             ("l_bracket", "l_bracket · build123d"),
             ("tray", "tray · OpenSCAD"),
             ("gf_bin_2x1x3", "gridfinity bin · just parameters"),
             ("gf_baseplate_4x2", "gridfinity baseplate · just parameters")]
    tiles = [(shot(part_bodies(p), ISO), label, LABEL) for p, label in parts]
    grid(tiles, 3, 760, 470, IMAGES / "examples.png")


def before_after():
    """The draft as `./cad check` sees it, beside the part that passes."""
    scratch = root / "out" / "cable_arch" / "readme_flat.stl"
    build._build_scad(root / "parts" / "cable_arch" / "part.scad", scratch, {"CHANNELS": 1})
    report = inspect_mesh.inspect(scratch, None)
    worst = report.metrics["bridges"][0]
    span, (_, _, z) = worst["span_mm"], worst["xyz"]

    after = part_bodies("cable_arch")
    colour = after[0]["rgb"][0]
    before = R._load(scratch)[0]
    for b in before:
        b["rgb"][:] = colour
        tri = b["verts"][b["tris"]]
        n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
        ceiling = (n[:, 2] < -0.98) & (np.abs(tri[:, :, 2].mean(1) - z) < 0.05)
        b["rgb"][ceiling] = R._hex("#FF3B2F")
    scratch.unlink()

    # one frame for both, so the two are drawn at the same scale
    frame = np.vstack([b["verts"] for b in after + before])
    pair = [shot(before, INTO_TUNNEL, fit=frame), shot(after, INTO_TUNNEL, fit=frame)]
    box = pair[1].getbbox()
    lo = min(box[1], pair[0].getbbox()[1])
    box = (min(box[0], pair[0].getbbox()[0]), lo, max(box[2], pair[0].getbbox()[2]), box[3])
    tiles = [(pair[0].crop(box), f"one tunnel: FAIL, a {span:.0f} mm bridge", (214, 64, 56, 255)),
             (pair[1].crop(box), "with a rib: two 12.8 mm bridges, ok", (46, 160, 67, 255))]
    grid(tiles, 2, 900, 400, IMAGES / "before-after.png")


if __name__ == "__main__":
    IMAGES.mkdir(parents=True, exist_ok=True)
    examples()
    before_after()

"""Render helpers for the README's images in docs/images/.

shot() renders built parts on a transparent background, so a picture reads
in GitHub's light and dark themes; grid() lays shots out with labels.
parts.png was made with these from parts whose models are not in this repo;
the views-*.png are `./cad view` output as written.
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

import render as R                                   # noqa: E402

IMAGES = root / "docs" / "images"
LABEL = (128, 132, 140, 255)       # mid grey: legible on white and on GitHub dark
ISO = R.VIEWS[0][1]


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

"""./cad probe — measure a built part without rendering it.

Every mode here replaces a scratchpad script that was written, used once and
thrown away. The session that produced parts/ws2812_jig measured slot widths,
section rings and containment maps that way; none of it was checked in, so
the next question started from nothing.

The expensive habit this exists to kill is "render the part to see whether the
feature is there". A render of a 0.8 mm engraving is blank floor, and a render
of a slot bank looks identical whether the slots are 1.60 mm or 0.64 mm wide.
`--map` shows a label's handedness, a groove cut through it and an overrun
edge in 30 lines of text, at no image cost at all.

Everything is reported in MODEL coordinates — the part's own frame, as written
in part.scad — matching inspect_mesh and spec.json. A 3MF's <item transform>
carries the plate offset, so the scene geometry is taken raw and untransformed.
"""

from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import trimesh

from inspect_mesh import _section_rings, _through_holes, clean_mesh


# ---------------------------------------------------------------------------
# loading


def load(target: str) -> trimesh.Trimesh:
    """A part name or a path to a .stl/.3mf, as one mesh in model coordinates.

    A part name resolves through cli._built_output, so `probe ws2812_jig` and
    `check ws2812_jig` always look at the same file. Scene geometry is taken
    raw: trimesh.load(force="mesh") would apply the <item transform> that
    print_profile writes and hand back plate coordinates, which is exactly the
    mismatch that made jot_gauge fail its own contacts check.
    """
    path = Path(target)
    if not path.exists():
        import cli

        path = cli._built_output(target)
        if not path.exists():
            raise SystemExit(f"no built output for '{target}' — run ./cad build {target}")
    loaded = trimesh.load(str(path))
    if isinstance(loaded, trimesh.Scene):
        geoms = list(loaded.geometry.values())
        mesh = geoms[0] if len(geoms) == 1 else trimesh.util.concatenate(geoms)
    else:
        mesh = loaded
    mesh, _ = clean_mesh(mesh)
    return mesh


def _resolve_path(target: str) -> Path:
    path = Path(target)
    if path.exists():
        return path
    import cli

    return cli._built_output(target)


# ---------------------------------------------------------------------------
# modes


def section(mesh, z_lo: float, z_hi: float | None = None, step: float = 1.0) -> list[dict]:
    """Interior rings at one height or across a range.

    An interior ring is an opening seen at that z — a pocket, a bore, an
    engraved channel. Walking a range is how a through-feature is told from a
    blind one, and how micro_gauge's 0.1 mm membrane was finally pinned down:
    no ring at z=0.02/0.05/0.08, one ring at 0.12.
    """
    levels = [z_lo] if z_hi is None else list(
        np.arange(z_lo, z_hi + step / 2, step))
    out = []
    for z in levels:
        rings = _section_rings(mesh, float(z))
        out.append({
            "z": round(float(z), 4),
            "count": len(rings),
            "rings": [{
                "w": round(r.w, 4), "h": round(r.h, 4),
                "area": round(r.area, 4),
                "at": [round(r.cx, 4), round(r.cy, 4)],
                "margin": round(r.margin, 4),
            } for r in sorted(rings, key=lambda r: -r.area)],
        })
    return out


def scan(mesh, axis: str, at: float, z: float, step: float = 0.01) -> list[dict]:
    """Void runs across the part, perpendicular to `axis`, at height z.

    This is inspect_mesh's slot scanner with the verdict taken off — it reports
    what is there rather than judging it against a declared width. The step is
    fine by default because a slot narrower than the step is missed entirely,
    which is the very defect the scanner exists to catch.

    A run touching either end of the sweep is dropped: that is the open air
    beyond the part, not a slot.
    """
    ax = 0 if axis == "x" else 1
    cross = 1 - ax
    lo, hi = float(mesh.bounds[0][cross]), float(mesh.bounds[1][cross])
    coords = np.arange(lo, hi, step)
    pts = np.zeros((len(coords), 3))
    pts[:, ax] = at
    pts[:, cross] = coords
    pts[:, 2] = z
    inside = mesh.contains(pts)

    runs, start = [], None
    for i, solid in enumerate(inside):
        if not solid and start is None:
            start = i
        if solid and start is not None:
            runs.append((start, i - 1))
            start = None
    if start is not None:
        runs.append((start, len(coords) - 1))

    out = []
    for a, b in runs:
        # A run that starts at the first sample or ends at the last one runs
        # off the edge of the part.
        if a == 0 or b == len(coords) - 1:
            continue
        out.append({
            "start": round(float(coords[a]), 4),
            "end": round(float(coords[b]), 4),
            "width": round(float(coords[b] - coords[a]), 4),
        })
    return out


def scan_top(mesh, step: float = 0.25, box: tuple | None = None) -> dict:
    """Height map from above: the distinct heights and how much each covers.

    Answers "is the channel filled" and "did the shave land where it was
    meant to" without a render — a filled channel shows one height where two
    were expected.
    """
    b = mesh.bounds
    x0, y0, x1, y1 = (box if box else (b[0][0], b[0][1], b[1][0], b[1][1]))
    xs = np.arange(x0 + step / 2, x1, step)
    ys = np.arange(y0 + step / 2, y1, step)
    gx, gy = np.meshgrid(xs, ys)
    origins = np.column_stack([gx.ravel(), gy.ravel(),
                               np.full(gx.size, float(b[1][2]) + 1.0)])
    dirs = np.tile([0.0, 0.0, -1.0], (len(origins), 1))
    locs, ray_idx, _ = mesh.ray.intersects_location(origins, dirs,
                                                    multiple_hits=False)
    heights = np.full(len(origins), np.nan)
    heights[ray_idx] = locs[:, 2]

    cell = step * step
    hit = heights[~np.isnan(heights)]
    # Quantise to 0.01 mm: a tessellated surface returns a spread of values
    # that are one plane, and a list of 4000 "distinct" heights is not a summary.
    levels = {}
    for h in np.round(hit, 2):
        levels[float(h)] = levels.get(float(h), 0) + 1
    return {
        "box": [round(float(v), 3) for v in (x0, y0, x1, y1)],
        "step": step,
        "miss_mm2": round(float(np.isnan(heights).sum() * cell), 2),
        "heights": [{"z": z, "area_mm2": round(n * cell, 2)}
                    for z, n in sorted(levels.items(), key=lambda kv: -kv[1])],
    }


def containment_grid(mesh, z: float, box: tuple, step: float = 0.1):
    """(grid, xs, ys) of solid/void at height z. Row 0 is the LOWEST y."""
    x0, y0, x1, y1 = box
    xs = np.arange(x0 + step / 2, x1, step)
    ys = np.arange(y0 + step / 2, y1, step)
    gx, gy = np.meshgrid(xs, ys)
    pts = np.column_stack([gx.ravel(), gy.ravel(), np.full(gx.size, float(z))])
    grid = mesh.contains(pts).reshape(len(ys), len(xs))
    return grid, xs, ys


def ascii_map(mesh, z: float, box: tuple, step: float = 0.1) -> str:
    """Containment map seen from +Z: '#' solid, '.' void, y increasing UP.

    Printed with the highest y first so the picture matches the part seen from
    above with +x to the right — the same orientation as a top view, so a
    mirrored label looks mirrored here too. This is what proved printcad's own
    engraving lint was inverted: the map of out/ws2812_gauge at z=1.35 reads
    "9 . 1" with every glyph reversed.
    """
    grid, xs, ys = containment_grid(mesh, z, box, step)
    lines = []
    for row in range(len(ys) - 1, -1, -1):
        lines.append(f"{ys[row]:7.2f} |" +
                     "".join("#" if v else "." for v in grid[row]))
    # x axis: a ruler under the map, ticked where the label fits.
    axis = [" " * 9]
    ticks = " " * len(xs)
    for i in range(0, len(xs), max(1, len(xs) // 8)):
        lab = f"{xs[i]:.1f}"
        if i + len(lab) <= len(ticks):
            ticks = ticks[:i] + lab + ticks[i + len(lab):]
    lines.append(" " * 8 + "+" + "-" * len(xs))
    lines.append(" " * 9 + ticks)
    lines.append(f"        z = {z:g}, step {step:g} mm, "
                 f"x {box[0]:g}..{box[2]:g}, y {box[1]:g}..{box[3]:g}")
    return "\n".join(lines)


def widths(mesh, z: float, box: tuple | None = None, step: float = 0.05) -> dict:
    """Narrowest void run and narrowest solid run at height z, and where.

    A distance transform on the containment grid, which is what "will this
    engraving print at a 0.4 mm nozzle" actually reduces to. The micro icon
    was redesigned off exactly this measurement: strokes at 0.37 mm and gaps
    at 0.74 mm, neither visible in any render — ./cad view and ./cad show both
    draw a 0.8 mm engraving as blank floor.

    The reported width is 2x the peak distance-to-edge, so a channel is
    measured across, not from its centreline.
    """
    import cv2

    b = mesh.bounds
    x0, y0, x1, y1 = (box if box else (b[0][0], b[0][1], b[1][0], b[1][1]))
    grid, xs, ys = containment_grid(mesh, z, (x0, y0, x1, y1), step)

    def widest(mask) -> tuple[float, list] | None:
        """Peak of the distance transform: the middle of the fattest run."""
        m = np.ascontiguousarray(mask.astype(np.uint8))
        if not m.any():
            return None
        dist = cv2.distanceTransform(m, cv2.DIST_L2, 5)
        r, c = np.unravel_index(int(np.argmax(dist)), dist.shape)
        return float(dist[r, c]) * step * 2.0, [float(xs[c]), float(ys[r])]

    out = {"z": z, "step": step,
           "box": [round(float(v), 3) for v in (x0, y0, x1, y1)]}
    # The narrowest run is found by eroding: a feature that survives N erosions
    # is at least 2N wide. Take the thinnest connected component instead by
    # measuring each component's own peak distance.
    for label, mask in (("void", ~grid), ("solid", grid)):
        m = np.ascontiguousarray(mask.astype(np.uint8))
        if not m.any():
            out[f"min_{label}"] = None
            continue
        n, comps = cv2.connectedComponents(m)
        dist = cv2.distanceTransform(m, cv2.DIST_L2, 5)
        best = None
        for ci in range(1, n):
            sel = comps == ci
            if sel.sum() < 2:
                continue
            peak = float(dist[sel].max()) * step * 2.0
            r, c = np.unravel_index(int(np.argmax(np.where(sel, dist, -1))),
                                    dist.shape)
            if best is None or peak < best[0]:
                best = (peak, [round(float(xs[c]), 3), round(float(ys[r]), 3)])
        out[f"min_{label}"] = ({"width": round(best[0], 3), "at": best[1]}
                               if best else None)
        wide = widest(mask)
        out[f"max_{label}"] = ({"width": round(wide[0], 3),
                                "at": [round(v, 3) for v in wide[1]]}
                               if wide else None)
    return out


def bodies(mesh) -> list[dict]:
    """Per connected body: volume, bbox, faces. A boolean that quietly split
    a part into two shows here as two entries, which is how the tab-keying
    groove's 8 inverted shells were finally counted."""
    out = []
    for i, part in enumerate(mesh.split(only_watertight=False)):
        b = part.bounds
        out.append({
            "body": i,
            "volume_mm3": round(float(part.volume), 3),
            "faces": int(len(part.faces)),
            "bbox_min": [round(float(v), 4) for v in b[0]],
            "bbox_max": [round(float(v), 4) for v in b[1]],
            "size": [round(float(v), 4) for v in (b[1] - b[0])],
        })
    return out


def points(mesh, pts: list[list[float]]) -> list[dict]:
    """Containment at named coordinates. CLAUDE.md's "verify with point
    containment, not renders" as a one-liner — choose points mid-material,
    since a point exactly on a surface answers unreliably."""
    arr = np.asarray(pts, dtype=float)
    inside = mesh.contains(arr)
    return [{"at": [round(float(v), 4) for v in p],
             "state": "solid" if s else "void"}
            for p, s in zip(arr.tolist(), inside)]


# The keys worth reading back out of a 3MF: the ones printcad corrects, and
# the ones that have silently shipped wrong. elefant_foot_compensation was 0
# on every part this project ever built until someone looked.
META_KEYS = ("print_settings_id", "layer_height", "wall_loops",
             "sparse_infill_density", "enable_support",
             "elefant_foot_compensation")


def meta(path: Path) -> dict:
    """The plate/object layout and the print settings a 3MF actually carries."""
    if path.suffix.lower() != ".3mf":
        return {"error": f"{path.name} is not a 3MF — no settings to read"}
    out: dict = {"file": str(path)}
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        if "Metadata/model_settings.config" in names:
            import xml.etree.ElementTree as ET

            root = ET.fromstring(z.read("Metadata/model_settings.config"))
            objs = []
            for obj in root.iter("object"):
                d = {"id": obj.get("id")}
                for md in obj.findall("metadata"):
                    d[md.get("key")] = md.get("value")
                objs.append(d)
            plates = []
            for plate in root.iter("plate"):
                p = {}
                for md in plate.findall("metadata"):
                    p[md.get("key")] = md.get("value")
                p["instances"] = [i.get("identify_id")
                                  for i in plate.findall("model_instance")]
                plates.append(p)
            out["objects"] = objs
            out["plates"] = plates
        if "Metadata/project_settings.config" in names:
            settings = json.loads(z.read("Metadata/project_settings.config"))
            out["settings"] = {k: settings.get(k) for k in META_KEYS
                               if k in settings}
    return out


# ---------------------------------------------------------------------------
# CLI


def _parse_box(s: str) -> tuple:
    parts = [float(v) for v in s.split(",")]
    if len(parts) != 4:
        raise SystemExit("--box wants x0,y0,x1,y1")
    return tuple(parts)


def add_parser(sub) -> str:
    p = sub.add_parser("probe", help="measure a built part (sections, scans, maps)")
    p.add_argument("target", metavar="part|path",
                   help="a part name, or a path to a .stl/.3mf")
    p.add_argument("--section", metavar="z=A[..B]",
                   help="interior rings at a height, or across a range")
    # nargs="+" so the natural `--scan axis=x at=12 z=6.3` works: the shell
    # hands argparse three words, not one.
    p.add_argument("--scan", nargs="+", metavar="axis=x at=V z=Z",
                   help="void runs across the part at a height")
    p.add_argument("--scan-top", action="store_true",
                   help="height map from above: distinct heights and their areas")
    p.add_argument("--map", metavar="z=Z",
                   help="ASCII containment map from +Z (needs --box)")
    p.add_argument("--widths", metavar="z=Z",
                   help="narrowest void and solid run at a height")
    p.add_argument("--bodies", action="store_true",
                   help="per body: volume, bbox, faces")
    p.add_argument("--points", nargs="+", metavar="X,Y,Z",
                   help="containment at each point")
    p.add_argument("--meta", action="store_true",
                   help="a 3MF's plates/objects and its print settings")
    p.add_argument("--box", metavar="X0,Y0,X1,Y1", help="restrict to this footprint")
    p.add_argument("--step", type=float, help="sampling pitch in mm")
    p.add_argument("--json", action="store_true", dest="as_json",
                   help="machine-readable output")
    return "probe"


def _kv(s: str) -> dict:
    """'axis=x at=12 z=6.3' -> {'axis': 'x', 'at': '12', 'z': '6.3'}, and a
    bare 'z=1.35' the same way."""
    out = {}
    for token in s.replace(",", " ").split():
        if "=" in token:
            k, v = token.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def run(args) -> int:
    modes = [args.section, args.scan, args.scan_top, args.map, args.widths,
             args.bodies, args.points, args.meta]
    if not any(modes):
        print("probe: pick a mode — --section, --scan, --scan-top, --map, "
              "--widths, --bodies, --points or --meta", file=sys.stderr)
        return 2

    box = _parse_box(args.box) if args.box else None
    result: dict = {}
    text: list[str] = []

    if args.meta:
        result["meta"] = meta(_resolve_path(args.target))
        text.append(json.dumps(result["meta"], indent=1))

    needs_mesh = any([args.section, args.scan, args.scan_top, args.map,
                      args.widths, args.bodies, args.points])
    mesh = load(args.target) if needs_mesh else None

    if args.section:
        kv = _kv(args.section)
        spec = kv.get("z", "")
        if ".." in spec:
            lo, hi = (float(v) for v in spec.split(".."))
        else:
            lo, hi = float(spec), None
        levels = section(mesh, lo, hi, args.step if args.step else 1.0)
        result["section"] = levels
        for lv in levels:
            text.append(f"z = {lv['z']:g}: {lv['count']} opening(s)")
            for r in lv["rings"]:
                text.append(f"    {r['w']:.3f} x {r['h']:.3f} mm, "
                            f"area {r['area']:.2f} mm2, at "
                            f"({r['at'][0]:.2f}, {r['at'][1]:.2f}), "
                            f"margin {r['margin']:.3f} mm")

    if args.scan:
        kv = _kv(" ".join(args.scan))
        runs = scan(mesh, kv.get("axis", "x"), float(kv["at"]), float(kv["z"]),
                    args.step if args.step else 0.01)
        result["scan"] = runs
        text.append(f"{len(runs)} void run(s) across "
                    f"{'y' if kv.get('axis', 'x') == 'x' else 'x'} at "
                    f"{kv.get('axis', 'x')}={kv['at']}, z={kv['z']}:")
        for r in runs:
            text.append(f"    {r['start']:8.3f} -> {r['end']:8.3f}   "
                        f"width {r['width']:.3f} mm")

    if args.scan_top:
        top = scan_top(mesh, args.step if args.step else 0.25, box)
        result["scan_top"] = top
        text.append(f"height map over {top['box']}, step {top['step']} mm:")
        for h in top["heights"]:
            text.append(f"    z = {h['z']:8.2f}   {h['area_mm2']:9.2f} mm2")
        if top["miss_mm2"]:
            text.append(f"    (no surface) {top['miss_mm2']:9.2f} mm2")

    if args.map:
        if not box:
            print("--map needs --box x0,y0,x1,y1", file=sys.stderr)
            return 2
        z = float(_kv(args.map).get("z"))
        step = args.step if args.step else 0.1
        text.append(ascii_map(mesh, z, box, step))
        if args.as_json:
            grid, xs, ys = containment_grid(mesh, z, box, step)
            result["map"] = {"z": z, "step": step, "box": list(box),
                             "rows": ["".join("#" if v else "." for v in row)
                                      for row in grid[::-1]]}

    if args.widths:
        z = float(_kv(args.widths).get("z"))
        w = widths(mesh, z, box, args.step if args.step else 0.05)
        result["widths"] = w
        for label in ("void", "solid"):
            v = w.get(f"min_{label}")
            text.append(f"narrowest {label:5s} run: "
                        + (f"{v['width']:.3f} mm at ({v['at'][0]:g}, {v['at'][1]:g})"
                           if v else "none"))

    if args.bodies:
        bs = bodies(mesh)
        result["bodies"] = bs
        # Through-holes come with the body report: a bore's margin to the
        # nearest edge is what cracked upper_stretcher in service, and it is
        # cheap to have already measured when the question comes up.
        holes = _through_holes(mesh)
        result["holes"] = holes
        text.append(f"{len(bs)} bodies:")
        for b in bs:
            text.append(f"    #{b['body']}  {b['volume_mm3']:10.3f} mm3  "
                        f"{b['faces']:6d} faces  "
                        f"{b['size'][0]:.2f} x {b['size'][1]:.2f} x {b['size'][2]:.2f} mm")
        if holes:
            text.append(f"{len(holes)} through-hole(s):")
            for h in holes:
                text.append(f"    dia {h['dia']:.2f} mm at "
                            f"({h['at'][0]:.2f}, {h['at'][1]:.2f}), "
                            f"{h['min_wall']:.2f} mm to the edge, "
                            f"z {h['z_range'][0]:.2f}..{h['z_range'][1]:.2f}")

    if args.points:
        pts = [[float(v) for v in p.split(",")] for p in args.points]
        got = points(mesh, pts)
        result["points"] = got
        for g in got:
            text.append(f"    ({g['at'][0]:g}, {g['at'][1]:g}, {g['at'][2]:g})  "
                        f"{g['state']}")

    print(json.dumps(result, indent=1) if args.as_json else "\n".join(text))
    return 0

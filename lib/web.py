"""./cad web — a browser viewer for built parts.

Reads out/<part>/part.3mf (or part.stl), the same file Bambu Studio opens, so
what it shows is what will be sliced: every object, each split/assemble part in
the filament it prints in, the plates, and the WARN/FAIL locations from
report.json drawn into the scene as boxes. The page polls for a rebuild and
reloads in place, keeping the camera.

It works for every part whatever the engine — OpenSCAD, build123d,
multi-object, colour plans — because it never looks at the source, only at
what `./cad build` wrote. Nothing is pushed anywhere: open the URL in any
browser (from WSL, Windows' own browser reaches localhost) or in VS Code's
Simple Browser.
"""

from __future__ import annotations

import json
import re
import struct
import sys
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import numpy as np

import build as build_mod

HTML = Path(__file__).with_name("web_viewer.html")
# three.js, vendored so the viewer never depends on a CDN (libs/three-web/README.md)
VENDOR = Path(__file__).resolve().parent.parent / "libs" / "three-web"

# ---------------------------------------------------------------------------
# reading a built 3MF


_OBJECT = re.compile(r'<object id="(\d+)"([^>]*)>(.*?)</object>', re.S)
_NAME = re.compile(r'\bname="([^"]*)"')
_VERTEX = re.compile(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"')
_TRIANGLE = re.compile(r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"([^>]*)/?>')
_PAINT = re.compile(r'paint_color="([^"]*)"')
_COMPONENT = re.compile(r'<component\b([^>]*)/?>')
_ITEM = re.compile(r'<item\b([^>]*)/?>')
_ATTR = lambda key: re.compile(rf'\b{key}="([^"]*)"')  # noqa: E731
_OBJECTID, _TRANSFORM = _ATTR("objectid"), _ATTR("transform")

IDENTITY = [1.0, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0]


def paint_slot(code: str) -> int | None:
    """The filament slot of an unsplit painted triangle — the inverse of
    colours.paint_code. A split triangle (a longer bitstream) returns None and
    keeps its object's filament: the viewer shows painting by whole triangles,
    which is all printcad writes."""
    if code in ("4", "8"):
        return int(code) // 4
    if len(code) == 2 and code.endswith("C"):
        try:
            return int(code[0], 16) + 3
        except ValueError:
            return None
    return None


def _transform(attrs: str) -> list[float]:
    m = _TRANSFORM.search(attrs)
    if not m:
        return list(IDENTITY)
    vals = [float(v) for v in m.group(1).split()]
    return vals if len(vals) == 12 else list(IDENTITY)


def _settings(z: zipfile.ZipFile) -> tuple[dict, dict, list[str]]:
    """(id -> extruder, id -> plate, filament colours) from Bambu's metadata.

    model_settings.config names an extruder for every object and for every
    part of a split/assembled object (the part id is the component's object
    id); <plate> blocks list which objects sit on which plate."""
    extruder, plate = {}, {}
    try:
        cfg = z.read("Metadata/model_settings.config").decode("utf-8", "replace")
    except KeyError:
        cfg = ""
    for tag, oid, body in re.findall(r'<(object|part) id="(\d+)"[^>]*>(.*?)(?=<object |<part |<plate>|</config>|$)',
                                     cfg, re.S):
        m = re.search(r'key="extruder" value="(\d+)"', body)
        if m:
            extruder[oid] = int(m.group(1))
    for body in re.findall(r"<plate>(.*?)</plate>", cfg, re.S):
        m = re.search(r'key="plater_id" value="(\d+)"', body)
        if not m:
            continue
        for oid in re.findall(r'key="object_id" value="(\d+)"', body):
            plate[oid] = int(m.group(1))
    colours: list[str] = []
    try:
        proj = json.loads(z.read("Metadata/project_settings.config"))
        colours = list(proj.get("filament_colour") or [])
    except (KeyError, ValueError):
        pass
    return extruder, plate, colours


def read_3mf(path: Path) -> tuple[dict, dict]:
    """(scene, meshes). `scene` is JSON for the page; `meshes` maps a mesh
    object id to (vertices float32 Nx3, triangles uint32 Mx3, per-triangle
    slot int8 or None) in model coordinates — the raw object geometry, before
    any <item> placement."""
    with zipfile.ZipFile(path) as z:
        xml = z.read("3D/3dmodel.model").decode("utf-8", "replace")
        extruder, plate, colours = _settings(z)

    meshes, names, comps = {}, {}, {}
    for oid, attrs, body in _OBJECT.findall(xml):
        m = _NAME.search(attrs)
        names[oid] = m.group(1) if m else f"object {oid}"
        if "<mesh" in body:
            verts = np.array(_VERTEX.findall(body), dtype=np.float32).reshape(-1, 3)
            tris_raw = _TRIANGLE.findall(body)
            tris = np.array([t[:3] for t in tris_raw], dtype=np.uint32).reshape(-1, 3)
            slots = None
            if any("paint_color" in t[3] for t in tris_raw):
                slots = np.zeros(len(tris_raw), dtype=np.int8)
                for i, t in enumerate(tris_raw):
                    pm = _PAINT.search(t[3])
                    if pm:
                        slots[i] = paint_slot(pm.group(1)) or 0
            meshes[oid] = (verts, tris, slots)
        else:
            comps[oid] = [(_OBJECTID.search(a).group(1), _transform(a))
                          for a in _COMPONENT.findall(body) if _OBJECTID.search(a)]

    def colour(slot: int) -> str:
        if 1 <= slot <= len(colours):
            return colours[slot - 1]
        return "#B8BCC6"

    objects = []
    for attrs in _ITEM.findall(xml):
        m = _OBJECTID.search(attrs)
        if not m:
            continue
        oid = m.group(1)
        own = extruder.get(oid, 1)
        if oid in comps:
            parts = [{"mesh": cid, "name": names.get(cid, cid),
                      "slot": extruder.get(cid, own), "transform": tf}
                     for cid, tf in comps[oid] if cid in meshes]
        else:
            parts = [{"mesh": oid, "name": names.get(oid, oid), "slot": own,
                      "transform": list(IDENTITY)}]
        for p in parts:
            p["colour"] = colour(p["slot"])
            p["painted"] = meshes[p["mesh"]][2] is not None
            p["triangles"] = int(len(meshes[p["mesh"]][1]))
        objects.append({"id": oid, "name": names.get(oid, oid),
                        "plate": plate.get(oid, 1), "transform": _transform(attrs),
                        "parts": parts})

    n_plates = max([o["plate"] for o in objects] + [1])
    try:
        import cadkit
        import colours as colours_mod

        bed = [cadkit.BED_X, cadkit.BED_Y]
        origins = {p: colours_mod.plate_origin(p, n_plates, *bed) for p in range(1, n_plates + 1)}
    except Exception:  # noqa: BLE001 — a viewer never fails on layout
        bed, origins = [256.0, 256.0], {1: (0.0, 0.0)}
    scene = {"objects": objects, "filaments": colours, "bed": bed,
             "plates": {str(k): list(v) for k, v in origins.items()}}
    return scene, meshes


def read_stl(path: Path) -> tuple[dict, dict]:
    import trimesh

    mesh = trimesh.load(str(path), force="mesh")
    meshes = {"1": (np.asarray(mesh.vertices, dtype=np.float32),
                    np.asarray(mesh.faces, dtype=np.uint32), None)}
    part = {"mesh": "1", "name": path.parent.name, "slot": 1, "colour": "#B8BCC6",
            "transform": list(IDENTITY), "painted": False, "triangles": len(mesh.faces)}
    scene = {"objects": [{"id": "1", "name": path.parent.name, "plate": 1,
                          "transform": list(IDENTITY), "parts": [part]}],
             "filaments": [], "bed": [256.0, 256.0], "plates": {"1": [0.0, 0.0]}}
    return scene, meshes


def mesh_bytes(verts: np.ndarray, tris: np.ndarray, slots) -> bytes:
    """uint32 nverts, uint32 ntris, uint32 has_slots, float32 xyz..., uint32 abc...,
    then int8 slot per triangle when painted. Little-endian, 4-byte aligned
    up to the slots, which the page reads as an Int8Array of its own."""
    head = struct.pack("<III", len(verts), len(tris), 0 if slots is None else 1)
    body = verts.astype("<f4").tobytes() + tris.astype("<u4").tobytes()
    return head + body + (b"" if slots is None else slots.astype(np.int8).tobytes())


# ---------------------------------------------------------------------------
# the check's locations


_BOX_TEXT = re.compile(
    r"x\[(-?[\d.]+),\s*(-?[\d.]+)\]\s*y\[(-?[\d.]+),\s*(-?[\d.]+)\]\s*z\[(-?[\d.]+),\s*(-?[\d.]+)\]")


def report_locations(report: dict) -> dict:
    """The report, with every located WARN/FAIL given a box to draw.

    Two places carry a location: `*_bounds` metrics ([lo, hi]) and an
    `x[a,b] y[c,d] z[e,f]` span written into a check's detail. A WARN that
    carries coordinates is a place to go and look (CLAUDE.md), so the viewer
    puts the box in the scene rather than leaving it as text."""
    checks = []
    for c in report.get("checks", []):
        c = dict(c)
        m = _BOX_TEXT.search(c.get("detail", ""))
        if m:
            x0, x1, y0, y1, z0, z1 = (float(v) for v in m.groups())
            c["box"] = [[x0, y0, z0], [x1, y1, z1]]
        checks.append(c)
    boxes = []
    for key, val in (report.get("metrics") or {}).items():
        if key.endswith("_bounds") and isinstance(val, list) and len(val) == 2:
            try:
                lo, hi = [float(v) for v in val[0]], [float(v) for v in val[1]]
            except (TypeError, ValueError):
                continue
            if len(lo) == 3 and len(hi) == 3:
                boxes.append({"name": key, "box": [lo, hi]})
    return {"status": report.get("status"), "checks": checks, "boxes": boxes}


# ---------------------------------------------------------------------------
# the server


def _built(name: str) -> Path | None:
    out = build_mod.OUT / name
    for f in ("part.3mf", "part.stl"):
        if (out / f).exists():
            return out / f
    return None


def list_parts() -> list[dict]:
    parts = []
    for d in sorted(build_mod.OUT.iterdir()) if build_mod.OUT.exists() else []:
        f = _built(d.name) if d.is_dir() else None
        if f is None:
            continue
        status = None
        rep = d / "report.json"
        if rep.exists():
            try:
                status = json.loads(rep.read_text()).get("status")
            except ValueError:
                pass
        parts.append({"name": d.name, "mtime": f.stat().st_mtime, "status": status})
    return parts


def stamp(name: str) -> str:
    f = _built(name)
    rep = build_mod.OUT / name / "report.json"
    bits = [f.stat().st_mtime_ns if f else 0, rep.stat().st_mtime_ns if rep.exists() else 0]
    return "-".join(str(b) for b in bits)


class _Cache:
    """One parsed part at a time, keyed by its file's mtime — a 10 MB model
    parses in about a second, and the page asks for the scene and then each
    mesh, so parse once per build."""

    def __init__(self):
        self.key, self.value = None, None

    def get(self, name: str):
        f = _built(name)
        if f is None:
            return None
        key = (name, f.stat().st_mtime_ns)
        if key != self.key:
            self.value = read_3mf(f) if f.suffix == ".3mf" else read_stl(f)
            self.key = key
        return self.value


def make_handler(cache: _Cache):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quiet: the terminal is the user's
            pass

        def _send(self, body: bytes, ctype: str, code: int = 200):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200):
            self._send(json.dumps(obj).encode(), "application/json", code)

        def do_GET(self):  # noqa: N802
            url = urlparse(self.path)
            parts = [unquote(p) for p in url.path.strip("/").split("/") if p]
            try:
                if not parts or parts == ["index.html"]:
                    return self._send(HTML.read_bytes(), "text/html; charset=utf-8")
                if len(parts) == 2 and parts[0] == "vendor":
                    f = VENDOR / parts[1]
                    if f.suffix == ".js" and f.is_file() and f.parent == VENDOR:
                        return self._send(f.read_bytes(), "text/javascript; charset=utf-8")
                    return self._json({"error": "not found"}, 404)
                if parts == ["api", "parts"]:
                    return self._json(list_parts())
                if len(parts) >= 3 and parts[0] == "api":
                    name, what = parts[1], parts[2]
                    if "/" in name or name.startswith("."):
                        return self._json({"error": "bad part"}, 400)
                    if what == "stamp":
                        return self._json({"stamp": stamp(name)})
                    if what == "report":
                        rep = build_mod.OUT / name / "report.json"
                        if not rep.exists():
                            return self._json({"status": None, "checks": [], "boxes": []})
                        return self._json(report_locations(json.loads(rep.read_text())))
                    got = cache.get(name)
                    if got is None:
                        return self._json({"error": f"no built output for {name}"}, 404)
                    scene, meshes = got
                    if what == "scene":
                        return self._json(scene)
                    if what == "mesh" and len(parts) == 4 and parts[3] in meshes:
                        return self._send(mesh_bytes(*meshes[parts[3]]),
                                          "application/octet-stream")
                return self._json({"error": "not found"}, 404)
            except BrokenPipeError:
                pass
            except Exception as e:  # noqa: BLE001 — report it to the page
                try:
                    self._json({"error": f"{type(e).__name__}: {e}"}, 500)
                except Exception:  # noqa: BLE001
                    pass

    return Handler


def serve(host: str, port: int, part: str | None) -> int:
    server = ThreadingHTTPServer((host, port), make_handler(_Cache()))
    url = f"http://localhost:{server.server_address[1]}/"
    if part:
        url += f"?part={part}"
    print(f"printcad viewer: {url}", flush=True)
    print("reloads itself after every ./cad build / check; Ctrl-C to stop", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def add_parser(sub) -> str:
    p = sub.add_parser(
        "web",
        help="browser viewer for built parts: objects in their filament colours, "
             "plates, sections, measuring, and the check's WARN locations drawn in",
    )
    p.add_argument("part", nargs="?", help="part to open first (any built part can be picked)")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--host", default="127.0.0.1")
    return "web"


def run(args) -> int:
    if args.part and _built(args.part) is None:
        print(f"no built output for '{args.part}' — run ./cad build {args.part}", file=sys.stderr)
        return 1
    return serve(args.host, args.port, args.part)

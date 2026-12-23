"""Flush objects: a second model on the plate that is printed with the purge.

    ./cad flush dragon.3mf --stretch fidget.3mf --with gf_bin_1x1x7:4 --each

Every filament change purges, and the purge normally goes down the chute. An
object with Studio's flush options on is printed with it instead. This takes a
built part, or any Bambu Studio project (so a downloaded multi-colour model
keeps the colours its designer gave it), and

* slices the plate as it is, for what it wastes now, where its last filament
  change is and how big its prime tower really comes out;
* finds room for each flush object around what is on the plate;
* turns the flush options on for those objects only, and gives them the walls
  and infill of the profile they were downloaded with;
* slices again, and prints what was saved beside what it cost.

The input is never changed: the result is out/<name>/<name>_flush.3mf.

The waste is Studio's own: total minus "main" filament from the CLI's
result.json, which is purge plus prime tower. An earlier one-off script summed
the L of every M620.10 line as mm3 and read about 18% low: L is mm of filament,
and each change writes it twice (A0 for the old filament, A1 for the new).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape, unescape

import numpy as np

FLUSH_KEYS = ("flush_into_infill", "flush_into_objects", "flush_into_support")
# What a flush object keeps from the profile it was downloaded with. Without
# them it would take the plate's: a 3-wall dragon made its fidget 3 walls too.
KEEP = ("wall_loops", "sparse_infill_density", "sparse_infill_pattern")
CELL = 0.5     # mm, the grid footprints are drawn on
GAP = 5.0      # mm between a flush object and anything else
EDGE = 3.0     # mm kept clear along the edge of the bed
MODEL = "3D/3dmodel.model"
MODEL_SETTINGS = "Metadata/model_settings.config"
PROJECT_SETTINGS = "Metadata/project_settings.config"


@dataclass
class Want:
    """One flush object asked for."""
    source: str
    count: int = 1
    match_height: bool = False
    filament: str | int | None = None
    settings: dict = field(default_factory=dict)


@dataclass
class Placed:
    name: str
    verts: np.ndarray        # standing on z = 0, min corner at (0, 0)
    faces: np.ndarray
    x: float
    y: float
    slot: int
    settings: dict

    @property
    def size(self) -> np.ndarray:
        return self.verts.max(0)


# ---- reading a 3MF ----------------------------------------------------------

def _matrix(text: str | None) -> np.ndarray:
    """A 3MF transform as 4x4 for row vectors: p' = [x y z 1] @ M."""
    m = np.eye(4)
    if text:
        m[:, :3] = np.array(text.split(), float).reshape(4, 3)
    return m


def _attr(tag: str, key: str) -> str | None:
    m = re.search(rf'(?<![\w:]){re.escape(key)}="([^"]*)"', tag)
    return m.group(1) if m else None


class Model:
    """The build items of a 3MF, with their meshes, wherever Studio put them.

    printcad and most tools write meshes into 3dmodel.model; a project saved by
    Studio keeps them in 3D/Objects/*.model and points at them with p:path.
    """

    def __init__(self, members: dict[str, bytes]):
        self.members = members
        self._objects: dict[str, dict[str, tuple[str, str]]] = {}
        self._meshes: dict[tuple[str, str], tuple[np.ndarray, np.ndarray]] = {}
        xml = members[MODEL].decode("utf-8")
        self.items = re.findall(r"<item\b[^>]*>", xml[xml.rfind("<build"):])

    def objects(self, path: str) -> dict[str, tuple[str, str]]:
        if path not in self._objects:
            xml = self.members[path].decode("utf-8")
            self._objects[path] = {
                _attr(m.group(1), "id"): (m.group(1), m.group(2)) for m in
                re.finditer(r"(<object\b[^>]*>)(.*?)</object>", xml, re.S)}
        return self._objects[path]

    def _mesh(self, path: str, oid: str, body: str):
        if (path, oid) not in self._meshes:
            v = np.array(re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', body), float)
            f = np.array(re.findall(r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"', body), int)
            self._meshes[path, oid] = (v.reshape(-1, 3), f.reshape(-1, 3))
        return self._meshes[path, oid]

    def triangles(self, oid: str, m: np.ndarray, path: str = MODEL) -> list:
        """[(verts, faces), ...] of an object and its components, placed by `m`."""
        _, body = self.objects(path)[oid]
        if "<components" in body:
            out = []
            for c in re.findall(r"<component\b[^>]*>", body):
                sub = (_attr(c, "p:path") or "/" + path).lstrip("/")
                out += self.triangles(_attr(c, "objectid"), _matrix(_attr(c, "transform")) @ m, sub)
            return out
        v, f = self._mesh(path, oid, body)
        return [(v @ m[:3, :3] + m[3, :3], f)] if len(v) else []

    def item(self, i: int) -> list:
        tag = self.items[i]
        return self.triangles(_attr(tag, "objectid"), _matrix(_attr(tag, "transform")))

    def names(self) -> dict[str, str]:
        ms = self.members.get(MODEL_SETTINGS, b"").decode("utf-8")
        out = {oid: unescape(n) for oid, n in re.findall(
            r'<object id="(\d+)">\s*<metadata key="name" value="([^"]*)"', ms)}
        for oid, (tag, _) in self.objects(MODEL).items():
            out.setdefault(oid, _attr(tag, "name") or f"object {oid}")
        return out


def read_members(path: Path) -> dict[str, bytes]:
    try:
        with zipfile.ZipFile(path) as z:
            members = {n: z.read(n) for n in z.namelist()}
    except (OSError, zipfile.BadZipFile) as e:
        raise SystemExit(f"flush: cannot read {path}: {e}")
    if MODEL not in members:
        raise SystemExit(f"flush: {path} has no {MODEL}; is it a 3MF project?")
    return members


def _join(pieces: list) -> tuple[np.ndarray, np.ndarray]:
    vs, fs, n = [], [], 0
    for v, f in pieces:
        vs.append(v)
        fs.append(f + n)
        n += len(v)
    return np.vstack(vs), np.vstack(fs)


def load_source(path: Path) -> tuple[np.ndarray, np.ndarray, dict]:
    """A flush object's mesh, standing on z = 0 at the origin, and its KEEP values."""
    import trimesh

    keep: dict = {}
    if path.suffix.lower() == ".3mf":
        model = Model(read_members(path))
        if len(model.items) != 1:
            names = model.names()
            raise SystemExit(
                f"flush: {path.name} holds {len(model.items)} objects ("
                + ", ".join(names.get(_attr(t, "objectid"), "?") for t in model.items)
                + "); save the one you want on its own from Studio")
        odd = set(re.findall(r'<part\b[^>]*subtype="([^"]+)"',
                             model.members.get(MODEL_SETTINGS, b"").decode("utf-8"))) - {"normal_part"}
        if odd:
            raise SystemExit(f"flush: {path.name} has {', '.join(sorted(odd))} parts, which would "
                             "be printed as solids; use an object without them")
        v, f = _join(model.item(0))
        cfg = json.loads(model.members.get(PROJECT_SETTINGS, b"{}"))
        keep = {k: cfg[k] for k in KEEP if isinstance(cfg.get(k), str)}
    else:
        mesh = trimesh.load(str(path), force="mesh")
        v, f = np.asarray(mesh.vertices, float), np.asarray(mesh.faces, int)
    if not len(f):
        raise SystemExit(f"flush: {path.name} has no mesh")
    if not trimesh.Trimesh(v, f).is_watertight:
        print(f"  [warn] {path.name} is not watertight; look at it in Studio before printing")
    return v - v.min(0), f, keep


# ---- finding room -----------------------------------------------------------

class Bed:
    """What is taken on one plate, on a CELL grid in plate coordinates."""

    def __init__(self, bed_x: float, bed_y: float, exclude=()):
        self.x, self.y = bed_x, bed_y
        self.taken = np.zeros((math.ceil(bed_y / CELL), math.ceil(bed_x / CELL)), bool)
        if len(exclude) >= 3:
            self._polygons([np.asarray(exclude, float)])

    def copy(self) -> "Bed":
        b = Bed(self.x, self.y)
        b.taken = self.taken.copy()
        return b

    def _polygons(self, polys) -> None:
        from PIL import Image, ImageDraw

        im = Image.fromarray(self.taken.astype(np.uint8) * 255)
        draw = ImageDraw.Draw(im)
        for p in polys:
            draw.polygon([tuple(q) for q in np.floor(p / CELL)], fill=255, outline=255)
        self.taken = np.asarray(im) > 0

    def add_mesh(self, v: np.ndarray, f: np.ndarray) -> None:
        """Draw a mesh's shadow, so the hollow of a curved part stays free."""
        tri = v[f][:, :, :2]
        big = (np.ptp(tri, axis=1) > CELL).any(axis=1)
        pts = np.floor(tri[~big].reshape(-1, 2) / CELL).astype(int)
        h, w = self.taken.shape
        ok = (pts[:, 0] >= 0) & (pts[:, 0] < w) & (pts[:, 1] >= 0) & (pts[:, 1] < h)
        self.taken[pts[ok, 1], pts[ok, 0]] = True
        self._polygons(tri[big])

    def add_rect(self, x: float, y: float, w: float, d: float) -> None:
        self._polygons([np.array([[x, y], [x + w, y], [x + w, y + d], [x, y + d]])])

    def find(self, w: float, d: float, corner: tuple[int, int]) -> tuple[float, float] | None:
        """A free spot for a w x d box, GAP from anything: the one nearest `corner`."""
        from scipy.ndimage import distance_transform_edt

        blocked = (distance_transform_edt(~self.taken) * CELL < GAP + CELL
                   if self.taken.any() else np.zeros_like(self.taken))
        e = math.ceil(EDGE / CELL)
        blocked[:e], blocked[-e:], blocked[:, :e], blocked[:, -e:] = True, True, True, True
        total = np.pad(blocked.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        nx, ny = math.ceil(w / CELL) + 1, math.ceil(d / CELL) + 1
        if nx >= total.shape[1] or ny >= total.shape[0]:
            return None
        free = (total[ny:, nx:] - total[:-ny, nx:] - total[ny:, :-nx] + total[:-ny, :-nx]) == 0
        ys, xs = np.nonzero(free)
        if not len(xs):
            return None
        dx = xs if corner[0] == 0 else free.shape[1] - 1 - xs
        dy = ys if corner[1] == 0 else free.shape[0] - 1 - ys
        i = np.lexsort((dx + dy, np.maximum(dx, dy)))[0]
        return float(xs[i] * CELL), float(ys[i] * CELL)


CORNERS = ((1, 1), (0, 1), (1, 0), (0, 0))


def pack(bed: Bed, sizes: list[tuple[float, float]]) -> list[tuple[float, float, bool] | None]:
    """(x, y, turned) for each box in order, or None where there is no room.

    Each of the bed's corners is tried as the one to fill from, and the first
    that fits the most boxes wins.
    """
    best: list = []
    for corner in CORNERS:
        b, got = bed.copy(), []
        for w, d in sizes:
            spot = None
            for turned, (ww, dd) in enumerate(((w, d), (d, w))):
                at = b.find(ww, dd, corner)
                if at:
                    spot = (*at, bool(turned))
                    b.add_rect(*at, ww, dd)
                    break
            got.append(spot)
        if not best or sum(map(bool, got)) > sum(map(bool, best)):
            best = got
    return best


# ---- what a slice says ------------------------------------------------------

def tower_box(gcode: str) -> tuple[float, float, float, float] | None:
    """x0, y0, x1, y1 of the prime tower as extruded, brim and all.

    Measured, because its depth follows the purge and its walls the printer: a
    P2S tower set to 35 wide came out about 27 square.
    """
    on, x, y, box = False, None, None, None
    for line in gcode.splitlines():
        if line.startswith("; FEATURE:"):
            on = line.endswith("Prime tower")
            continue
        m = re.match(r"G[0123] (.*)", line)
        if not m:
            continue
        words = dict(re.findall(r"([XYE])(-?[\d.]+)", m.group(1).split(";")[0]))
        nx, ny = float(words.get("X", x or 0)), float(words.get("Y", y or 0))
        if on and float(words.get("E", 0)) > 0 and ("X" in words or "Y" in words) and x is not None:
            xs, ys = (x, nx), (y, ny)
            if box is None:
                box = [min(xs), min(ys), max(xs), max(ys)]
            else:
                box = [min(box[0], *xs), min(box[1], *ys), max(box[2], *xs), max(box[3], *ys)]
        if "X" in words or "Y" in words:
            x, y = nx, ny
    return tuple(box) if box else None


def slice_summary(threemf: Path, plate: int, cache: Path | None = None) -> dict:
    """Slice with the Studio CLI: waste, filament, time, changes, objects, tower."""
    import colours
    import version

    key = f"{version.content_hash(threemf)}:{plate}"
    known = json.loads(cache.read_text()) if cache and cache.exists() else {}
    if key in known:
        return known[key]
    result, gcodes = colours.slice_gcode(threemf)
    if result.get("return_code") != 0:
        raise SystemExit(f"flush: Studio could not slice {threemf.name}: {result.get('error_string')}")
    info = next((p for p in result.get("sliced_plates") or [] if p.get("id") == plate), None)
    if info is None or plate not in gcodes:
        raise SystemExit(f"flush: {threemf.name} has no plate {plate}")
    text = colours.gcode_summary(gcodes[plate])
    total = sum(f["total_used_g"] for f in info["filaments"])
    main = sum(f["main_used_g"] for f in info["filaments"])
    out = {"wasted": round(total - main, 1), "total": round(total, 1), "time": text["time"],
           "changes": sorted(z for z, _ in text["switches"]),
           "slots": {str(f["id"]): round(f["main_used_g"], 2) for f in info["filaments"]},
           "objects": [o["name"] for o in info.get("objects") or []],
           "tower": tower_box(gcodes[plate])}
    if cache:
        known[key] = out
        cache.write_text(json.dumps(known, indent=1))
    return out


# ---- writing ----------------------------------------------------------------

def _fmt(m: np.ndarray) -> str:
    return " ".join(f"{v:.9g}" for v in m[:, :3].reshape(-1))


def write(members: dict[str, bytes], placed: list[Placed], out: Path, plate: int,
          origin: tuple[float, float], shift: dict[int, tuple[float, float]] | None = None,
          tower: tuple[float, float] | None = None) -> None:
    """The project with the flush objects added, as a new file."""
    import uuid

    members = dict(members)
    xml = members[MODEL].decode("utf-8")
    ms = members[MODEL_SETTINGS].decode("utf-8")
    uid = (lambda: f' p:UUID="{uuid.uuid4()}"') if "xmlns:p=" in xml else (lambda: "")

    if shift:                                   # objects moved aside (--move)
        head, build = xml[:xml.rfind("<build")], xml[xml.rfind("<build"):]
        n = -1

        def moved(m: re.Match) -> str:
            nonlocal n
            n += 1
            if n not in shift:
                return m.group(0)
            t = _matrix(_attr(m.group(0), "transform"))
            t[3, :2] += shift[n]
            if _attr(m.group(0), "transform") is None:
                return m.group(0).replace("<item", f'<item transform="{_fmt(t)}"', 1)
            return re.sub(r'transform="[^"]*"', f'transform="{_fmt(t)}"', m.group(0))

        xml = head + re.sub(r"<item\b[^>]*>", moved, build)

    top = max([int(i) for n, d in members.items() if n.endswith(".model")
               for i in re.findall(rb'<object\b[^>]*?\bid="(\d+)"', d)] or [0])
    ident = max([int(i) for i in re.findall(r'key="identify_id" value="(\d+)"', ms)] or [0])
    objects, items, configs, instances, assembled = [], [], [], [], []
    for p in placed:
        mid, oid, top, ident = top + 1, top + 2, top + 2, ident + 1
        vs = "".join(f'<vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>' for x, y, z in p.verts)
        ts = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in p.faces)
        t = np.eye(4)
        t[3, :2] = origin[0] + p.x, origin[1] + p.y
        name = escape(p.name, {'"': "&quot;"})
        objects.append(
            f'<object id="{mid}"{uid()} type="model"><mesh><vertices>{vs}</vertices>'
            f"<triangles>{ts}</triangles></mesh></object>\n"
            f'<object id="{oid}"{uid()} type="model"><components><component objectid="{mid}"{uid()}'
            ' transform="1 0 0 0 1 0 0 0 1 0 0 0"/></components></object>\n')
        items.append(f'<item objectid="{oid}"{uid()} transform="{_fmt(t)}" printable="1"/>\n')
        keys = {**dict.fromkeys(FLUSH_KEYS, "1"), **p.settings}
        configs.append(
            f'  <object id="{oid}">\n    <metadata key="name" value="{name}"/>\n'
            f'    <metadata key="extruder" value="{p.slot}"/>\n'
            + "".join(f'    <metadata key="{k}" value="{escape(str(v))}"/>\n' for k, v in keys.items())
            + f'    <part id="{mid}" subtype="normal_part">\n'
            f'      <metadata key="name" value="{name}"/>\n'
            '      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>\n'
            f'      <metadata key="extruder" value="{p.slot}"/>\n    </part>\n  </object>\n')
        instances.append(
            f'    <model_instance>\n      <metadata key="object_id" value="{oid}"/>\n'
            '      <metadata key="instance_id" value="0"/>\n'
            f'      <metadata key="identify_id" value="{ident}"/>\n    </model_instance>\n')
        assembled.append(f'   <assemble_item object_id="{oid}" instance_id="0" '
                         f'transform="{_fmt(t)}" offset="0 0 0" />\n')
    xml = xml.replace("</resources>", "".join(objects) + "</resources>", 1)
    xml = xml.replace("</build>", "".join(items) + "</build>", 1)

    first = ms.index("<plate>")
    ms = ms[:first].rstrip(" ") + "".join(configs) + "  " + ms[first:]
    at = re.search(rf'<plate>(?:(?!</plate>).)*?key="plater_id" value="{plate}".*?(?=[ ]*</plate>)', ms, re.S)
    ms = ms[:at.end()] + "".join(instances) + ms[at.end():]
    ms = re.sub(r"[ ]*</assemble>", lambda m: "".join(assembled) + m.group(0), ms, count=1)

    if tower:
        cfg = json.loads(members[PROJECT_SETTINGS])
        for k, v in zip(("wipe_tower_x", "wipe_tower_y"), tower):
            cfg[k][plate - 1] = f"{v:g}"
        members[PROJECT_SETTINGS] = json.dumps(cfg, indent=4).encode("utf-8")
    members[MODEL] = xml.encode("utf-8")
    members[MODEL_SETTINGS] = ms.encode("utf-8")
    # A slice of the plate as it was says nothing true about this one.
    for n in [n for n in members if n == "Metadata/slice_info.config"
              or re.fullmatch(r"Metadata/plate_\d+\.(gcode|gcode\.md5|json)", n)]:
        members.pop(n)
    tmp = out.with_suffix(".3mf.tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in members.items():
            z.writestr(n, d)
    tmp.replace(out)


# ---- the command ------------------------------------------------------------

def parse_wants(block, where: str) -> list[Want]:
    """print.json's flush_objects."""
    if not isinstance(block, list) or not block:
        raise SystemExit(f"{where}: flush_objects must be a list of objects")
    known = set(Want.__dataclass_fields__)
    out = []
    for e in block:
        if not isinstance(e, dict) or "source" not in e or set(e) - known:
            raise SystemExit(f"{where}: a flush object is {{'source': ...}} plus any of "
                             f"{sorted(known - {'source'})}, got {e!r}")
        w = Want(**e)
        if not isinstance(w.count, int) or w.count < 1:
            raise SystemExit(f"{where}: count for {w.source!r} must be a whole number from 1")
        out.append(w)
    return out


def _cli_want(text: str, stretch: bool) -> Want:
    m = re.fullmatch(r"(.+?)(?::(\d+))?", text)
    if m.group(2) == "0":
        raise SystemExit(f"flush: {text}: the count must be 1 or more")
    return Want(m.group(1), int(m.group(2) or 1), stretch)


def _source_path(text: str, folder: Path) -> Path:
    """A file (relative to print.json's folder, or to here), or a part's build."""
    import build

    p = Path(text).expanduser()
    p = p if p.is_absolute() else folder / p
    if p.is_file():
        return p.resolve()
    if re.fullmatch(r"[\w-]+", text) and (build.PARTS / text).is_dir():
        return build.built(text) or build.build(text)
    raise SystemExit(f"flush: {text!r} is neither a file nor a part")


def _slot(want: Want, cfg: dict, plan, summary: dict) -> int:
    """The filament a flush object is drawn in: by default the plate's main one.

    It must be one the plate already prints, or it would add changes of its own.
    """
    used = {int(s): g for s, g in summary["slots"].items()}
    if want.filament is None:
        return max(used, key=used.get)
    if isinstance(want.filament, str) and not want.filament.isdigit():
        slot = plan.slot(want.filament, "flush_objects") if plan else None
        if slot is None:
            raise SystemExit("flush_objects: name a filament by its slot number here")
    else:
        slot = int(want.filament)
    if slot not in used:
        raise SystemExit(f"flush_objects: filament {want.filament} is not printed on this plate "
                         f"(slots {sorted(used)} are), so it would add filament changes")
    return slot


def _layout(model: Model, on_plate: list[int], origin, bed: Bed, sizes, tower, move: bool):
    """Where everything goes: (spots, item shifts, tower's new corner)."""
    meshes = [_join(model.item(i)) for i in on_plate]
    meshes = [(v - [*origin, 0], f) for v, f in meshes]

    def attempt(dx, dy):
        b = bed.copy()
        for v, f in meshes:
            b.add_mesh(v + [dx, dy, 0], f)
        corner = None
        if tower:
            w, d = tower[2] - tower[0], tower[3] - tower[1]
            if dx or dy:
                spot = pack(b, [(w, d)])[0]
                # a tower is not turned: its width is a setting, its depth is not
                if spot is None or spot[2]:
                    return None
                corner = spot[:2]
                b.add_rect(*corner, w, d)
            else:
                b.add_rect(tower[0], tower[1], w, d)
        return pack(b, sizes), corner

    spots, _ = attempt(0, 0)
    shift, corner = {}, None
    if move and not all(spots):
        lo = np.min([v.min(0) for v, _ in meshes], 0)
        hi = np.max([v.max(0) for v, _ in meshes], 0)
        for dx, dy in ((EDGE - lo[0], 0), (bed.x - EDGE - hi[0], 0),
                       (0, EDGE - lo[1]), (0, bed.y - EDGE - hi[1])):
            got = attempt(dx, dy)
            if got and sum(map(bool, got[0])) > sum(map(bool, spots)):
                spots, corner = got
                shift = {i: (dx, dy) for i in on_plate}
    return spots, shift, corner


def table(rows: list[tuple[str, dict]]) -> str:
    width = max(len(r[0]) for r in rows)
    out = [f"  {'':<{width}}  {'wasted':>8}  {'all filament':>12}  time"]
    for label, s in rows:
        out.append(f"  {label:<{width}}  {s['wasted']:>6.1f} g  {s['total']:>10.1f} g  {s['time']}")
    return "\n".join(out)


def _overlaps(box, p: Placed) -> bool:
    w, d, _ = p.size
    return box[0] < p.x + w and p.x < box[2] and box[1] < p.y + d and p.y < box[3]


def flush(target: str, wants: list[Want] | None = None, plate: int = 1,
          move: bool = False, each: bool = False) -> Path:
    import build
    import colours
    import print_profile

    plan, folder = None, Path.cwd()
    if target.lower().endswith(".3mf"):
        src = Path(target).expanduser()
        name = src.stem
        if not src.is_file():
            raise SystemExit(f"flush: no file {src}")
    else:
        name, d = target, build.part_dir(target)
        src = build.built(name, (".3mf",)) or build.build(name)
        plan = colours.load(d, [o["name"] for o in build.config_of(name).get("objects") or []] or [name])
        if not wants:
            pj = d / "print.json"
            block = json.loads(pj.read_text()).get("flush_objects") if pj.exists() else None
            if block:
                wants, folder = parse_wants(block, str(pj)), d
    if not wants:
        raise SystemExit("flush: nothing to add. Give --with FILE or --stretch FILE, "
                         "or flush_objects in the part's print.json")
    if print_profile.studio_root() is None:
        raise SystemExit("flush: needs Bambu Studio, to slice the plate (./cad doctor)")

    members = read_members(src)
    if MODEL_SETTINGS not in members or PROJECT_SETTINGS not in members:
        raise SystemExit(f"flush: {src.name} is not a Bambu Studio project with its colours set; "
                         "open it in Studio, set them, and save the project")
    cfg = json.loads(members[PROJECT_SETTINGS])
    sources = [load_source(_source_path(w.source, folder)) for w in wants]

    outdir = build.OUT / name
    outdir.mkdir(parents=True, exist_ok=True)
    cache = outdir / "flush_slices.json"
    print(f"flush {src.name}: slicing the plate as it is", flush=True)
    before = slice_summary(src, plate, cache)
    changes = before["changes"]
    if not changes:
        raise SystemExit(f"flush: plate {plate} never changes filament, so there is no purge to use")
    print(f"  {len(changes)} filament changes, the last at {changes[-1]:g} mm; "
          f"{before['wasted']:g} g wasted (purge and prime tower)")

    # ---- what to add
    units: list[Placed] = []
    for w, (v, f, keep) in zip(wants, sources):
        label = Path(w.source).stem
        v = v.copy()
        if w.match_height:
            k = changes[-1] / v[:, 2].max()
            v[:, 2] *= k
            print(f"  {label}: height x{k:.2f} to {changes[-1]:g} mm, the last filament change")
        above = sum(z > v[:, 2].max() + 0.01 for z in changes)
        if above:
            print(f"  {label}: {v[:, 2].max():.1f} mm tall, so it misses the {above} of "
                  f"{len(changes)} changes above it")
        settings = {**{k: x for k, x in keep.items() if cfg.get(k) != x}, **w.settings}
        unknown = [k for k in settings if k not in cfg]
        if unknown:
            raise SystemExit(f"flush: {label} sets {unknown}, not in this project's profile")
        slot = _slot(w, cfg, plan, before)
        for i in range(w.count):
            units.append(Placed(f"{label}{f' {i + 1}' if w.count > 1 else ''} (flush)",
                                v, f, 0, 0, slot, settings))

    # ---- where it goes
    model = Model(members)
    area = np.array([p.split("x") for p in cfg["printable_area"]], float)
    bed_x, bed_y = area.max(0)
    exclude = [tuple(map(float, p.split("x"))) for p in cfg.get("bed_exclude_area") or [] if "x" in p]
    n_plates = members[MODEL_SETTINGS].count(b"<plate>")
    origin = colours.plate_origin(plate, n_plates, bed_x, bed_y)
    on_plate = []
    for i in range(len(model.items)):
        pieces = model.item(i)
        if not pieces:
            continue
        lo = np.min([v.min(0) for v, _ in pieces], 0)
        hi = np.max([v.max(0) for v, _ in pieces], 0)
        cx, cy = (lo[0] + hi[0]) / 2 - origin[0], (lo[1] + hi[1]) / 2 - origin[1]
        if 0 <= cx <= bed_x and 0 <= cy <= bed_y:
            on_plate.append(i)
    spots, shift, corner = _layout(model, on_plate, origin, Bed(bed_x, bed_y, exclude),
                                   [tuple(u.size[:2]) for u in units], before["tower"], move)
    placed = []
    for u, spot in zip(units, spots):
        if spot is None:
            print(f"  no room for {u.name} ({u.size[0]:.0f} x {u.size[1]:.0f} mm)")
            continue
        u.x, u.y = spot[:2]
        if spot[2]:                                    # a quarter turn, back onto the origin
            v = np.column_stack([u.verts[:, 1].max() - u.verts[:, 1], u.verts[:, 0], u.verts[:, 2]])
            u.verts = v
        placed.append(u)
        print(f"  {u.name}: at ({u.x:.0f}, {u.y:.0f}), {u.size[0]:.0f} x {u.size[1]:.0f} x "
              f"{u.size[2]:.0f} mm, filament {u.slot}"
              + (f", {', '.join(f'{k} {v}' for k, v in u.settings.items())}" if u.settings else ""))
    if not placed:
        raise SystemExit("flush: nothing fits. "
                         + ("" if move else "Try --move, which slides the plate's objects to one side, or ")
                         + "rearrange the plate in Studio, save it, and run this on the saved file")
    tower = None
    if shift:
        print("  moved the plate's own objects aside to make room")
        if corner:
            was = [float(cfg[k][plate - 1]) for k in ("wipe_tower_x", "wipe_tower_y")]
            tower = tuple(was[i] + corner[i] - before["tower"][i] for i in (0, 1))

    # ---- write it, and prove it
    rows, ok = [("as it was", before)], True
    out = outdir / f"{name}_flush.3mf"
    for n in range(1 if each else len(placed), len(placed) + 1):
        dest = out if n == len(placed) else outdir / f"{name}_flush_{n}of{len(placed)}.3mf"
        write(members, placed[:n], dest, plate, origin, shift, tower)
        print(f"  slicing with {n} of {len(placed)} flush objects", flush=True)
        after = slice_summary(dest, plate, cache)
        missing = [p.name for p in placed[:n] if p.name not in after["objects"]]
        if missing:
            raise SystemExit(f"flush: Studio did not slice {', '.join(missing)}")
        if after["tower"] and any(_overlaps(after["tower"], p) for p in placed[:n]):
            ok = False
            print(f"  [warn] {dest.name}: the prime tower grew into a flush object; move one in Studio")
        label = placed[n - 1].name.removesuffix(" (flush)")
        rows.append(((f"+ {label}" if each else f"with {n} flush object{'s' * (n > 1)}"), after))
    print("\n" + table(rows) + "\n")
    after = rows[-1][1]
    saved, extra = before["wasted"] - after["wasted"], after["total"] - before["total"]
    if saved <= 0:
        ok = False
        print("  [warn] this saves nothing")
    else:
        print(f"  {saved:.0f} g less waste; {abs(extra):.0f} g {'more' if extra > 0 else 'less'} filament in all")
    print(f"  wrote {out}" + ("" if ok else "  (read the warning above)"))
    return out


def run(args) -> int:
    wants = [_cli_want(t, s) for t, s in args.objects or []]
    flush(args.target, wants or None, args.plate, args.move, args.each)
    return 0


class _Add(argparse.Action):
    """--with and --stretch into one list, keeping the order they were given in."""

    def __call__(self, parser, ns, value, option=None):
        ns.objects = (ns.objects or []) + [(value, option == "--stretch")]


def add_parser(sub) -> str:
    p = sub.add_parser("flush", help="add flush objects to a multi-colour plate, and slice to see "
                                     "what they save and cost")
    p.add_argument("target", help="a part, or a Bambu Studio project (.3mf)")
    p.add_argument("--with", dest="objects", action=_Add, metavar="FILE[:N]",
                   help="a 3MF, STL or part to print with the purge, N of them; may be repeated")
    p.add_argument("--stretch", dest="objects", action=_Add, metavar="FILE[:N]",
                   help="the same, its height scaled to the plate's last filament change")
    p.add_argument("--plate", type=int, default=1, help="which plate (default 1)")
    p.add_argument("--move", action="store_true",
                   help="let the plate's own objects and prime tower move if there is no room")
    p.add_argument("--each", action="store_true",
                   help="write and slice a file for each object added, to choose between")
    return "flush"

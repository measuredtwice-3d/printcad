"""Print files to upload to MakerWorld, for the P2S and the P1S.

    ./cad makerworld santa_egg_strong
    ./cad makerworld santa_egg_strong --printer P1S --filament "SUNLU Silk PLA+"

Writes out/<part>/<part>_makerworld_<printer>.3mf and slices each one to prove
it. Uploading is left to the user.

The part's own 3MF is not fit to upload, for three reasons found on the dragon
egg (2026-12-28):

* **Preset names.** printcad adds " - printcad" so that Studio uses the file's
  values (print_profile, point 4). MakerWorld refuses a file with a custom
  filament or printer preset. So these files carry Bambu's own names, with
  every changed key listed in ``different_settings_to_system``, which is how
  Studio itself saves an edited stock preset and what makes it keep the values.
* **The hotend.** A part is built for the hotend on the user's printer. These
  are for everyone, so they are for the Standard one the printers ship with.
* **The bed.** The P1 and X1 beds have an 18 x 28 mm corner, front left, where
  nothing may print. A layout that covers it is turned a quarter turn.

A P1S file is resolved from Bambu's own P1S presets, not the P2S's with the
name changed: the process of the same layer height, and the same filament's
preset for that printer. The part's own print.json is laid over both.
"""

from __future__ import annotations

import json
import os
import re
import zipfile
from pathlib import Path

NAME = "makerworld"
PRINTERS = ("P2S", "P1S")
SETTINGS = "Metadata/project_settings.config"
MODEL = "3D/3dmodel.model"
# How far Studio's prime tower prints outside its own x/y: a 3 mm brim and the
# ribs at its corners. 5.2 mm measured on colour_knobs, sliced for the P1S.
TOWER_REACH = 8.0


def add_parser(sub) -> str:
    p = sub.add_parser(NAME, help="write print files MakerWorld accepts, for the P2S and P1S")
    p.add_argument("part")
    p.add_argument("--printer", choices=PRINTERS, action="append",
                   help="only this printer (repeatable); default: all of them")
    p.add_argument("--filament", metavar="NAME",
                   help="print in this filament instead of print.json's; needs one --printer")
    p.add_argument("--no-build", action="store_true",
                   help="use the 3MF already in out/ instead of rebuilding it first")
    return NAME


def run(args) -> int:
    import build
    import print_profile

    models = args.printer or list(PRINTERS)
    if args.filament and len(models) != 1:
        raise SystemExit("--filament is one printer's preset: name one --printer with it")
    src = build.output(args.part)
    if not args.no_build:
        src = build.build(args.part)
    if not src.exists():
        raise SystemExit(f"no build output at {src}; run without --no-build")
    had = os.environ.get("PRINTCAD_NOZZLE_VOLUME")
    os.environ["PRINTCAD_NOZZLE_VOLUME"] = "standard"
    ok = True
    try:
        for m in models:
            try:
                ok &= make(args.part, src, m, args.filament)
            except print_profile.ProfileUnavailable as e:
                print(f"  FAIL  {m}: {e}")
                ok = False
    finally:
        if had is None:
            del os.environ["PRINTCAD_NOZZLE_VOLUME"]
        else:
            os.environ["PRINTCAD_NOZZLE_VOLUME"] = had
    return 0 if ok else 1


def stock_named(settings: dict, base: dict, overrides: dict) -> dict:
    """`settings` under Bambu's own preset names, its changes from `base` declared.

    ``base`` is the untouched profile (print_profile.base_profile), so what
    differs from it is exactly what the part changed.
    """
    import print_profile as pp

    s = {k: v for k, v in settings.items()
         if k not in ("inherits", "is_custom_defined") and not k.startswith("_printcad")}
    bare = lambda n: n[: -len(pp.PRESET_SUFFIX)] if n.endswith(pp.PRESET_SUFFIX) else n  # noqa: E731
    s["print_settings_id"] = bare(s["print_settings_id"])
    ids = s["filament_settings_id"] = [bare(n) for n in s["filament_settings_id"]]

    presets = [pp.filament_preset(n) for n in ids]
    per_filament = set().union(*presets) - pp.PRESET_META
    process = (set(pp.process_preset(s["print_settings_id"])) | set(overrides)) \
        - pp.PRESET_META - per_filament
    changed = [";".join(sorted(k for k in process if k in s and s[k] != base.get(k)))]
    for i, preset in enumerate(presets):
        at = lambda c, k: c[k][i] if isinstance(c.get(k), list) and i < len(c[k]) else c.get(k)  # noqa: E731
        changed.append(";".join(sorted(k for k in set(preset) - pp.PRESET_META
                                       if k in s and at(s, k) != at(base, k))))
    s["different_settings_to_system"] = changed + [""]
    s["inherits_group"] = [""] * len(s["different_settings_to_system"])
    return s


def _corner(cfg: dict) -> tuple[float, float] | None:
    """(x, y) of the far corner of the bed's no-print area, or None."""
    pts = [p.split("x") for p in cfg.get("bed_exclude_area") or [] if "x" in p]
    if not pts:
        return None
    x, y = max(float(p[0]) for p in pts), max(float(p[1]) for p in pts)
    return (x, y) if x and y else None


def _turn(xml: str, plates: dict[str, tuple[float, float]]) -> str:
    """Every build item turned 90 degrees about its own plate's centre."""
    def one(m: re.Match) -> str:
        item = m.group(0)
        cx, cy = plates[re.search(r'objectid="(\d+)"', item).group(1)]
        t = re.search(r'transform="([^"]+)"', item)
        v = [float(q) for q in t.group(1).split()] if t else [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0]
        for r in (0, 3, 6):
            v[r], v[r + 1] = -v[r + 1], v[r]
        v[9], v[10] = cx - (v[10] - cy), cy + (v[9] - cx)
        new = 'transform="' + " ".join(f"{q:.6f}" for q in v) + '"'
        return item.replace(t.group(0), new) if t else item.replace("<item", "<item " + new, 1)

    return re.sub(r"<item\b[^>]*>", one, xml)


def _boxes(members: dict, n_plates: int) -> tuple[dict, dict]:
    """({object id: (x0, y0, x1, y1) on its own plate}, {object id: plate centre})."""
    import colours
    import flush

    model, boxes, centres = flush.Model(members), {}, {}
    for item in model.items:
        oid = flush._attr(item, "objectid")
        tris = model.triangles(oid, flush._matrix(flush._attr(item, "transform")))
        lo = [min(float(v[:, a].min()) for v, _ in tris) for a in (0, 1)]
        hi = [max(float(v[:, a].max()) for v, _ in tris) for a in (0, 1)]
        mid = [(a + b) / 2 for a, b in zip(lo, hi)]
        ox, oy = min((colours.plate_origin(p, n_plates, 256, 256) for p in range(1, n_plates + 1)),
                     key=lambda o: abs(o[0] + 128 - mid[0]) + abs(o[1] + 128 - mid[1]))
        boxes[oid] = (lo[0] - ox, lo[1] - oy, hi[0] - ox, hi[1] - oy)
        centres[oid] = (ox + 128, oy + 128)
    return boxes, centres


def clear_corner(members: dict, cfg: dict, n_plates: int, tower: bool) -> str | None:
    """Move the plate off the bed's no-print corner, in place. Says what it did."""
    corner = _corner(cfg)
    if corner is None:
        return None
    over = lambda b: b[0] < corner[0] and b[1] < corner[1]  # noqa: E731
    note = None
    boxes, centres = _boxes(members, n_plates)
    if any(map(over, boxes.values())):
        if tower:
            raise SystemExit("  the layout covers the printer's no-print corner "
                             f"({corner[0]:g} x {corner[1]:g} mm, front left) and has a prime "
                             "tower placed for it, so it can't simply be turned; move the "
                             "objects in the part's own layout")
        members[MODEL] = _turn(members[MODEL].decode(), centres).encode()
        boxes, _ = _boxes(members, n_plates)
        if any(map(over, boxes.values())):
            raise SystemExit("  the layout covers the printer's no-print corner "
                             f"({corner[0]:g} x {corner[1]:g} mm, front left) whichever way "
                             "it is turned")
        note = "turned 90 degrees to clear the no-print corner"
    if tower:
        xs, ys = list(cfg["wipe_tower_x"]), list(cfg["wipe_tower_y"])
        for i, (x, y) in enumerate(zip(xs, ys)):
            if float(x) - TOWER_REACH < corner[0] and float(y) - TOWER_REACH < corner[1]:
                ys[i] = f"{corner[1] + TOWER_REACH:g}"
                note = "prime tower moved back to clear the no-print corner"
        cfg["wipe_tower_y"] = ys
    return note


def _prints_in(gcode: str, corner: tuple[float, float]) -> bool:
    """Does the print itself (not the purge line before it) lay plastic in the corner?"""
    x = y = 0.0
    printing = False
    for line in gcode.splitlines():
        if line.startswith("; Z_HEIGHT:"):
            printing = True
        elif printing and line[:3] in ("G1 ", "G2 ", "G3 "):
            d = dict(re.findall(r"([XYE])(-?[\d.]+)", line.split(";")[0]))
            x, y = float(d.get("X", x)), float(d.get("Y", y))
            if ("X" in d or "Y" in d) and float(d.get("E", 0)) > 0 \
                    and x < corner[0] and y < corner[1]:
                return True
    return False


def make(name: str, src: Path, model: str, filament: str | None = None) -> bool:
    """Write and slice one printer's file. True if Studio sliced it as planned."""
    import build
    import colours

    got = build.part_settings(name, model=model, filament=filament)
    with zipfile.ZipFile(src) as z:
        members = {n: z.read(n) for n in z.namelist() if n != "Metadata/printcad.json"}
    if SETTINGS not in members:
        raise SystemExit(f"{src} carries no print settings; build it with Bambu Studio installed")
    cfg = stock_named(got.settings, got.base, got.overrides)
    built = json.loads(members[SETTINGS])
    for k in ("wipe_tower_x", "wipe_tower_y"):    # placed for this layout by the build
        if k in built:
            cfg[k] = built[k]
    n_plates = got.plan.n_plates if got.plan else 1
    tower = bool(got.plan and colours.mixes(got.plan))
    note = clear_corner(members, cfg, n_plates, tower)
    members[SETTINGS] = json.dumps(cfg, indent=4).encode()

    dst = src.with_name(f"{name}_makerworld_{model}.3mf")
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        for n, data in members.items():
            z.writestr(n, data)

    print(f"{model}: {cfg['print_settings_id']} | {', '.join(dict.fromkeys(cfg['filament_settings_id']))}"
          + (f" | {note}" if note else ""))
    print(f"  changed from Bambu's process: {cfg['different_settings_to_system'][0] or 'nothing'}")
    result, plates = colours.slice_gcode(dst)
    problems = []
    if result.get("return_code") != 0 or not plates:
        problems = [f"Studio could not slice it: {result.get('error_string')}"]
    else:
        summary = {p: colours.gcode_summary(g) for p, g in plates.items()}
        if got.plan:
            problems = colours.compare(got.plan, cfg, summary)
        corner = _corner(cfg)
        problems += [f"plate {p} prints in the no-print corner"
                     for p, g in plates.items() if corner and _prints_in(g, corner)]
        for p, s in sorted(summary.items()):
            print(f"  plate {p}: {s['time']}, {s['grams']:g} g")
    for q in problems:
        print(f"  FAIL  {q}")
    print(f"  {'NOT fit to upload' if problems else 'wrote'} {dst}")
    return not problems

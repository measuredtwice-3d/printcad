"""Height ranges: different settings over part of an object's height.

    "height_ranges": {"egg_bottom": [{"from": 62, "to": 92, "set": {"wall_loops": "6"}}]}

in print.json. Studio shows each as a Height Range Modifier on the object, and
its CLI and MakerWorld's slicer both honour it. Heights are in the part's own
model frame, like a colour split's ``above``. santa_egg_strong is the first
user: its petals are thin and stand on one layer line, so that band prints
solid and the rest of the shell keeps its infill.

Studio's file is Metadata/layer_config_ranges.xml. Its ``object id`` is not the
3MF's object id but the object's place on the plate list, counted from 1 in
build-item order (tests/test_heights.py slices one to prove it).
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

MEMBER = "Metadata/layer_config_ranges.xml"


def parse(block, where: str) -> dict[str, list[tuple[float, float, dict]]]:
    """print.json's height_ranges as {object: [(from, to, settings), ...]}, sorted."""
    if not isinstance(block, dict):
        raise SystemExit(f"{where}: height_ranges must be an object of "
                         '{"<object>": [{"from": mm, "to": mm, "set": {...}}]}')
    out = {}
    for name, ranges in block.items():
        rows = []
        for r in ranges if isinstance(ranges, list) else [ranges]:
            try:
                lo, hi, vals = float(r["from"]), float(r["to"]), dict(r["set"])
            except (KeyError, TypeError, ValueError):
                raise SystemExit(f"{where}: height_ranges on {name!r} needs numbers 'from' and "
                                 f"'to' and an object 'set', not {r!r}") from None
            if not lo < hi or not vals:
                raise SystemExit(f"{where}: height_ranges on {name!r}: {lo:g} to {hi:g} mm "
                                 "is empty or sets nothing")
            rows.append((lo, hi, {k: str(v[0] if isinstance(v, list) else v)
                                  for k, v in vals.items()}))
        rows.sort(key=lambda r: r[0])
        for a, b in zip(rows, rows[1:]):
            if b[0] < a[1]:
                raise SystemExit(f"{where}: height_ranges on {name!r} overlap "
                                 f"({a[0]:g}-{a[1]:g} and {b[0]:g}-{b[1]:g} mm)")
        out[name] = rows
    return out


def apply(threemf: Path, ranges: dict, cfg: dict, where: str = "print.json",
          layers: dict | None = None) -> list[str]:
    """Write `ranges` into a built 3MF, in place. Returns a line per range for the log.

    ``layers`` gives an object's own layer height where object_overrides sets
    one: Studio wants a layer height in every range.
    """
    import flush

    with zipfile.ZipFile(threemf) as z:
        members = {n: z.read(n) for n in z.namelist()}
    model = flush.Model(members)
    names = model.names()
    placed = {}
    for i, item in enumerate(model.items, 1):
        oid = flush._attr(item, "objectid")
        zs = [v[:, 2] for v, _ in model.triangles(oid, flush._matrix(flush._attr(item, "transform")))]
        placed[names[oid]] = (
            i, min(q.min() for q in zs), max(q.max() for q in zs))

    xml, log = ['<?xml version="1.0" encoding="utf-8"?>', "<objects>"], []
    for name in ranges:
        if name not in placed:
            raise SystemExit(f"{where}: height_ranges names {name!r}; the objects are "
                             f"{', '.join(map(str, placed))}")
    for name, (index, z0, z1) in placed.items():
        if name not in ranges:
            continue
        xml.append(f' <object id="{index}">')
        for lo, hi, vals in ranges[name]:
            if hi <= z0 or lo >= z1:
                raise SystemExit(f"{where}: height range {lo:g}-{hi:g} mm misses {name!r}, "
                                 f"which stands {z0:.2f} to {z1:.2f} mm")
            unknown = sorted(k for k in vals if k not in cfg)
            if unknown:
                # Studio drops a key it does not know without a word.
                raise SystemExit(f"{where}: height range on {name!r} sets {', '.join(unknown)}, "
                                 "not a key in this part's profile")
            lh = (layers or {}).get(name) or cfg["layer_height"]
            opts = {"extruder": "0", "layer_height": lh, **vals}
            # Studio measures from the bottom of the object, not the model's zero.
            xml.append(f'  <range min_z="{max(lo - z0, 0):.3f}" max_z="{hi - z0:.3f}">')
            xml += [f'   <option opt_key="{escape(k)}">{escape(str(v))}</option>'
                    for k, v in opts.items()]
            xml.append("  </range>")
            log.append(f"{name} {lo:g}-{hi:g} mm: "
                       + ", ".join(f"{k} {v}" for k, v in vals.items()))
        xml.append(" </object>")
    xml.append("</objects>")
    members[MEMBER] = ("\n".join(xml) + "\n").encode()
    tmp = threemf.with_suffix(".3mf.tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for n, data in members.items():
            z.writestr(n, data)
    tmp.replace(threemf)
    return log


def load(part_dir: Path) -> dict:
    """The part's height ranges, or {} if print.json declares none."""
    p = Path(part_dir) / "print.json"
    if not p.exists():
        return {}
    block = json.loads(p.read_text()).get("height_ranges")
    return parse(block, str(p)) if block else {}

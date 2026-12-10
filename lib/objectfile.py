"""parts/<name>/object.json — the real object, measured once.

The microscope's seven calipered constants lived in micro_tray/part.scad, again
in micro_gauge/part.scad under a "Must match" comment, and a third time as
fits.object/taper in both spec.json files. The v2 failure was one wrong number
in that table; a number typed four times is four chances to drift. Here it is
typed once and everything else is generated from it:

    object.json  --regenerate()-->  object.scad   (the geometry's constants)
                 --expand_spec()->  spec.json's fits block (the checker's)

Schema:

    {"name": "LeapFrog microscope",
     "profile": [[h, w, d], ...],   # h above the object's CONTACT FACE, ascending
     "flare_height": 10.0,          # the chamfer completes this far up
     "clearance": 1.0,              # per side, into the pocket
     "outline": "base_outline.scad",
     "diagonal_mm": 119.5,          # what no ellipse can tell you
     "measured": "calipers, 2026-08-31, four angles"}

A file still carrying a "TODO" key has not been calipered yet. expand_spec
leaves such a fits block with no object dimensions, which is exactly the
"no object dimensions declared" WARN _check_fit already raises — the part
stays flagged until somebody picks up the calipers, which is the point.
"""

from __future__ import annotations

import json
from pathlib import Path


def _parts_dir() -> Path:
    # Read build.PARTS at call time, never bind it at import: the test suite's
    # tmp_parts fixture redirects it to a scratch copy.
    import build

    return build.PARTS


def load(path: Path) -> dict:
    return json.loads(Path(path).read_text())


def _row(profile: list, h: float) -> tuple[float, float]:
    """The (w, d) row at height h, or the nearest one below it."""
    best = None
    for row in profile:
        if float(row[0]) <= h + 1e-9 and (best is None or float(row[0]) > float(best[0])):
            best = row
    best = best or profile[0]
    return float(best[1]), float(best[2])


def _widest(profile: list) -> tuple[float, float]:
    """The object's maximum width and depth — what has to pass through the
    mouth. Sizing a pocket to the object's base instead cost a six-hour print
    that could not accept the microscope."""
    return (max(float(r[1]) for r in profile), max(float(r[2]) for r in profile))


def scad_text(name: str, obj: dict) -> str:
    """The generated object.scad: the constants the part and its gauge share."""
    profile = [[float(h), float(w), float(d)] for h, w, d in obj.get("profile", [])]
    flare = float(obj.get("flare_height", profile[-1][0] if profile else 0.0))
    clear = float(obj.get("clearance", 0.0))
    lb, sb = _row(profile, 0.0)
    lm, sm = _row(profile, flare)
    rows = ",\n".join(f"    [{h!r}, {w!r}, {d!r}]" for h, w, d in profile)
    measured = obj.get("measured", "unrecorded")
    return f"""// Generated from object.json by ./cad build. Do not edit by hand.
//
// {obj.get("name", "the object")} — measured once, used by the part and by its
// gauge. Change a number in object.json and rebuild; do not copy these into a
// second file under a "Must match" comment, which is how micro_gauge and
// micro_tray came to hold the same seven constants twice.
//
// Measured: {measured}

// The object's own profile: [height above its contact face, width, depth].
obj_profile = [
{rows}
];

// Width and depth at the contact face, and at the top of the chamfer.
base_long_bot  = {lb!r};
base_short_bot = {sb!r};
base_long_max  = {lm!r};
base_short_max = {sm!r};
flare_height   = {flare!r};

// Per side, into the pocket.
recess_clear   = {clear!r};

// The measured table, interpolated. lookup() is piecewise-linear and clamps
// outside the table, which is what the object does: it stops growing.
function obj_w(h) = lookup(h, [for (r = obj_profile) [r[0], r[1]]]);
function obj_d(h) = lookup(h, [for (r = obj_profile) [r[0], r[2]]]);
"""


def regenerate(name: str) -> Path | None:
    """Write parts/<name>/object.scad from object.json, if there is one.

    Called by build() before every build. Rewrites only when the content
    actually changes, so a build does not churn the file's mtime and make
    every downstream `include` look newer than it is.
    """
    part = _parts_dir() / name
    src = part / "object.json"
    if not src.exists():
        return None
    obj = load(src)
    if "TODO" in obj or not obj.get("profile"):
        return None
    out = part / "object.scad"
    text = scad_text(name, obj)
    if not out.exists() or out.read_text() != text:
        out.write_text(text)
    return out


def expand_spec(name: str, spec: dict) -> dict:
    """Replace `"object": "@object.json"` in any fits block with the numbers.

    The same fits block was hand-copied into micro_tray/spec.json and
    micro_gauge/spec.json — the gauge's whole job is to test the part's
    feature, so the two must not be able to disagree. `@` names the file
    instead (relative to the part directory, so a gauge writes
    "@../micro_tray/object.json" and there is one source).

    A file with a TODO marker expands to nothing: the block keeps its string
    `object`, _check_fit sees no usable dimensions and WARNs "no object
    dimensions declared", which is the right state for a part whose object
    nobody has calipered yet.
    """
    fits = spec.get("fits")
    if not isinstance(fits, dict):
        return spec
    part = _parts_dir() / name
    for block in fits.values():
        ref = block.get("object") if isinstance(block, dict) else None
        if not isinstance(ref, str) or not ref.startswith("@"):
            continue
        path = (part / ref[1:]).resolve()
        if not path.exists():
            continue
        obj = load(path)
        profile = obj.get("profile")
        if "TODO" in obj or not profile:
            continue
        w, d = _widest(profile)
        block["object"] = [w, d]
        block["profile"] = [[float(h), float(ww), float(dd)] for h, ww, dd in profile]
        block.setdefault("clearance", float(obj.get("clearance", 0.0)))
    return spec

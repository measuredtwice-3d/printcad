"""Three prose rules about gauges, made into nudges on ./cad check.

All three come from the microscope job, and all three were already written in
CLAUDE.md when they were broken:

  * "Print a gauge before a long print" was in CLAUDE.md and was ignored; the
    tray went straight to a six-hour print that could not accept the object.
  * The gauge that was finally written copied the tray's seven constants under
    a "Must match" comment — two files free to drift apart.
  * The first gauge ever written on this project put its test wall on the
    closed end of a slot and would have validated nothing. A gauge that does
    not declare the feature its part is worried about is that failure again.

WARN, never FAIL: the pairing is by name — a `_gauge`/`_fitcheck` sibling in
the same family (micro_tray/micro_gauge, solar_visor/solar_fitcheck) — and a
part may genuinely need no gauge. Say why in NOTES.md and set `"gauge": false`
in spec.json rather than tuning this away.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

FIT_KEYS = ("fits", "retains", "slots")
GAUGE_SUFFIXES = ("_gauge", "_fitcheck")
# Every remix includes the shared library, so sharing only that proves nothing
# about the two parts describing the same feature.
COMMON = "libs/printcad.scad"


def _parts_dir() -> Path:
    # build.PARTS is redirected by the test fixture — read it at call time.
    import build

    return build.PARTS


def _spec(part: str) -> dict:
    f = _parts_dir() / part / "spec.json"
    if not f.exists():
        return {}
    try:
        return json.loads(f.read_text())
    except json.JSONDecodeError:
        return {}


def _fit_blocks(spec: dict) -> dict[str, str]:
    """{"fits:microscope recess": "fits", ...} — every named mating feature."""
    out = {}
    for key in FIT_KEYS:
        block = spec.get(key)
        if isinstance(block, dict):
            for name in block:
                out[f"{key}:{name}"] = key
    return out


def _stem(name: str) -> str:
    """The family a part belongs to: everything up to the first underscore.

    Not `<x>` and `<x>_gauge` — no pair in this repo is named that way.
    micro_tray/micro_gauge, jot_holder/jot_gauge, ws2812_jig/ws2812_gauge,
    nook_plate_4x5/nook_gauge, solar_visor/solar_fitcheck all pair on the
    stem, and matching on the full name would report every one of them as
    having no gauge.
    """
    return name.split("_", 1)[0]


def _is_gauge(name: str) -> bool:
    return any(name.endswith(suffix) for suffix in GAUGE_SUFFIXES)


def _gauge_of(name: str) -> str | None:
    """A sibling gauge in the same family, if there is one."""
    stem = _stem(name)
    for p in sorted(_parts_dir().iterdir()):
        if p.is_dir() and p.name != name and _is_gauge(p.name) and _stem(p.name) == stem:
            return p.name
    return None


def _part_of(gauge: str) -> str | None:
    """The heaviest non-gauge sibling in the gauge's family — the part it is a
    slice of. A family may hold several (nook_plate_3x4, 4x5, ...); they share
    the feature the gauge tests, so any of them answers the question."""
    stem = _stem(gauge)
    siblings = [p.name for p in sorted(_parts_dir().iterdir())
                if p.is_dir() and not _is_gauge(p.name) and _stem(p.name) == stem]
    return siblings[0] if siblings else None


def _sources(part: str) -> list[Path]:
    d = _parts_dir() / part
    return [p for p in (d / "part.scad", d / "part.py") if p.exists()]


def _has_own_source(part: str) -> bool:
    """False for a part that IS a library file plus parameters (part.json's
    "source"). nook_plate_4x5 has no source of its own to share with anything,
    so asking whether it shares one with its gauge answers nothing."""
    return bool(_sources(part))


# include <x> / use <x> for OpenSCAD; import x / from x import for Python.
_SCAD_INCLUDE = re.compile(r"^\s*(?:include|use)\s*<([^>]+)>", re.M)
_PY_IMPORT = re.compile(r"^\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.,\s]+))", re.M)


def _shared_inputs(part: str) -> set[str]:
    """What a part's source pulls in, normalised so two parts in different
    directories that include the same file agree on its name."""
    d = _parts_dir() / part
    found: set[str] = set()
    for src in _sources(part):
        text = src.read_text()
        if src.suffix == ".scad":
            for inc in _SCAD_INCLUDE.findall(text):
                p = (d / inc).resolve()
                # A path outside parts/ (libs/…) keeps its own identity; one
                # inside resolves so micro_gauge's "../micro_tray/object.scad"
                # and micro_tray's "object.scad" are recognised as one file.
                found.add(str(p))
        else:
            for a, b in _PY_IMPORT.findall(text):
                for mod in ([a] if a else b.split(",")):
                    mod = mod.strip().split(" as ")[0]
                    if mod:
                        found.add(mod)
    return found


# An OpenSCAD module: its name, and the body between the braces that follow.
_SCAD_MODULE = re.compile(r"^\s*module\s+(\w+)\s*\([^)]*\)\s*\{", re.M)

# Enough substance to hold a measurement. A short wrapper defined twice is not
# drift worth a WARN - there is nothing in it to disagree about.
#
# Calibrated against the two real populations rather than guessed: the body
# that actually got copied three times (vent_slot_field) normalises to 583
# chars, while every module in libs/printcad.scad - which every remix includes,
# so they must never trip this - is 57 to 128. 200 sits clear of both.
_MIN_BODY_CHARS = 200


def _module_bodies(part: str) -> dict[str, str]:
    """Every module a part defines, keyed by name, normalised so a reflow or a
    stray comment cannot hide that two copies are the same body."""
    out: dict[str, str] = {}
    for src in _sources(part):
        if src.suffix != ".scad":
            continue
        text = src.read_text()
        for m in _SCAD_MODULE.finditer(text):
            depth, i = 1, m.end()
            while i < len(text) and depth:
                if text[i] == "{":
                    depth += 1
                elif text[i] == "}":
                    depth -= 1
                i += 1
            body = text[m.end():i - 1]
            body = re.sub(r"//[^\n]*", "", body)          # line comments
            body = re.sub(r"/\*.*?\*/", "", body, flags=re.S)  # block comments
            body = re.sub(r"\s+", "", body)                # all whitespace
            if len(body) >= _MIN_BODY_CHARS:
                out[m.group(1)] = body
    return out


def _check_duplicate_modules(name: str, report, inspect_mesh) -> None:
    """The same module body defined in two sibling parts. The gauge rules only
    ever compare a part with its own gauge, so three parts that are not a gauge
    pair sit outside every one of them - which is how the desiccant family
    shipped one slot field three times, each copy under a "MUST MATCH" comment.
    CLAUDE.md already required sharing a file; nothing enforced it."""
    mine = _module_bodies(name)
    if not mine:
        return
    parts_dir = _parts_dir()
    if not parts_dir.is_dir():
        return
    hits: list[str] = []
    for other in sorted(p.name for p in parts_dir.iterdir() if p.is_dir()):
        if other == name:
            continue
        theirs = _module_bodies(other)
        for mod, body in mine.items():
            if theirs.get(mod) == body:
                hits.append(f"{mod}() in parts/{other}")
    if not hits:
        return
    what = "; ".join(hits[:3]) + ("; ..." if len(hits) > 3 else "")
    report.check(
        "duplicate module", inspect_mesh.WARN,
        f"parts/{name} defines the same body as {what} — two parts carrying a "
        "\"must match\" comment must share a file instead (CLAUDE.md). Move it "
        "into a libs/ file both include, or the copies drift",
    )


def check(name: str, report) -> None:
    """Add the gauge WARNs for `name` to an already-populated Report."""
    import inspect_mesh

    _check_duplicate_modules(name, report, inspect_mesh)
    spec = _spec(name)
    if _is_gauge(name):
        part = _part_of(name)
        if part:
            _check_gauge_spec(name, part, spec, report, inspect_mesh)
            _check_shared_source(part, name, report, inspect_mesh)
        return   # a gauge is exempt from needing a gauge of its own
    _check_gauge_exists(name, spec, report, inspect_mesh)
    gauge = _gauge_of(name)
    if gauge:
        _check_shared_source(name, gauge, report, inspect_mesh)


def _check_gauge_exists(name, spec, report, inspect_mesh) -> None:
    """A heavy part that mates with a real object, with nothing to test it on
    first. micro_tray was 6 hours and did not fit; a 13 g gauge would have
    said so in twenty minutes."""
    if spec.get("gauge") is False:
        return
    if not _fit_blocks(spec):
        return
    mass = report.metrics.get("mass_g_solid") or 0.0
    if mass <= 50:
        return
    if _gauge_of(name):
        return
    report.check(
        "gauge", inspect_mesh.WARN,
        f"{mass:.0f} g part mates with a real object and has no gauge — print a "
        f"10-minute slice of the risky feature first as parts/{_stem(name)}_gauge "
        "(CLAUDE.md). Set \"gauge\": false in spec.json, with the reason in "
        "NOTES.md, for a part that genuinely needs none",
    )


def _check_shared_source(part: str, gauge: str, report, inspect_mesh) -> None:
    """A gauge whose numbers are a copy of its part's is two files free to
    drift. Sharing an include is what makes "same seat" true rather than
    asserted in a comment."""
    if not (_has_own_source(part) and _has_own_source(gauge)):
        return
    a, b = _shared_inputs(part), _shared_inputs(gauge)
    shared = {s for s in (a & b) if not s.replace("\\", "/").endswith(COMMON)}
    if shared:
        return
    report.check(
        "gauge shares source", inspect_mesh.WARN,
        f"parts/{part} and parts/{gauge} share no source file — the gauge's "
        "numbers are a copy, and a copy drifts. Move the shared measurements "
        "into an include (object.scad, or a libs/ file) that both pull in",
    )


def _check_gauge_spec(gauge: str, part: str, gauge_spec: dict, report, inspect_mesh) -> None:
    """The gauge must declare the feature the part is worried about. The first
    gauge written here put its test wall on the closed end of a slot and would
    have validated nothing — "same feature" is now checkable."""
    want = _fit_blocks(_spec(part))
    if not want:
        return
    have = _fit_blocks(gauge_spec)
    # By KIND (fits / retains / slots), not by block name: ws2812_jig calls its
    # feature "wire channel" and its gauge calls the same one "test channel".
    # Requiring the names to match would make this a spelling check; what
    # matters is that the gauge declares the kind of thing the part is worried
    # about at all -- the "test wall on the closed end of a slot" failure.
    missing = sorted(set(want.values()) - set(have.values()))
    if not missing:
        return
    named = ", ".join(
        f'{kind} ({", ".join(sorted(k.split(":", 1)[1] for k in want if want[k] == kind))})'
        for kind in missing)
    report.check(
        "gauge tests the feature", inspect_mesh.WARN,
        f"parts/{part} declares {named} and this gauge declares no {'/'.join(missing)} "
        "block — a gauge that does not test the feature the part is worried "
        f"about proves nothing (declare it in parts/{gauge}/spec.json)",
    )

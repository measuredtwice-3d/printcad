"""Run every part through the checker and diff the result against a
committed baseline.

Why this exists. Four pipeline defects hit *every* part before anyone
noticed — parts centred off the plate, print settings silently discarded by
Studio for want of a preset suffix, elefant_foot_compensation exported as 0,
the quality preset overriding Bambu's 60 mm/s outer wall — and a geometry
bug fixed in ws2812_jig shipped again in ws2812_gauge because nothing re-ran
the sibling. Each of those is "a change applied to one part and never to the
rest". The sweep is the one command that applies a change to all of them and
says what moved.

    ./cad sweep --build --baseline     # record the state (commits tests/baseline.json)
    ./cad sweep                        # check every built part, diff against it
    ./cad sweep --build                # rebuild first (slow: ~3 min for 31 parts)
    ./cad sweep --parts a,b            # a subset; --baseline then merges, not replaces

The diff is the review list after any change to lib/inspect_mesh.py,
lib/build.py, lib/print_*.py or libs/*.scad. A check that appears or
disappears on a part you did not touch is not noise; read it. Never tune a
threshold to make the diff go away — say why in NOTES.md or declare the
expectation in spec.json.

Exit status is 1 on a regression: any part or check that is now FAIL (or
errors) where the baseline had it otherwise. Everything else — a WARN that
appears, a metric that moves — is reported but not fatal, because those are
exactly the things a person has to read.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import zipfile
from datetime import date
from pathlib import Path

import build

BASELINE = build.PROJ / "tests" / "baseline.json"

# What of a report is worth remembering. Rounded on record so a diff is a
# change of substance, not of floating point noise.
METRIC_KEYS = {
    "bbox_mm": 2,
    "bodies": None,
    "watertight": None,
    "faces": None,
    "degenerate_faces": None,
    "open_edges": None,
    "bed_contact_mm2": 0,
    "overhang_wall_mm2": 0,
    "overhang_bridge_mm2": 0,
    "thin_fraction": 3,
    "thickness_p1_mm": 2,
    "volume_cm3": 2,
}
# Per-object metrics on a multi-object part carry a prefix; keep the ones
# that decide integrity.
METRIC_SUFFIXES = ("_bodies", "_watertight", "_open_edges", "_degenerate_faces")

# The print settings a pipeline defect would move. All four historical ones
# show up here.
SETTINGS_KEYS = (
    "print_settings_id", "layer_height", "wall_loops", "sparse_infill_density",
    "sparse_infill_pattern", "enable_support", "elefant_foot_compensation",
    "curr_bed_type", "outer_wall_speed", "filament_settings_id",
    # A two-material support interface: the slot, and the three settings whose
    # default state is what clogs a nozzle. A part quietly losing its prime
    # tower is exactly the kind of drift a sweep diff exists to surface.
    "support_interface_filament", "enable_prime_tower", "flush_into_support",
    "flush_multiplier",
    # The bed. Studio's export flattens every plate temperature to PLA's 45 even
    # for a PETG filament, and a part that quietly loses its 70 C bed warps off
    # the plate -- found in a built 3MF that was about to be printed.
    "textured_plate_temp", "hot_plate_temp", "nozzle_temperature",
    # Speed and cooling. The export flattens the cooling block to PLA's values
    # too, and the speed clamp used to check against PLA's flow ceiling whatever
    # was loaded. Both shipped: a PETG part ran at PLA speeds with PLA cooling,
    # material curled up above the nozzle path and was struck on the next pass.
    # The sweep watched neither, so a whole class of settings drift was
    # invisible to the one command that exists to surface drift.
    "inner_wall_speed", "sparse_infill_speed", "gap_infill_speed",
    "outer_wall_speed", "slow_down_layer_time", "fan_min_speed",
    "overhang_fan_threshold", "filament_max_volumetric_speed",
)


def list_parts() -> list[str]:
    """Every buildable part. Reference-mesh directories are not parts.

    parts/RUB_spool/ holds the downloaded meshes three desiccant parts remix
    from; it has no source and never had one. Sweeping it reported a permanent
    "1 error" that was neither a regression nor fixable, which is exactly the
    standing noise this command exists to keep out.
    """
    return sorted(p.name for p in build.PARTS.iterdir()
                  if p.is_dir() and not p.name.startswith(".")
                  and not build.is_reference(p.name))


def _round(v, places):
    if places is None or v is None:
        return v
    if isinstance(v, (list, tuple)):
        return [_round(x, places) for x in v]
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return round(float(v), places) if places else int(round(float(v)))
    return v


def _metrics(m: dict) -> dict:
    out = {}
    for k, places in METRIC_KEYS.items():
        if k in m:
            out[k] = _round(m[k], places)
    for k, v in m.items():
        if k.endswith(METRIC_SUFFIXES) and k not in out:
            out[k] = v
    return out


def _settings(threemf: Path) -> dict:
    if threemf.suffix != ".3mf":
        return {}
    try:
        with zipfile.ZipFile(threemf) as z:
            cfg = json.loads(z.read("Metadata/project_settings.config"))
    except (KeyError, zipfile.BadZipFile, json.JSONDecodeError, OSError):
        return {}
    out = {}
    for k in SETTINGS_KEYS:
        if k in cfg:
            v = cfg[k]
            out[k] = v[0] if isinstance(v, list) and len(v) == 1 else v
    return out


def record(name: str, build_it: bool) -> dict:
    """One part's row: status, per-check status, chosen metrics, settings."""
    import cli

    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            if build_it:
                build.build(name)
            report = cli.run_check(name)
    except SystemExit as e:
        msg = str(e)
        if "no build output" in msg:
            return {"status": "unbuilt", "error": msg}
        return {"status": "error", "error": msg, "log": buf.getvalue()[-2000:]}
    except Exception as e:  # a part must not take the sweep down with it
        return {"status": "error", "error": f"{type(e).__name__}: {e}",
                "log": buf.getvalue()[-2000:]}

    out = cli._built_output(name)
    return {
        "status": report.worst,
        "checks": {c["name"]: c["status"] for c in report.checks},
        "metrics": _metrics(report.metrics),
        "settings": _settings(out),
    }


def sweep(parts: list[str] | None = None, build_it: bool = False,
          progress: bool = True) -> dict[str, dict]:
    """Check (and optionally rebuild) parts. Viewer pushes are off: thirty
    parts flashing through the panel helps nobody, and the build123d Mesher
    import they would trigger is most of a .scad build's wall time."""
    os.environ["PRINTCAD_NOVIEW"] = "1"
    names = parts or list_parts()
    results: dict[str, dict] = {}
    for n in names:
        results[n] = record(n, build_it)
        if progress:
            row = results[n]
            extra = f"  {row['error'][:70]}" if row["status"] in ("error", "unbuilt") else ""
            print(f"  {n:<24} {row['status']:<7}{extra}", flush=True)
    return results


def diff(current: dict, baseline: dict) -> tuple[list[str], bool]:
    """Human-readable change lines, and whether any of them is a regression."""
    lines: list[str] = []
    regressed = False
    bad = ("fail", "error")

    for name in sorted(set(current) | set(baseline)):
        cur, base = current.get(name), baseline.get(name)
        if base is None:
            lines.append(f"{name}: new part, status {cur['status']}")
            regressed |= cur["status"] in bad
            continue
        if cur is None:
            lines.append(f"{name}: not in this sweep (baseline {base['status']})")
            continue
        if cur["status"] != base["status"]:
            lines.append(f"{name}: status {base['status']} -> {cur['status']}")
            regressed |= cur["status"] in bad
        if cur["status"] in ("error", "unbuilt"):
            if cur["status"] == "error":
                lines.append(f"{name}: {cur.get('error', '')[:200]}")
            continue

        bc, cc = base.get("checks", {}), cur.get("checks", {})
        for k in sorted(set(bc) | set(cc)):
            if k not in bc:
                lines.append(f"{name}: new check '{k}' = {cc[k]}")
                regressed |= cc[k] == "fail"
            elif k not in cc:
                lines.append(f"{name}: check '{k}' gone (was {bc[k]})")
            elif bc[k] != cc[k]:
                lines.append(f"{name}: check '{k}' {bc[k]} -> {cc[k]}")
                regressed |= cc[k] == "fail"

        for section in ("metrics", "settings"):
            bm, cm = base.get(section, {}), cur.get(section, {})
            for k in sorted(set(bm) | set(cm)):
                if bm.get(k) != cm.get(k):
                    lines.append(f"{name}: {section[:-1]} {k} {bm.get(k)} -> {cm.get(k)}")
    return lines, regressed


def _commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=build.PROJ,
                              capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception:
        return ""


def load_baseline(path: Path = BASELINE) -> dict | None:
    if not path.exists():
        return None
    return json.loads(path.read_text()).get("parts", {})


def write_baseline(current: dict, path: Path = BASELINE, merge_into: dict | None = None) -> None:
    parts = dict(merge_into or {})
    parts.update(current)
    doc = {"generated": date.today().isoformat(), "commit": _commit(),
           "parts": {k: parts[k] for k in sorted(parts)}}
    path.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")


def run(args) -> int:
    names = [s.strip() for s in args.parts.split(",") if s.strip()] if args.parts else None
    path = Path(args.baseline_file) if args.baseline_file else BASELINE

    what = "build + check" if args.build else "check"
    print(f"sweep: {what}, {len(names) if names else len(list_parts())} parts (viewer off)")
    current = sweep(names, args.build)

    counts: dict[str, int] = {}
    for row in current.values():
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    print("  " + ", ".join(f"{v} {k}" for k, v in sorted(counts.items())))

    prior = load_baseline(path)
    if args.baseline:
        write_baseline(current, path, merge_into=prior if names else None)
        print(f"  wrote {path.relative_to(build.PROJ) if path.is_relative_to(build.PROJ) else path}")
        return 0

    if prior is None:
        print("  no baseline yet — run `./cad sweep --build --baseline` to record one")
        return 0

    if names:
        prior = {k: v for k, v in prior.items() if k in names}
    lines, regressed = diff(current, prior)
    if not lines:
        print("  no changes vs baseline")
        return 0
    print(f"  {len(lines)} change(s) vs baseline:")
    for line in lines:
        print(f"    {line}")
    if regressed:
        print("  REGRESSION: something is FAIL or errors that was not in the baseline")
        return 1
    print("  no regressions (read the changes anyway; `--baseline` to accept them)")
    return 0

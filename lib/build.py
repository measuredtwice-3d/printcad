"""Turn a part source file into an STL."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import scad_exe

PROJ = Path(__file__).resolve().parent.parent
# Where parts live and where builds land. The test suite's tmp_parts fixture
# points these at a scratch copy, so read them at call time -- never bind
# them at import (`from build import PARTS` would freeze the real path).
PARTS = PROJ / "parts"
OUT = PROJ / "out"

# Outputs are named after the part: out/<name>/<name>.3mf. They used to be
# out/<name>/part.3mf. Fifty files all called part.3mf made a file search
# useless, and Bambu Studio's recent-projects list showed a column of
# identical "part" entries. Read these names through output() and built();
# an out/ directory from before the rename keeps working until it is rebuilt.
LEGACY_STEM = "part"


def output(name: str, suffix: str = ".3mf") -> Path:
    """Where a build of `name` writes its `suffix` file."""
    return OUT / name / f"{name}{suffix}"


def built(name: str, suffixes: tuple[str, ...] = (".3mf", ".stl")) -> Path | None:
    """The existing build output for `name`, first by suffix, or None. The
    part-named file wins; a legacy part.* is read only if no part-named file
    exists."""
    outdir = OUT / name
    for suffix in suffixes:
        for stem in (name, LEGACY_STEM):
            p = outdir / f"{stem}{suffix}"
            if p.exists():
                return p
    return None


def _remove_stale(name: str) -> None:
    """Delete an earlier build's outputs, under either naming, so a failed
    build can never leave an old file standing in for the new one."""
    outdir = OUT / name
    for stem in {name, LEGACY_STEM}:
        for suffix in (".3mf", ".stl", ".step"):
            (outdir / f"{stem}{suffix}").unlink(missing_ok=True)

# OpenSCAD exits 0 on these, but they mean the built geometry does not match
# what the source describes. The classic case is a file-scope variable used
# above its definition: OpenSCAD resolves top-to-bottom, the reference yields
# undef, and every feature derived from it silently collapses.
OPENSCAD_FATAL_WARNINGS = (
    "Ignoring unknown variable",
    "undefined operation",
    "could not be converted",
)



def part_dir(name: str) -> Path:
    d = PARTS / name
    if not d.is_dir():
        available = sorted(p.name for p in PARTS.iterdir() if p.is_dir())
        raise SystemExit(
            f"no part '{name}' in parts/\navailable: {', '.join(available) or '(none)'}"
        )
    return d


def config_of(name: str) -> dict:
    f = part_dir(name) / "part.json"
    return json.loads(f.read_text()) if f.exists() else {}


# A directory under parts/ that holds reference meshes rather than a part.
# parts/RUB_spool/ is the case: two downloaded .3mf files that three shipped
# parts remix from and cite by path, with no source of its own and nothing to
# build. Without a marker the sweep counted it as a permanent error, which is
# noise in the one command whose worth depends on every line being signal.
#
# Declared rather than inferred from a missing source: "no part.py" is equally
# what a half-finished part looks like, and those SHOULD be reported.
REFERENCES = "references.json"


def is_reference(name: str) -> bool:
    """Is parts/<name>/ a reference-mesh directory rather than a part?"""
    return (PARTS / name / REFERENCES).exists()


def reference_config(name: str) -> dict:
    f = PARTS / name / REFERENCES
    return json.loads(f.read_text()) if f.exists() else {}


def source_of(name: str) -> Path:
    d = part_dir(name)

    # part.json may point at a library file instead of a local source, so that
    # a part can be "gridfinity-rebuilt-bins.scad with these parameters"
    # without a wrapper file that would only restate the parameters.
    src = config_of(name).get("source")
    if src:
        p = (PROJ / src).resolve()
        if not p.exists():
            raise SystemExit(f"parts/{name}/part.json points at missing source: {src}")
        return p

    for candidate in ("part.py", "part.scad"):
        if (d / candidate).exists():
            return d / candidate

    if is_reference(name):
        used = reference_config(name).get("used_by") or []
        raise SystemExit(
            f"parts/{name}/ is a reference-mesh directory, not a part — there "
            f"is nothing to build.\n"
            f"  It holds meshes other parts remix from"
            + (f" ({', '.join(used)})" if used else "")
            + f".\n  See parts/{name}/NOTES.md, or ./cad check-ref "
            f"parts/{name}/<file> to test one."
        )

    raise SystemExit(
        f"parts/{name}/ has no part.py, no part.scad, and no part.json with a source"
    )


def _scad_literal(v) -> str:
    """Format a Python value as an OpenSCAD literal for -D."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, (list, tuple)):
        return "[" + ",".join(_scad_literal(x) for x in v) + "]"
    return '"' + str(v).replace('"', r"\"") + '"'


@dataclass
class PartSettings:
    """A part's resolved print settings, and what they were made from."""
    settings: dict          # what goes in the 3MF
    base: dict              # Bambu's own profile, before the part changed anything
    overrides: dict         # the process keys the part and its intent set
    plan: object            # colours.Plan, or None
    notes: list[str]
    filament: str | None    # as print.json names it
    filament2: str | None


def part_settings(name: str, model: str = "P2S", filament: str | None = None) -> PartSettings:
    """The print settings of a part, for one printer.

    ``filament`` prints it in another filament than print.json's, for a printer
    whose own preset fits the roll better (./cad makerworld).
    """
    import colours
    import print_intent
    import print_profile

    (process, overrides, notes, named, filament2,
     filament_overrides) = print_intent.resolve(name)
    filament = filament or named
    objects = [o["name"] for o in config_of(name).get("objects") or []] or [name]
    plan = colours.load(part_dir(name), objects)
    kw = {"filament": filament} if filament else {}
    kw["nozzle"] = print_intent.nozzle_of(name)
    if filament2:
        kw["filament2"] = filament2
    if plan:
        if filament2:
            raise SystemExit(f"parts/{name}/print.json: colours and support_interface "
                             "both want filament slots; use one or the other")
        # Each colour slot loads its own preset (the part's unless the plan
        # names another); print_profile resolves every slot's per-filament
        # values from its preset, and colours.widen pads what is left.
        presets = plan.preset_list(filament or print_profile.DEFAULT_FILAMENT)
        kw["filament"] = presets[0]
        kw["extra"] = tuple(presets[1:])
    base = print_profile.base_profile(process=process, model=model, **kw)
    if model != "P2S":
        # A P2S speed is one per hotend; a printer with one hotend has one.
        overrides = {k: v[:len(base[k])] if isinstance(v, list) and isinstance(base.get(k), list)
                     else v for k, v in overrides.items()}
    settings = print_intent.merge(base, overrides)
    # Filament-side values last: they are the most specific thing a part
    # can say, and they only mean anything because filament_settings_id
    # now carries the preset suffix -- without it Studio matches the stock
    # name and discards them.
    settings.update(filament_overrides)
    if plan:
        settings, base = colours.widen(settings, plan), colours.widen(base, plan)
    return PartSettings(settings, base, overrides, plan, notes, filament, filament2)


def _attach_settings(name: str, threemf: Path) -> None:
    """Write the part's print settings into its 3MF.

    Best-effort by design: a part whose geometry built correctly is still a
    usable part if Bambu Studio is not installed to generate a profile from.
    The failure is reported rather than swallowed, because the resulting file
    is missing something the user asked it to carry.
    """
    import colours
    import heights
    import print_intent
    import print_profile

    try:
        got = part_settings(name)
        settings, plan, notes = got.settings, got.plan, got.notes
        filament, filament2 = got.filament, got.filament2
        print_profile.write_settings(threemf, settings)
        if plan:
            done = colours.apply(threemf, plan, settings)
            plates = {p: [o for o, q in done["plates"].items() if q == p]
                      for p in range(1, plan.n_plates + 1)}
            print(f"  colours {', '.join(f'{n} {c}' for n, c in zip(plan.names, plan.colours))}")
            for p, objs in plates.items():
                fil = sorted({plan.names[plan.objects.get(o, 1) - 1] for o in objs})
                line = f"    plate {p}: {', '.join(objs)} in {', '.join(fil)}"
                for o, above, to in done["splits"]:
                    if plan.plate_of(o) == p:
                        line += f"; {o} split at {above} mm, {to} above"
                for o, n in done["painted"].items():
                    if plan.plate_of(o) == p:
                        line += f"; {n} triangles of {o} painted"
                print(line)
        ranges = heights.load(part_dir(name))
        if ranges:
            own = {o: v.get("layer_height") for o, v in plan.settings.items()} if plan else {}
            for line in heights.apply(threemf, ranges, settings,
                                      f"parts/{name}/print.json", own):
                print(f"  height range {line}")
        intent = print_intent.load_intent(name).get("intent", "standard")
        # Say when nothing was chosen: dragon_egg was built for a silk roll in
        # PLA Basic's settings because its print.json named no filament, and
        # the build line said nothing about it.
        fil = (f" | {filament}" if filament
               else f" | {print_profile.DEFAULT_FILAMENT} (default: print.json names no filament)")
        if filament2:
            fil += f" + {filament2} (support interface)"
        print(f"  settings [{intent}] {print_profile.describe(settings)}{fil}")
        for n in notes:
            print(f"  [note] {n}")
    except print_profile.ProfileUnavailable as e:
        print(f"  [warn] no print settings written: {e}")
        print("         the 3MF still carries geometry; pick a profile in Bambu Studio")


def _to_3mf(name: str, stl: Path) -> Path:
    """Convert a built STL into the 3MF that is handed to the slicer.

    The 3MF replaces the STL as the deliverable: an STL can only carry
    geometry, so a part's print settings would be lost at exactly the moment
    they matter. The STL is removed once converted, so there is one file to
    hand over rather than two that can disagree.
    """
    import trimesh

    import inspect_mesh
    from timing import stage

    threemf = stl.with_suffix(".3mf")
    with stage("stl -> 3mf"):
        # Export what the checker judges: see inspect_mesh.clean_mesh for the
        # file lib3mf refused because of eight zero-area triangles.
        mesh, dropped = inspect_mesh.clean_mesh(trimesh.load(str(stl), force="mesh"))
        if dropped:
            print(f"  cleaned {dropped} degenerate triangles before export")
        scene = trimesh.Scene()
        scene.add_geometry(mesh, node_name=name, geom_name=name)
        scene.export(str(threemf))
        stl.unlink()
    with stage("print settings"):
        _attach_settings(name, threemf)
    print(f"  wrote {threemf}")
    return threemf


def build(name: str) -> Path:
    """Build a part, single- or multi-object. Returns the primary output file:
    out/<name>/<name>.3mf either way — it carries the part's print settings as well as its
    geometry (see lib/print_profile.py), which an STL has no way to do. The 3MF
    also records the printcad version and commit that built it (version.stamp_3mf)."""
    out = _build(name)
    if out.suffix == ".3mf" and out.exists():
        import version

        version.stamp_3mf(out)
    return out


def _build(name: str) -> Path:
    # A part that carries a measured object (parts/<name>/object.json) gets
    # its generated include refreshed before anything is built from it.
    try:
        import objectfile
    except ImportError:
        pass
    else:
        objectfile.regenerate(name)

    objects = config_of(name).get("objects")
    if objects:
        return _build_multi(name, objects)

    src = source_of(name)
    outdir = OUT / name
    outdir.mkdir(parents=True, exist_ok=True)
    stl = output(name, ".stl")
    _remove_stale(name)

    # Parts normally live under the repo, but the test suite points PARTS at a
    # scratch directory; a path outside PROJ is shown as-is.
    shown = src.relative_to(PROJ) if src.is_relative_to(PROJ) else src
    print(f"build {name}  <- {shown}")

    from timing import stage

    if src.suffix == ".scad":
        with stage("openscad"):
            _build_scad(src, stl, config_of(name).get("params", {}))
    else:
        with stage("part.py (build123d)"):
            _build_python(src, stl)

    if not stl.exists():
        raise SystemExit(
            f"build produced no STL at {stl}\n"
            "(a build123d part script must call emit(shape) — see lib/cadkit.py)"
        )

    # A build123d part pushed itself from emit(). An OpenSCAD part has no way
    # to, so the viewer would silently keep showing the previous part — which
    # reads as "the viewer stopped updating". Push the mesh instead.
    if src.suffix == ".scad":
        import viewer

        with stage("viewer push"):
            viewer.push_stl(stl)

    # Convert last: the viewer push above wants the plain mesh, and _to_3mf
    # removes the STL once the 3MF carrying the settings exists.
    return _to_3mf(name, stl)


def _build_multi(name: str, objects: list[dict]) -> Path:
    """Build several independent solids and assemble them into one 3MF.

    Each entry in "objects" is {"name": ..., "source": <relative .scad path>,
    "params": {...}}, built the same way a single-source part.json build is —
    OpenSCAD only for now, since this exists for remixing/assembling meshes,
    not for build123d parts (which have no multi-solid concept of their own).

    A 3MF, not an STL, is the output: STL has no way to keep independent
    solids apart, so anything that touches or overlaps in one gets silently
    unioned on export — see NOTES.md on parts/switch_case for how that surfaced.
    """
    import trimesh

    import inspect_mesh
    from timing import stage

    d = part_dir(name)
    outdir = OUT / name
    outdir.mkdir(parents=True, exist_ok=True)
    threemf = output(name)
    _remove_stale(name)

    print(f"build {name}  <- {len(objects)} object(s) in part.json")

    scene = trimesh.Scene()
    for obj in objects:
        obj_name = obj["name"]
        src = (d / obj["source"]).resolve() if not Path(obj["source"]).is_absolute() \
            else Path(obj["source"])
        if not src.exists():
            raise SystemExit(f"parts/{name}/part.json: object '{obj_name}' source not found: {src}")

        if src.suffix == ".scad":
            tmp_stl = outdir / f"_obj_{obj_name}.stl"
            with stage(f"openscad {obj_name}"):
                _build_scad(src, tmp_stl, obj.get("params", {}))
            mesh = trimesh.load(str(tmp_stl), force="mesh")
            tmp_stl.unlink()
        elif src.suffix in (".stl", ".3mf", ".step", ".stp"):
            # A static mesh, already correct — typically a reference file
            # that needed Bambu Studio's repair (see ./cad check-ref and
            # parts/switch_case/NOTES.md) rather than anything OpenSCAD
            # would build. force="mesh" bakes in any transform the file's
            # scene graph carries (a .3mf re-exported by Bambu Studio's
            # repair typically has one) — do NOT re-import this through
            # OpenSCAD to reposition it: its 3MF importer was found to
            # apply such a transform differently than trimesh does, which
            # showed up as a silent ~1mm Z gap between two objects meant to
            # sit flush. Use "translate" below instead.
            mesh = trimesh.load(str(src), force="mesh")
        else:
            raise SystemExit(
                f"parts/{name}/part.json: object '{obj_name}' has source '{src.name}' — "
                "multi-object parts support .scad sources or a static .stl/.3mf/.step mesh"
            )

        mesh, dropped = inspect_mesh.clean_mesh(mesh)
        if dropped:
            print(f"  {obj_name}: cleaned {dropped} degenerate triangles before export")

        if "translate" in obj:
            mesh = mesh.copy()
            mesh.apply_translation(obj["translate"])

        # add_geometry's node_name only labels the scene graph node; the
        # geometry dict itself is keyed by geom_name (default: whatever name
        # trimesh stamped on load, here the temp file's name) — set both, or
        # ./cad check ends up reporting on "_obj_box.stl" instead of "box".
        scene.add_geometry(mesh, node_name=obj_name, geom_name=obj_name)

    scene.export(str(threemf))

    # The 3MF is the only output now: it keeps the objects independent *and*
    # carries the print settings. A flattened part.stl used to be written
    # alongside it as a plain drag-into-Bambu-Studio file, but it silently
    # unioned touching objects and could carry no settings, so it was the
    # wrong file to hand over. _remove_stale above has cleared any left behind.

    with stage("print settings"):
        _attach_settings(name, threemf)
    print(f"  wrote {threemf}")

    import viewer

    with stage("viewer push"):
        viewer.push_stl(threemf, name=name)

    return threemf


def _build_scad(src: Path, stl: Path, params: dict) -> None:
    openscad, manifold = scad_exe.find_openscad()
    if not openscad:
        raise SystemExit(
            "openscad is not on PATH. Install a development snapshot:\n"
            "  see README.md — the Ubuntu package (2021.01) is too old to parse\n"
            "  gridfinity-rebuilt and other current libraries."
        )

    cmd = [openscad, "--export-format", "binstl"]
    if manifold:
        # 10-100x faster on heavy boolean stacks; a gridfinity bin goes from
        # minutes to well under a second.
        cmd.append("--backend=manifold")
    else:
        scad_exe.warn_slow_once(openscad)
    for k, v in params.items():
        cmd += ["-D", f"{k}={_scad_literal(v)}"]
    cmd += ["-o", str(stl), str(src)]

    # Source lint before the build: a MIRRORED engraving cut into the top
    # face reads back-to-front, and the geometry is valid either way so no
    # mesh check can tell. Advisory, not fatal — a bed-face cut or traced
    # art can legitimately be mirrored (`// lint: mirror ok`).
    try:
        import inspect_mesh
        for complaint in inspect_mesh.check_engraving_handedness(
                src.read_text(encoding="utf-8")):
            print(f"  lint: {complaint}")
    except Exception as e:
        # Advisory or not, a lint that crashes has to say so: swallowed, a
        # broken lint and a clean part printed exactly the same thing.
        print(f"  lint: could not run — {type(e).__name__}: {e}")

    r = subprocess.run(cmd, capture_output=True, text=True)
    # OpenSCAD reports geometry problems on stderr while still exiting 0, and
    # those are the main early signal that a model is malformed — but it also
    # prints cache statistics and every echo() in the file, which drown them.
    fatal = []
    for line in r.stderr.splitlines():
        # Match "ERROR:" / "WARNING:" specifically — a bare substring test also
        # catches OpenSCAD's own "Status: NoError" success line.
        if any(k in line.upper() for k in ("ERROR:", "WARNING:")):
            print(f"  openscad: {line.strip()}")
            if any(f in line for f in OPENSCAD_FATAL_WARNINGS):
                fatal.append(line.strip())
    if r.returncode != 0:
        raise SystemExit(f"openscad failed (exit {r.returncode})")
    if fatal:
        raise SystemExit(
            "openscad exited 0 but the model is not what the source says:\n  "
            + "\n  ".join(fatal)
            + "\n\nThese are fatal because they produce geometry that still "
              "passes every downstream check. An undefined variable silently "
              "evaluates to undef, so a feature derived from it collapses to "
              "nothing while the mesh stays watertight and on-spec — which is "
              "exactly how jot_holder shipped two wheel dishes as one.")


def _build_python(src: Path, stl: Path) -> None:
    env = dict(os.environ)
    env["PRINTCAD_OUT"] = str(stl.with_suffix(""))
    env["PYTHONPATH"] = str(PROJ / "lib") + os.pathsep + env.get("PYTHONPATH", "")
    r = subprocess.run([sys.executable, str(src)], env=env, cwd=str(src.parent))
    if r.returncode != 0:
        raise SystemExit(f"part script failed (exit {r.returncode})")

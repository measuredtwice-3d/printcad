"""printcad entry point — see ./cad --help."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

PROJ = Path(__file__).resolve().parent.parent

import build as build_mod  # noqa: E402  (after the sys.path insert above)

# Subcommands that live in their own module. Each exposes
#   add_parser(sub) -> str   (registers its argparse subparser, returns the command name)
#   run(args) -> int
# so a new tool is one file, and a missing one is simply absent from --help.
EXTENSION_MODULES = ("scaffold", "probe", "trace", "fins", "web", "doctor", "flush", "makerworld")


def _spec(name: str) -> dict | None:
    f = build_mod.PARTS / name / "spec.json"
    if not f.exists():
        return None
    spec = json.loads(f.read_text())
    # A fits block may name a measured object ("object": "@object.json")
    # instead of restating its numbers; objectfile expands it here so the
    # checker only ever sees a full profile.
    try:
        import objectfile
    except ImportError:
        return spec
    return objectfile.expand_spec(name, spec)


def _built_output(name: str) -> Path:
    """The file to check/view. Every part builds to out/<name>/<name>.3mf — it carries
    the print settings as well as the geometry (lib/print_profile.py), and for
    a multi-object part it is also what keeps the objects independent so
    _inspect_multi's per-object integrity checks still apply.

    An out/ directory built before the rename (part.3mf) or before the switch
    to 3MF (part.stl) keeps working until it is rebuilt: see build.built().
    With nothing built, this is the path a build would write."""
    return build_mod.built(name) or build_mod.output(name)


def cmd_build(name: str) -> Path:
    import build as build_mod

    return build_mod.build(name)


def run_check(name: str, out: Path | None = None):
    """Inspect a built part and write out/<name>/report.json. Returns the
    Report, so a caller that wants the numbers (the sweep) does not have to
    scrape the text cmd_check prints."""
    import inspect_mesh

    out = out or _built_output(name)
    if not out.exists():
        raise SystemExit(f"no build output at {out} — run './cad build {name}' first")

    from timing import stage

    with stage("inspect"):
        report = inspect_mesh.inspect(out, _spec(name))
    inspect_mesh.check_support_agreement(report, out, name)
    inspect_mesh.check_brim(report, out, name)
    inspect_mesh.check_petg_interface(report, out, name)
    import colours

    with stage("colours"):
        colours.check(report, out, name)
    if out.suffix == ".3mf":
        import version

        version.check_tested_studio(report, out)
    try:
        import gauge_rules
    except ImportError:
        pass
    else:
        gauge_rules.check(name, report)

    report_path = out.parent / "report.json"
    report_path.write_text(json.dumps({"status": report.worst, "checks": report.checks,
                               "metrics": report.metrics}, indent=2))
    return report


def cmd_check(name: str, out: Path | None = None) -> str:
    import inspect_mesh

    out = out or _built_output(name)
    report = run_check(name, out)
    print(inspect_mesh.render_text(name, report))
    print(f"\n  wrote {out.parent / 'report.json'}")
    return report.worst


def cmd_view(name: str, out: Path | None = None) -> Path:
    import render as render_mod

    out = out or _built_output(name)
    if not out.exists():
        raise SystemExit(f"no build output at {out} — run './cad build {name}' first")
    png = render_mod.render(out, out.parent / "views.png")
    print(f"  wrote {png}")
    return png


def cmd_show(args) -> None:
    import show as show_mod

    show_mod.show(
        args.part,
        detail=args.detail,
        deviation=args.deviation,
        draft=args.draft,
        section_arg=args.section,
        crop_arg=args.crop,
        view=args.view,
        screenshot=args.screenshot,
        render_to=args.render,
        clear=args.clear,
    )


def cmd_check_ref(path: Path) -> str:
    import import_ref

    ok, message = import_ref.check_watertight(path)
    print(("  ok  " if ok else "  FAIL") + "  " + message)
    return "pass" if ok else "fail"


def cmd_list() -> None:
    parts = sorted(p for p in build_mod.PARTS.iterdir() if p.is_dir())
    if not parts:
        print("no parts yet — make one under parts/<name>/")
        return
    for p in parts:
        if build_mod.is_reference(p.name):
            # Not a part: meshes other parts remix from. Say so, rather than
            # showing it as a part with a missing source.
            print(f"  {p.name:<28} {'reference':<12} -")
            continue
        if (p / "part.py").exists():
            src = "part.py"
        elif (p / "part.scad").exists():
            src = "part.scad"
        elif (p / "part.json").exists():
            # A part may BE a library file plus parameters, or a list of
            # objects, with no local source. Those build fine and were being
            # reported as having none.
            cfg = build_mod.config_of(p.name)
            src = "objects" if cfg.get("objects") else "part.json"
        else:
            src = "?? no source"
        built = _built_output(p.name).exists()
        print(f"  {p.name:<28} {src:<12} {'built' if built else '-'}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="cad", description=__doc__)
    ap.add_argument("--timing", action="store_true",
                    help="report where the seconds went (also PRINTCAD_TIMING=1)")
    ap.add_argument("--version", action="store_true",
                    help="printcad version and commit, and the Bambu Studio it drives")
    sub = ap.add_subparsers(dest="cmd")

    for name, help_text in [
        ("build", "source -> STL"),
        ("check", "measure the STL and report printability"),
        ("view", "render a 4-view PNG contact sheet"),
        ("all", "build, then check, then view"),
    ]:
        p = sub.add_parser(name, help=help_text)
        p.add_argument("part")

    sp = sub.add_parser(
        "show",
        help="push a part to the OCP CAD Viewer at high resolution, optionally "
             "sectioned or cropped to one feature",
    )
    sp.add_argument("part")
    sp.add_argument("--detail", type=float, metavar="MM",
                    help="target chordal error in mm (default 0.01)")
    sp.add_argument("--deviation", type=float,
                    help="raw ocp_vscode deviation; overrides --detail")
    sp.add_argument("--draft", action="store_true",
                    help="coarse and fast, for a mesh heavy enough to lag the panel")
    sp.add_argument("--section", metavar="AXIS=VAL[:low|high]",
                    help="cut in geometry, e.g. z=12 keeps everything below z=12")
    sp.add_argument("--crop", metavar="X0,Y0,Z0,X1,Y1,Z1",
                    help="keep only what is inside this box")
    sp.add_argument("--view", default="keep",
                    help="camera: keep (default), iso, top, bottom, front, rear, left, right")
    sp.add_argument("--screenshot", metavar="PNG",
                    help="save what the panel is showing (relative paths land in out/<part>/)")
    sp.add_argument("--render", metavar="PNG",
                    help="contact-sheet the sectioned shape; works with no panel open")
    sp.add_argument("--clear", action="store_true",
                    help="empty the viewer first, so nothing stale is left in the tree")

    cr = sub.add_parser(
        "check-ref",
        help="check a reference mesh (a model being remixed) is watertight before importing it",
    )
    cr.add_argument("path", type=Path, help="path to the reference .stl/.3mf/.step")
    cr.add_argument("--emit", action="store_true",
                    help="print a ref_bounds.scad for the mesh (exact bounds, reference() module)")

    sw = sub.add_parser(
        "sweep",
        help="check every part (optionally rebuilding first) and diff the result "
             "against tests/baseline.json — how a new check or a lib change is "
             "applied to every existing part in one command",
    )
    sw.add_argument("--build", action="store_true", help="rebuild each part before checking")
    sw.add_argument("--parts", metavar="A,B,...", help="only these parts")
    sw.add_argument("--baseline", action="store_true",
                    help="record this run as the new baseline instead of diffing")
    sw.add_argument("--baseline-file", metavar="JSON", help=argparse.SUPPRESS)

    sub.add_parser("list", help="list parts")
    sub.add_parser("test", help="run the checker's own regression tests")

    import importlib

    extensions = {}
    for modname in EXTENSION_MODULES:
        try:
            mod = importlib.import_module(modname)
        except ImportError:
            continue
        # lib/trace.py predates the hook (it shadows the stdlib module of the
        # same name); a module without add_parser is simply not a subcommand.
        if hasattr(mod, "add_parser") and hasattr(mod, "run"):
            extensions[mod.add_parser(sub)] = mod

    args = ap.parse_args(argv)
    args._extensions = extensions
    if args.timing:
        import os

        os.environ["PRINTCAD_TIMING"] = "1"

    import timing

    try:
        return _dispatch(ap, args)
    finally:
        timing.report()


def _dispatch(ap: argparse.ArgumentParser, args: argparse.Namespace) -> int:
    from timing import stage

    if getattr(args, "version", False):
        import version

        print("\n".join(version.version_report()))
        return 0
    if args.cmd in (None, "list"):
        if args.cmd is None:
            ap.print_help()
            print()
        cmd_list()
        return 0

    if args.cmd == "test":
        import subprocess
        return subprocess.call(
            [sys.executable, "-m", "pytest", str(PROJ / "tests"), "-q"])

    if args.cmd == "build":
        cmd_build(args.part)
        return 0
    if args.cmd == "check":
        return 0 if cmd_check(args.part) != "fail" else 1
    if args.cmd == "view":
        with stage("render views.png"):
            cmd_view(args.part)
        return 0
    if args.cmd == "show":
        cmd_show(args)
        return 0
    if args.cmd == "check-ref":
        if getattr(args, "emit", False):
            import import_ref

            print(import_ref.emit_bounds(args.path))
            return 0
        return 0 if cmd_check_ref(args.path) != "fail" else 1
    if args.cmd in args._extensions:
        return args._extensions[args.cmd].run(args)
    if args.cmd == "sweep":
        import sweep

        return sweep.run(args)
    if args.cmd == "all":
        cmd_build(args.part)
        status = cmd_check(args.part)
        with stage("render views.png"):
            cmd_view(args.part)
        return 0 if status != "fail" else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""./cad doctor: is everything printcad needs here, and what fixes what isn't.

One line per dependency: ok / WARN / MISS, what it is needed for, and the
exact command that fixes it. Exits 1 while anything REQUIRED is missing (the
things without which nothing builds), so a person or an AI agent can run
setup, then doctor, fix what it says, and repeat until it exits 0.

This list is the source of truth for the README's Requirements, SETUP.md and
AGENTS.md: when a dependency is added, it is added here first.
"""

from __future__ import annotations

import importlib.metadata
import os
import platform
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

PROJ = Path(__file__).resolve().parent.parent
OK, WARN, MISS = "ok", "WARN", "MISS"

APT_LIBS = ("libgl1", "libglu1-mesa", "libfontconfig1", "fonts-dejavu-core")
STUDIO_APT = "libwebkit2gtk-4.1-0"     # the Linux Studio links it even headless
PY_PACKAGES = ("build123d", "trimesh", "vtk", "numpy", "lxml", "matplotlib")
NODE_MIN = 14                           # the fin engine uses ES modules, ?? and ?.


@dataclass
class Result:
    name: str
    status: str
    detail: str
    needed_for: str
    fix: str = ""
    required: bool = False


def _run(cmd: list[str], timeout: float = 30, cwd: str | None = None) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _dpkg_missing(pkgs) -> list[str]:
    if not shutil.which("dpkg"):
        return []
    return [p for p in pkgs if (r := _run(["dpkg", "-s", p])) is None or r.returncode != 0]


def check_platform() -> Result:
    arch = platform.machine()
    wsl = "microsoft" in Path("/proc/version").read_text().lower() if Path("/proc/version").exists() else False
    system = platform.system()
    where = f"{system} {arch}" + (" (WSL)" if wsl else "")
    if system != "Linux":
        return Result("platform", WARN, where, "everything",
                      "setup.sh and the Linux Studio are Linux-only; building and checking "
                      "may work elsewhere, untested")
    if arch != "x86_64":
        return Result("platform", WARN, where, "OpenSCAD and Bambu Studio AppImages",
                      "both AppImages are x86_64 only; install them another way")
    return Result("platform", OK, where, "everything")


def check_python() -> Result:
    versions, missing = [], []
    for p in PY_PACKAGES:
        try:
            versions.append(f"{p} {importlib.metadata.version(p)}")
        except importlib.metadata.PackageNotFoundError:
            missing.append(p)
    if missing:
        return Result("python env", MISS, "missing: " + ", ".join(missing),
                      "build, check, render", "./setup.sh   (or: uv sync)", required=True)
    return Result("python env", OK, ", ".join(versions[:3]), "build, check, render")


def check_apt() -> Result:
    missing = _dpkg_missing(APT_LIBS)
    if missing:
        return Result("system libraries", MISS, "missing: " + " ".join(missing),
                      "render, OpenSCAD, text",
                      "sudo apt-get install -y " + " ".join(missing), required=True)
    return Result("system libraries", OK, " ".join(APT_LIBS), "render, OpenSCAD, text")


def check_openscad() -> Result:
    import scad_exe
    exe, manifold = scad_exe.find_openscad()
    if not exe:
        return Result("OpenSCAD", MISS, "not on PATH", "every .scad part", "./setup.sh", required=True)
    r = _run([exe, "--version"])
    v = ((r.stdout or r.stderr).strip().splitlines() or ["?"])[0] if r else "?"
    if not manifold:
        return Result("OpenSCAD", WARN, f"{v} at {exe}, no manifold backend (slow builds)",
                      "every .scad part", "./setup.sh, or set PRINTCAD_OPENSCAD")
    return Result("OpenSCAD", OK, f"{v} at {exe}", "every .scad part")


def check_bosl2() -> Result:
    d = Path.home() / ".local" / "share" / "OpenSCAD" / "libraries" / "BOSL2"
    if not (d / "std.scad").exists():
        return Result("BOSL2", MISS, f"not at {d}", ".scad parts that use BOSL2", "./setup.sh",
                      required=True)
    return Result("BOSL2", OK, str(d), ".scad parts that use BOSL2")


def check_gridfinity() -> Result:
    f = PROJ / "libs" / "gridfinity-rebuilt" / "gridfinity-rebuilt-bins.scad"
    if not f.exists():
        return Result("gridfinity submodule", MISS, "libs/gridfinity-rebuilt is empty",
                      "gridfinity parts", "git submodule update --init --recursive")
    return Result("gridfinity submodule", OK, "libs/gridfinity-rebuilt", "gridfinity parts")


def check_studio() -> list[Result]:
    import print_profile
    import version

    need = "3MF print settings, colour slicing"
    out = []
    s = print_profile.find_studio()
    engines = print_profile._linux_engines()
    win = (print_profile.WIN_STUDIO / "bambu-studio.exe").exists()
    winver = print_profile.windows_studio_version() if win else None

    if s is None:
        out.append(Result("Bambu Studio", WARN, "none found: 3MFs carry geometry only", need,
                          "./setup.sh installs the Linux engine; or install Bambu Studio on "
                          "Windows (WSL) and re-run setup.sh"))
        return out
    tested = version.is_tested_studio(s.version)
    detail = f"{s.version or 'unknown version'} ({s.kind}) at {s.root}"
    if not tested:
        out.append(Result("Bambu Studio", WARN, detail + ", NOT a tested version", need,
                          "works, but its settings may differ: tested are "
                          + ", ".join(version.TESTED_STUDIO) + " (STUDIO-VERSIONS.md)"))
    else:
        out.append(Result("Bambu Studio", OK, detail + ", tested", need))
    if win and winver and winver not in engines:
        out.append(Result("Linux Studio engine", WARN,
                          f"none for Windows Studio {winver}: driving Windows through cmd.exe",
                          "faster, sturdier profile export and slicing",
                          "./setup.sh   (fetches the matching Linux engine)"))
    if s.kind == "linux":
        missing = _dpkg_missing([STUDIO_APT])
        import tempfile

        # Studio writes result.json into its working directory; keep it out of the repo.
        with tempfile.TemporaryDirectory() as td:
            r = _run([str(s.root / "AppRun"), "--help"], timeout=60, cwd=td)
        if missing or r is None or r.returncode != 0:
            out.append(Result("Linux Studio engine runs", MISS,
                              ("missing " + " ".join(missing)) if missing else "AppRun --help failed",
                              need, f"sudo apt-get install -y {STUDIO_APT}"))
        else:
            out.append(Result("Linux Studio engine runs", OK, "headless --help", need))
    if s.kind == "windows":
        try:
            print_profile._win_visible_tmp()
            out.append(Result("Windows temp dir", OK, "writable", need))
        except print_profile.ProfileUnavailable as e:
            out.append(Result("Windows temp dir", MISS, str(e), need, "set WIN_USER to your Windows user"))
    conf = print_profile.studio_conf()
    if win:
        if conf is None:
            out.append(Result("BambuStudio.conf", WARN, "not found: hotend assumed Standard",
                              "Standard/High Flow hotend", "run Windows Studio once, or set WIN_USER"))
        else:
            hot = print_profile.nozzle_volume_type(print_profile.PRINTER_SETTINGS_ID)
            out.append(Result("BambuStudio.conf", OK, f"0.4 nozzle hotend: {hot}",
                              "Standard/High Flow hotend"))
    return out


def check_node() -> Result:
    exe = shutil.which("node")
    if not exe:
        return Result("Node.js", WARN, "not installed", "./cad fins only",
                      f"Node.js {NODE_MIN}+: sudo apt-get install -y nodejs (Ubuntu 24.04+), "
                      "or https://nodejs.org / nvm on 22.04")
    r = _run([exe, "--version"])
    v = (r.stdout.strip() if r else "") or "?"
    try:
        major = int(v.lstrip("v").split(".")[0])
    except ValueError:
        major = 0
    if major < NODE_MIN:
        return Result("Node.js", WARN, f"{v} is older than {NODE_MIN}", "./cad fins only",
                      "install a newer Node.js (https://nodejs.org, or nvm)")
    return Result("Node.js", OK, v, "./cad fins only")


def check_claude() -> Result:
    if shutil.which("claude"):
        return Result("Claude Code", OK, "claude on PATH", "the agent loop")
    return Result("Claude Code", WARN, "claude not on PATH", "the agent loop",
                  "https://claude.com/claude-code (or use the VS Code extension)")


def check_guard() -> Result:
    hooks = _run(["git", "-C", str(PROJ), "config", "core.hooksPath"])
    on = hooks is not None and hooks.stdout.strip() == ".githooks"
    deny = Path.home() / ".config" / "printcad-guard" / "denylist.txt"
    if not on:
        return Result("publish guard", WARN, "commit hooks off", "publishing a fork safely",
                      "git config core.hooksPath .githooks")
    if not deny.exists():
        return Result("publish guard", WARN, "hooks on, no personal denylist",
                      "publishing a fork safely", f"one term per line in {deny}")
    return Result("publish guard", OK, "hooks on, denylist present", "publishing a fork safely")


CHECKS = (check_platform, check_python, check_apt, check_openscad, check_bosl2,
          check_gridfinity, check_studio, check_node, check_claude, check_guard)


def collect() -> list[Result]:
    out = []
    for c in CHECKS:
        r = c()
        out.extend(r if isinstance(r, list) else [r])
    return out


def report(results: list[Result]) -> int:
    import version

    print(version.build_stamp() + " — doctor")
    width = max(len(r.name) for r in results)
    for r in results:
        tag = {OK: "ok  ", WARN: "WARN", MISS: "MISS"}[r.status]
        print(f"  [{tag}] {r.name:<{width}}  {r.detail}   ({r.needed_for})")
        if r.fix and r.status != OK:
            print(f"         {'':<{width}}  fix: {r.fix}")
    blocking = [r for r in results if r.status == MISS and r.required]
    if blocking:
        print(f"\n{len(blocking)} required item(s) missing: fix them and run ./cad doctor again.")
        return 1
    warns = sum(r.status != OK for r in results)
    print("\nReady." + (f" {warns} optional item(s) above would add more." if warns else ""))
    return 0


def add_parser(sub) -> str:
    sub.add_parser("doctor", help="check every dependency, say what each is for and how to fix it")
    return "doctor"


def run(args) -> int:
    return report(collect())

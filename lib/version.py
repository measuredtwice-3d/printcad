"""Which printcad this is, and which Bambu Studio versions it is tested on.

One version number, in pyproject.toml, shared by the private repo and
printcad-public (SemVer: 0.MINOR for features or changed file formats,
0.x.PATCH for fixes). Releases are tagged vX.Y.Z; CHANGELOG.md says what each
one changed and which Studio it was tested with.
"""

from __future__ import annotations

import subprocess
import tomllib
from functools import lru_cache
from pathlib import Path

PROJ = Path(__file__).resolve().parent.parent

# Bambu Studio versions printcad is tested on (the app version Studio reports,
# e.g. in BambuStudio.conf). Add one only after the upgrade check in the
# print-settings skill's studio-upgrades.md has passed; STUDIO-VERSIONS.md
# records what each one changed. Newest last.
TESTED_STUDIO = ("02.09.02.65",)


@lru_cache(maxsize=1)
def printcad_version() -> str:
    try:
        return tomllib.loads((PROJ / "pyproject.toml").read_text())["project"]["version"]
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        return "unknown"


@lru_cache(maxsize=1)
def git_describe() -> str | None:
    """The exact commit: a tag if one is on it, else the short hash; -dirty if edited."""
    try:
        r = subprocess.run(["git", "-C", str(PROJ), "describe", "--always", "--dirty", "--tags"],
                           capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    return r.stdout.strip() or None


def build_stamp() -> str:
    """What built a file: 'printcad 0.1.0 (caafc8a)'. Written into every 3MF."""
    d = git_describe()
    return f"printcad {printcad_version()}" + (f" ({d})" if d else "")


STAMP_MEMBER = "Metadata/printcad.json"


def stamp_3mf(threemf: Path) -> None:
    """Record what built a 3MF, in its own member: Metadata/printcad.json.

    Not in project_settings.config, which is Studio's and from which printcad's
    own _printcad keys are kept out; Studio ignores members it doesn't know.
    The colour check's slice cache leaves this member out of its hash, so a new
    commit alone doesn't force every colour part to be re-sliced.
    """
    import json
    import zipfile

    import print_profile

    s = print_profile.find_studio()
    stamp = {"built_by": build_stamp(), "printcad": printcad_version(),
             "commit": git_describe(),
             "studio": {"version": s.version, "kind": s.kind} if s else None}
    with zipfile.ZipFile(threemf) as z:
        members = {n: z.read(n) for n in z.namelist() if n != STAMP_MEMBER}
    members[STAMP_MEMBER] = json.dumps(stamp, indent=2).encode("utf-8")
    tmp = threemf.with_suffix(".3mf.tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for n, data in members.items():
            z.writestr(n, data)
    tmp.replace(threemf)


def read_stamp(threemf: Path) -> dict | None:
    import json
    import zipfile

    try:
        with zipfile.ZipFile(threemf) as z:
            return json.loads(z.read(STAMP_MEMBER))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return None


def content_hash(threemf: Path) -> str:
    """sha256 of a 3MF's members, leaving out the build stamp."""
    import hashlib
    import zipfile

    h = hashlib.sha256()
    with zipfile.ZipFile(threemf) as z:
        for n in sorted(z.namelist()):
            if n != STAMP_MEMBER:
                h.update(n.encode())
                h.update(z.read(n))
    return h.hexdigest()


def is_tested_studio(version: str | None) -> bool:
    return version in TESTED_STUDIO


def check_tested_studio(report, threemf: Path) -> None:
    """WARN when a 3MF's settings came from a Studio version printcad isn't tested on.

    Silent when the file has no settings (no Studio) or a tested one, so a
    normal report gains no line. The version is the file's own: the Studio
    that exported its settings, whatever is installed now.
    """
    import json
    import zipfile

    import inspect_mesh

    try:
        with zipfile.ZipFile(threemf) as z:
            v = json.loads(z.read("Metadata/project_settings.config")).get("version")
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return
    if v and not is_tested_studio(v):
        report.check("studio version", inspect_mesh.WARN,
                     f"settings exported by Bambu Studio {v}, which printcad is not tested on "
                     f"(tested: {', '.join(TESTED_STUDIO)}): list lengths, per-filament keys "
                     "or defaults may differ unchecked; see STUDIO-VERSIONS.md")


def version_report() -> list[str]:
    """Lines for ./cad --version and the head of ./cad doctor."""
    import print_profile

    lines = [build_stamp()]
    s = print_profile.find_studio()
    if s is None:
        lines.append("Bambu Studio: none found (3MFs carry geometry only)")
    else:
        tested = "tested" if is_tested_studio(s.version) else "NOT TESTED"
        lines.append(f"Bambu Studio: {s.version or 'unknown version'} ({s.kind}, {tested}) at {s.root}")
    lines.append("tested Studio versions: " + ", ".join(TESTED_STUDIO))
    return lines

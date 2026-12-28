"""Bambu P2S print settings, written into the 3MF alongside the geometry.

A 3MF is a ZIP, and Bambu Studio keeps a complete slicer profile inside it at
``Metadata/project_settings.config`` — a flat JSON object, every value a string
or list-of-strings. Writing that ourselves means a part arrives in Bambu Studio
with layer height, walls, infill and supports already set, instead of relying on
whoever slices it to remember what the part needed.

Four things about this were established by experiment rather than assumption,
and all four are easy to get wrong:

1. **The settings only load if the model file says it is a Bambu project.**
   Dropping ``project_settings.config`` into a 3MF written by trimesh does
   nothing at all — Studio reads it back as ``printer_model=""`` with no error
   and no warning. What gates it is the root ``3D/3dmodel.model`` declaring the
   BambuStudio XML namespace plus ``Application`` and ``BambuStudio:3mfVersion``
   metadata (see ``_bambu_ify``). Tested A/B: namespace+metadata alone is
   sufficient, and ``model_settings.config`` alone is not — that file is about
   plates and extruder assignment, not about whether settings load.

2. **The full profile has to come from Bambu Studio itself.** Roughly 111 of the
   keys Studio writes are compiled-in defaults that appear in no profile JSON on
   disk, so flattening the profile inheritance chain by hand produces a
   plausible-looking file that is missing them (and carries 176 keys Studio never
   writes). ``bambu-studio.exe --export-settings`` resolves the real thing.

3. **That export reads only the preset file it is handed, not what the file
   ``inherits``.** Everything Bambu sets lower down comes back as a compiled-in
   default, and looks plausible. It was patched a value at a time (elephant
   foot, the bed, filament values, the 0.2 nozzle) until 2026-12-28, when
   about 40 process keys turned out to be wrong in every 0.4 part: 0.4 mm lines for Bambu's 0.42 and 0.45, a 0.6 mm
   top for 1.0. ``_apply_bases`` and ``_apply_presets`` now lay the whole of
   each chain over the export. tests/test_bambu_presets.py holds the result to
   a project saved by Studio itself.

4. **The process must NOT be named after a stock preset.** Studio resolves
   ``print_settings_id`` against its installed presets, and on a match it loads
   that preset's values and silently discards the file's own. Tested A/B with
   identical settings: under ``0.12mm High Quality @BBL P2S`` the part opened
   with Classic walls and no ironing; under the same name plus
   ``PRESET_SUFFIX`` it opened with Arachne and ironing exactly as written.
   The suffix is what makes the file authoritative rather than advisory.

Everything is cached at ``out/.profiles/`` so the (slow) Studio round trip runs
once per printer/process/filament combination rather than once per build.
"""

from __future__ import annotations

import hashlib
import glob
import json
import os
import re
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

PROJ = Path(__file__).resolve().parent.parent
CACHE = PROJ / "out" / ".profiles"

# --- the machine -----------------------------------------------------------
# Exact strings, as they appear in Bambu Studio's own profile files. These are
# matched character-for-character by Studio; a near-miss silently falls back to
# a default profile rather than reporting a problem, so they are not guesses --
# they come from resources/profiles/BBL/machine/Bambu Lab P2S*.json.
PRINTER_SETTINGS_ID = "Bambu Lab P2S 0.4 nozzle"
DEFAULT_PROCESS = "0.20mm Standard @BBL P2S"
DEFAULT_FILAMENT = "Bambu PLA Basic @BBL P2S"

# One machine preset per nozzle; print.json's "nozzle" picks it (print_intent).
PRINTERS = {0.4: PRINTER_SETTINGS_ID, 0.2: "Bambu Lab P2S 0.2 nozzle"}

# Printers a file can be written for. Parts are designed and checked for the
# P2S; the P1S is for sharing (./cad makerworld).
MODELS = ("P2S", "P1S")

# Appended to the process name so Studio cannot match it to an installed stock
# preset. See where it is used for why that matters.
#
# The words are free; only that a suffix exists matters. It is visible to
# anyone who opens the 3MF, so PRINTCAD_PRESET_SUFFIX lets a file you publish
# elsewhere carry a neutral name instead of naming the tool that made it.
DEFAULT_PRESET_SUFFIX = " - printcad"


def _preset_suffix() -> str:
    """" - printcad" unless PRINTCAD_PRESET_SUFFIX names another, e.g.
    PRINTCAD_PRESET_SUFFIX="- custom" gives "0.20mm Standard @BBL P2S - custom".
    """
    raw = os.environ.get("PRINTCAD_PRESET_SUFFIX", "").strip()
    return f" {raw}" if raw else DEFAULT_PRESET_SUFFIX


PRESET_SUFFIX = _preset_suffix()

# Bambu's own value for every P2S process, lost by --export-settings.
P2S_ELEFANT_FOOT = "0.15"

# The P2S bed. printable_area is a polygon, not a size, in Studio's format.
P2S_PRINTABLE_AREA = ["0x0", "256x0", "256x256", "0x256"]
P2S_PRINTABLE_HEIGHT = "256"

# Bambu Lab P2S.json declares default_bed_type "Textured PEI Plate" and lists
# "Cool Plate" under not_support_bed_type -- the P2S cannot use a Cool Plate.
P2S_BED_TYPE = "Textured PEI Plate"

WIN_STUDIO = Path("/mnt/c/Program Files/Bambu Studio")
# Bambu Studio's Linux AppImages, extracted to <here>/bambustudio-<version>
# (setup.sh does it; so does scripts/studio-watch.sh fetch).
LINUX_STUDIO_DIR = Path.home() / ".local" / "opt"


class ProfileUnavailable(RuntimeError):
    """Bambu Studio could not be driven to produce a profile.

    Raised rather than falling back to a hand-built profile: a silently wrong
    profile is worse than no profile, since it would reach the slicer looking
    authoritative. Callers downgrade to a plain geometry 3MF and say so.
    """


@dataclass(frozen=True)
class Studio:
    """A Bambu Studio printcad can drive from its command line.

    ``kind`` is "linux" (an extracted AppImage, run directly, headless) or
    "windows" (bambu-studio.exe reached from WSL through cmd.exe and a .bat).
    Both lay out resources/profiles/BBL the same way.
    """
    root: Path
    kind: str
    version: str | None = None


def _linux_engines() -> dict[str, Path]:
    """Extracted Linux Studios by version ("02.09.02.65" -> its directory)."""
    out = {}
    for d in sorted(LINUX_STUDIO_DIR.glob("bambustudio-*")):
        if (d / "AppRun").exists() and (d / "resources" / "profiles" / "BBL").is_dir():
            out[d.name.split("-", 1)[1]] = d
    return out


def windows_studio_version() -> str | None:
    """The version of the Windows Studio, from its own BambuStudio.conf."""
    conf = studio_conf()
    if conf is None:
        return None
    try:
        return read_studio_conf(conf).get("app", {}).get("version")
    except (OSError, ValueError):
        return None


def _studio_at(p: Path) -> Studio | None:
    if (p / "AppRun").exists():
        name = p.name
        return Studio(p, "linux", name.split("-", 1)[1] if name.startswith("bambustudio-") else None)
    if (p / "bambu-studio.exe").exists():
        return Studio(p, "windows", None)
    return None


def find_studio() -> Studio | None:
    """The Bambu Studio printcad drives, or None if there is none.

    The Linux engine is preferred: it runs headless in WSL or on any Linux,
    with no cmd.exe, .bat or Windows temp directory between it and printcad
    (every one of those has broken a build). But a 3MF should come from the
    same Studio version the user opens it in, so beside a Windows Studio the
    Linux engine is used only when its version matches; otherwise Windows is.
    With no Windows Studio, the newest Linux engine.

    PRINTCAD_BAMBU_STUDIO names a Studio directory of either kind outright;
    PRINTCAD_STUDIO_ENGINE=linux|windows picks the kind.
    """
    env = os.environ.get("PRINTCAD_BAMBU_STUDIO")
    if env:
        return _studio_at(Path(env))
    want = os.environ.get("PRINTCAD_STUDIO_ENGINE", "").strip().lower()
    engines = _linux_engines() if want != "windows" else {}
    win = want != "linux" and (WIN_STUDIO / "bambu-studio.exe").exists()
    winver = windows_studio_version() if win else None
    if engines:
        if winver in engines:
            return Studio(engines[winver], "linux", winver)
        if not win:
            v = max(engines)   # zero-padded "02.09.02.65": string order is version order
            return Studio(engines[v], "linux", v)
    if win:
        return Studio(WIN_STUDIO, "windows", winver)
    return None


def studio_root() -> Path | None:
    """The driven Studio's directory, or None if there is none (see find_studio)."""
    s = find_studio()
    return s.root if s else None


def studio_path(p: Path, studio: Studio | None = None) -> str:
    """A path as the driven Studio needs it on its command line."""
    studio = studio or find_studio()
    return _win_path(p) if studio and studio.kind == "windows" else str(p)


def studio_workdir(studio: Studio | None = None) -> str:
    """A scratch directory the driven Studio can read and write."""
    studio = studio or find_studio()
    if studio and studio.kind == "windows":
        return _win_visible_tmp()
    d = Path(tempfile.gettempdir()) / "printcad"
    d.mkdir(parents=True, exist_ok=True)
    return str(d)


def profiles_dir() -> Path | None:
    root = studio_root()
    if root is None:
        return None
    d = root / "resources" / "profiles" / "BBL"
    return d if d.is_dir() else None


def studio_fingerprint() -> str:
    """A short string that changes when the installed Bambu Studio changes.

    The cached profile is only valid for the Studio that produced it: an update
    can change defaults, add keys, or rename a process profile, and a stale
    cache would keep feeding old settings into every build with nothing to
    show that anything was wrong. This is what makes the cache self-expiring
    rather than something to remember to clear.

    Two independent version numbers matter, and they move separately -- the
    application (bambu-studio.exe / BambuStudio.dll) and the bundled profile
    definitions (resources/profiles/BBL.json, whose "version" was 02.07.00.08
    while the app reported 02.07.01.62). Either changing invalidates a profile.

    Size and mtime stand in for hashing: BambuStudio.dll is ~100MB, far too
    slow to hash on every build, and an installer that rewrites it will change
    both. The profile bundle's declared version is read directly since it is
    small and is the more meaningful of the two.
    """
    found = find_studio()
    if found is None:
        studio = "no-studio"
    else:
        root = found.root
        # The kind is part of it: a Linux and a Windows Studio of one version
        # export the same settings, but nothing has proven that, so a switch
        # between them regenerates rather than trusts.
        parts: list[str] = [found.kind]
        rels = (("bin/bambu-studio",) if found.kind == "linux"
                else ("bambu-studio.exe", "BambuStudio.dll"))
        for rel in rels:
            f = root / rel
            try:
                st = f.stat()
                parts.append(f"{rel}:{st.st_size}:{int(st.st_mtime)}")
            except OSError:
                parts.append(f"{rel}:missing")

        bbl = root / "resources" / "profiles" / "BBL.json"
        try:
            parts.append("bbl:" + str(json.loads(bbl.read_text()).get("version")))
        except (OSError, json.JSONDecodeError):
            parts.append("bbl:unknown")
        studio = hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]

    # The cache is only as valid as the code that shaped it. Studio's export
    # is corrected and stamped by THIS module and print_intent.py, so an edit
    # to either -- a new key in _corrections, a changed preset -- must expire
    # every cached profile too. It did not, once: elefant_foot_compensation
    # was added to _corrections and the stale cache kept serving 0 until the
    # directory was deleted by hand.
    return f"{studio}+{_code_hash()}"


def _code_hash() -> str:
    """Short hash of the printcad source that shapes a profile."""
    h = hashlib.sha256()
    here = Path(__file__).resolve().parent
    for f in ("print_profile.py", "print_intent.py"):
        h.update((here / f).read_bytes())
    return h.hexdigest()[:12]


def _win_path(p: Path) -> str:
    """/mnt/c/... -> C:\\... , for handing a path to a Windows executable."""
    s = str(p)
    if s.startswith("/mnt/") and len(s) > 6 and s[6] == "/":
        return s[5].upper() + ":" + s[6:].replace("/", "\\")
    return s.replace("/", "\\")


def _run_studio(args: list[str], workdir: Path) -> subprocess.CompletedProcess:
    """Run the driven Studio's command line in ``workdir``.

    A Linux engine runs its AppRun directly, with DISPLAY and WAYLAND_DISPLAY
    removed: the CLI needs no display (proven 2026-12-16: export and colour
    slices matched Windows Studio to 0.04 g), and under WSLg a display would
    let it open windows. Paths in ``args`` must come from studio_path().

    On Windows, invoking the .exe directly from a WSL shell silently detaches: it returns
    immediately, writes nothing, and reports success. Passing the same command
    through ``cmd.exe /c`` inline fails to parse, because the paths contain
    spaces and the nested quoting does not survive. Writing a .bat into a
    Windows-visible directory and running that is what actually works.

    The .bat is named by its full Windows path, never its bare name: with
    ``NoDefaultCurrentDirectoryInExePath`` set (Claude Code on Windows sets
    it, and WSL passes it to cmd.exe), cmd does not look in the current
    directory, so a bare name was "not recognized" and every uncached
    profile silently became a geometry-only 3MF.
    """
    studio = find_studio()
    if studio is None:
        raise ProfileUnavailable(
            f"no Bambu Studio: neither a Linux engine in {LINUX_STUDIO_DIR}/bambustudio-* "
            f"nor Windows Studio at {WIN_STUDIO}")
    root = studio.root
    if studio.kind == "linux":
        env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
        return subprocess.run(
            [str(root / "AppRun"), *args],
            cwd=workdir, env=env, capture_output=True, text=True, timeout=600,
        )

    exe = _win_path(root / "bambu-studio.exe")
    bat = workdir / "_printcad_studio.bat"
    quoted = " ".join(f'"{a}"' if " " in a and not a.startswith('"') else a for a in args)
    bat.write_text(
        "@echo off\r\n"
        f'cd /d "{_win_path(workdir)}"\r\n'
        f'"{exe}" {quoted}\r\n'
        "echo EXITCODE=%ERRORLEVEL%\r\n"
    )
    return subprocess.run(
        ["cmd.exe", "/c", _win_path(bat)],
        cwd=workdir, capture_output=True, text=True, timeout=600,
    )


def _widen_filament_keys(cfg: dict, count: int) -> dict:
    """Give every per-filament key one entry per loaded filament.

    ``--export-settings`` with two filaments widens only the keys it resolves
    out of the filament profile chain -- ``filament_settings_id``,
    ``filament_flush_temp``, ``nozzle_temperature``, ``filament_retraction_length``,
    ``filament_self_index``. Everything else is a compiled-in default that
    comes back at length 1 however many filaments were loaded, exactly as
    ``printable_area`` comes back at 200x200 however big the bed is.

    Four of those short keys matter for a two-material print, and a slicer
    reading a one-entry list for a two-filament job either ignores the second
    slot or refuses the file:

    * ``filament_type`` -- ALSO WRONG, not merely short. Studio flattens it to
      ``["PLA"]`` even when slot 2 is PETG, though ``fdm_filament_pet`` plainly
      declares ``PETG`` in the inheritance chain the export walked. Anything
      deciding "is this a PETG interface" from the exported type reads a lie,
      which is why ``inspect_mesh`` reads ``filament_settings_id`` instead.
    * ``filament_map`` -- which AMS slot each filament is in. Unmapped slot 2
      cannot be loaded.
    * ``filament_colour`` -- one per slot, or Studio cannot draw the toolpath.
    * ``filament_is_support`` -- per-slot flag.

    The value for a padded slot is the last real one, except the four above
    which are filled from ``per_slot``.
    """
    cfg = dict(cfg)
    for key, values in per_slot_values(cfg, count).items():
        cfg[key] = values
    return cfg


# Distinct colours so a two-material plate is legible in Studio's preview.
SLOT_COLOURS = ["#00AE42", "#0078BF", "#F72323", "#FFD700"]


def per_slot_values(cfg: dict, count: int) -> dict:
    """The per-slot keys Studio leaves short, widened to ``count`` entries."""
    out: dict[str, list[str]] = {}
    ids = cfg.get("filament_settings_id") or []
    if not isinstance(ids, list):
        ids = [ids]

    # filament_type has to be re-derived rather than padded: the export's own
    # value is wrong for any slot that is not PLA.
    out["filament_type"] = [filament_type_of(ids[i] if i < len(ids) else "")
                            for i in range(count)]
    out["filament_map"] = [str(i + 1) for i in range(count)]
    out["filament_colour"] = [SLOT_COLOURS[i % len(SLOT_COLOURS)] for i in range(count)]
    out["filament_is_support"] = ["0"] * count
    return out


def preset_file(kind: str, name: str, prof: Path | None = None) -> Path | None:
    """A Bambu preset's file, or None. Third-party filaments (SUNLU, Polymaker,
    eSUN ...) sit in folders of their own below filament/.

    Pass ``prof`` when looking up many: finding it reads Studio's conf over
    /mnt/c, 9 ms a time, and a search through every process took 10 seconds.
    """
    prof = prof or profiles_dir()
    if prof is None:
        raise ProfileUnavailable("Bambu Studio profile directory not found")
    f = prof / kind / f"{name}.json"
    if f.exists():
        return f
    return next((prof / kind).rglob(f"{glob.escape(name)}.json"), None)


def preset_chain(kind: str, name: str, prof: Path | None = None) -> list[dict]:
    """A Bambu preset and everything it ``inherits``, the named one first.

    ``kind`` is the profile directory: "machine", "process" or "filament".
    """
    prof = prof or profiles_dir()
    chain, seen = [], set()
    cur = name
    while cur and cur not in seen:
        seen.add(cur)
        f = preset_file(kind, cur, prof)
        if f is None:
            if cur == name:
                raise ProfileUnavailable(f"no such Bambu {kind} profile: {name}")
            break
        d = json.loads(f.read_text())
        chain.append(d)
        cur = d.get("inherits")
    return chain


def filament_preset(name: str, prof: Path | None = None) -> dict:
    """A Bambu filament preset with its ``inherits`` chain resolved, child over parent.

    Studio's ``--export-settings`` resolves only a handful of keys per loaded
    filament (see ``_widen_filament_keys``); for a second preset that is not
    the first -- PLA Matte beside PLA Silk+ -- every other per-filament value
    comes back as slot 1's or as a compiled-in default. This reads the preset
    the way Studio's own loader does: the named JSON, then whatever it
    inherits, down to ``fdm_filament_common``.
    """
    out: dict = {}
    for d in reversed(preset_chain("filament", name, prof)):
        out.update(d)
    return out


def process_preset(name: str, prof: Path | None = None) -> dict:
    """A Bambu process preset with its ``inherits`` chain resolved, child over parent."""
    out: dict = {}
    for d in reversed(preset_chain("process", name, prof)):
        out.update(d)
    return out


def machine_preset(name: str) -> dict:
    """A Bambu printer preset with its ``inherits`` chain resolved, child over parent."""
    out: dict = {}
    for d in reversed(preset_chain("machine", name)):
        out.update(d)
    return out


def printer_preset(model: str, nozzle: float) -> str:
    """The machine preset for a printer and nozzle: "Bambu Lab P1S 0.4 nozzle"."""
    name = PRINTERS.get(nozzle) if model == "P2S" else f"Bambu Lab {model} {nozzle:g} nozzle"
    if model not in MODELS or name is None:
        raise ProfileUnavailable(f"no {model} machine preset for a {nozzle} mm nozzle")
    return name


def _made_for(preset: dict, printer: str) -> bool:
    return printer in (preset.get("compatible_printers") or [])


def process_on(name: str, printer: str) -> str:
    """The process `name` names, as Bambu ships it for `printer`.

    The P1S prints on the X1C's processes, and the two families differ in
    more than the suffix: the P2S's "0.24mm Standard" is "0.24mm Draft" there.
    So: the same label if there is one, else Bambu's plainest process of the
    same layer height.
    """
    want = process_preset(name)
    if _made_for(want, printer):
        return name
    label = name.split(" @")[0]
    found, prof = [], profiles_dir()
    for f in (prof / "process").glob("*mm *.json"):
        p = process_preset(f.stem, prof)
        if _made_for(p, printer) and float(p["layer_height"]) == float(want["layer_height"]):
            found.append(f.stem)
    if not found:
        raise ProfileUnavailable(f"Bambu ships no {want['layer_height']} mm process for {printer}")
    return min(found, key=lambda n: (n.split(" @")[0] != label, "Strength" in n,
                                     "High Quality" in n, n))


def filament_on(name: str, printer: str) -> str:
    """The filament `name` names, in the preset Bambu ships for `printer`.

    Bambu names a P1S filament "... @BBL P1S 0.4 nozzle", "... @BBL X1C" or
    with no printer at all, so the preset's own ``compatible_printers``
    decides, not its name.
    """
    if preset_file("filament", name) and _made_for(filament_preset(name), printer):
        return name
    label, prof = name.split(" @")[0], profiles_dir()
    found = sorted(
        f.stem for f in (prof / "filament").rglob(f"{glob.escape(label)}*.json")
        if f.stem.split(" @")[0] == label and _made_for(filament_preset(f.stem, prof), printer))
    if not found:
        raise ProfileUnavailable(f"Bambu ships no {label!r} preset for {printer}")
    return found[0]


def _nozzle_suffix(name: str) -> str:
    """" 0.2 nozzle" off the end of a preset name, or "" if it names none."""
    parts = name.rsplit(" ", 2)
    if len(parts) == 3 and parts[2] == "nozzle":
        try:
            float(parts[1])
            return f" {parts[1]} nozzle"
        except ValueError:
            pass
    return ""


def filament_for(name: str, nozzle: float) -> str:
    """The filament preset `name` names, in its variant for `nozzle`.

    Bambu ships one filament preset per nozzle: "Bambu PLA Matte @BBL P2S"
    is the 0.4, "... @BBL P2S 0.2 nozzle" the 0.2. They differ in more than
    the name -- the 0.2's flow ceiling is 2 mm3/s where the 0.4's is 22 -- so
    a part on a 0.2 nozzle loading a 0.4 preset asks the hotend for ten times
    what it can melt. A part names its filament once, nozzle-free, and this
    picks the variant; one that does not exist is refused, not substituted.
    """
    if abs(nozzle - 0.4) < 1e-6:
        return name
    want = f" {nozzle:g} nozzle"
    base = name[: len(name) - len(_nozzle_suffix(name))]
    variant = base + want
    if profiles_dir() is not None and preset_file("filament", variant) is None:
        raise ProfileUnavailable(
            f"no {nozzle:g} mm nozzle variant of filament {name!r} "
            f"(looked for {variant!r})")
    return variant


# A preset's own bookkeeping, not settings. The *_settings_id names and
# filament_type are written by _finalise from the preset names.
PRESET_META = frozenset({
    "name", "inherits", "from", "setting_id", "instantiation", "include", "type",
    "version", "description", "compatible_printers", "compatible_printers_condition",
    "compatible_prints", "compatible_prints_condition", "filament_id",
    "filament_settings_id", "filament_type", "print_settings_id",
    "printer_settings_id", "printer_model",
})


# Studio's own settings file. None: look for it under /mnt/c/Users (see
# studio_conf); tests point it at a file of their own.
STUDIO_CONF: Path | None = None
HIGH_FLOW, STANDARD = "High Flow", "Standard"


def _windows_users() -> list[Path]:
    """Windows profile folders as WSL sees them: $WIN_USER's first, then the rest."""
    users = Path("/mnt/c/Users")
    out = [users / os.environ["WIN_USER"]] if os.environ.get("WIN_USER") else []
    try:
        out += [p for p in sorted(users.iterdir())
                if p.name not in ("Default", "Default User", "Public", "All Users")]
    except OSError:
        pass
    return out


def studio_conf() -> Path | None:
    """BambuStudio.conf, Studio's record of the user's choices, or None."""
    if STUDIO_CONF is not None:
        return STUDIO_CONF
    for base in _windows_users():
        f = base / "AppData" / "Roaming" / "BambuStudio" / "BambuStudio.conf"
        if f.is_file():
            return f
    return None


def read_studio_conf(path: Path) -> dict:
    """BambuStudio.conf as a dict.

    It is JSON followed by a ``# MD5 checksum ...`` line, so a plain
    json.loads fails on every real file. Until 2026-12-16 that failure was
    swallowed and the hotend record was never actually read: the defaults
    just happened to match the printer it was written on.
    """
    text = "\n".join(l for l in path.read_text(encoding="utf-8").splitlines()
                     if not l.lstrip().startswith("#"))
    return json.loads(text)


def nozzle_volume_type(printer: str) -> str:
    """Standard or High Flow: the hotend this printer preset last had fitted.

    Studio remembers it per machine preset in BambuStudio.conf
    (``nozzle_volume_types``), from the printer's own report or the user's
    choice in the Prepare tab. printcad wrote Standard into every 3MF until
    2026-12-15, so on a P2S running High Flow each part opened asking for the
    wrong hotend. ``PRINTCAD_NOZZLE_VOLUME`` (``standard`` / ``high flow``)
    overrides the record. With no record, Standard: Studio's own assumption,
    and the only hotend Bambu makes for the 0.2 mm nozzle.
    """
    env = os.environ.get("PRINTCAD_NOZZLE_VOLUME", "").strip().lower()
    if env:
        return HIGH_FLOW if env.replace("_", " ").startswith("high") else STANDARD
    conf = studio_conf()
    if conf is not None:
        try:
            v = read_studio_conf(conf).get("nozzle_volume_types", {}).get(printer)
            if v in (HIGH_FLOW, STANDARD):
                return v
        except (OSError, ValueError):
            pass
    return STANDARD


def _select_volume_type(cfg: dict, filaments: list[str], volume: str) -> dict:
    """Label the profile for ``volume``'s hotend, with each filament's values for it.

    Bambu's P2S presets hold a pair wherever the hotends differ, Standard
    then High Flow (``fdm_filament_template_direct_dual``): PLA Basic melts
    21 mm3/s on Standard and 40 on High Flow, Matte also changes flow ratio
    and cut retraction. printcad keeps one entry per filament (Studio saves
    two, one per hotend) and says which hotend that entry is for in
    ``filament_extruder_variant``. Process speeds stay as Bambu's pairs and
    Studio picks the half for the hotend in ``nozzle_volume_type``.
    """
    variant = f"Direct Drive {volume}"
    cfg = dict(cfg)
    n = max(1, len(filaments))
    cfg["nozzle_volume_type"] = [volume]
    cfg["filament_extruder_variant"] = [variant] * n
    if volume == HIGH_FLOW:
        cfg["extruder_nozzle_stats"] = [f"{HIGH_FLOW}#1"]
        cfg = _apply_presets(cfg, filaments, variant)
    return cfg


def _included_variants(preset: dict) -> list[str]:
    """The hotend order a preset's pairs follow, from the template it ``include``s.

    Bambu's P2S filament presets don't say it themselves: the order lives in
    ``fdm_filament_template_direct_dual``, pulled in by ``include``, which
    ``filament_preset`` (an ``inherits`` walk) does not follow.
    """
    prof = profiles_dir()
    for inc in preset.get("include") or []:
        f = prof / "filament" / f"{inc}.json" if prof else None
        if f is not None and f.exists():
            v = json.loads(f.read_text()).get("filament_extruder_variant")
            if v:
                return list(v)
    return []


def _same(a: str, b: str) -> bool:
    """Two spellings of one value: "1.0" and "1", "0X0" and "0x0", "45%" and "45.0"."""
    norm = lambda v: re.sub(r"[xX]", ",", str(v)).strip()  # noqa: E731
    a, b = norm(a), norm(b)
    if a == b:
        return True
    try:
        return float(a.rstrip("%")) == float(b.rstrip("%"))
    except ValueError:
        return False


def _apply_bases(cfg: dict, printer: str, process: str) -> dict:
    """Every printer and process value, from the whole of each preset's chain.

    What the export loses, and what it cost, is in the module docstring.
    Studio's own export still decides which keys exist (the chains carry a few
    retired ones Studio no longer writes) and how a value is spelled, so an
    equal value is left exactly as Studio wrote it.
    """
    cfg = dict(cfg)
    for preset in (machine_preset(printer), process_preset(process)):
        for k, v in preset.items():
            if k == "default_nozzle_volume_type":
                cfg[k] = v      # the one key Studio saves that its export leaves out
            if k in PRESET_META or k not in cfg:
                continue
            cur = cfg[k]
            if isinstance(cur, list) and not isinstance(v, list):
                v = [v]
            elif not isinstance(cur, list) and isinstance(v, list):
                if len(v) != 1:
                    continue
                v = v[0]
            pairs = list(zip(cur, v)) if isinstance(v, list) and len(cur) == len(v) else [(cur, v)]
            if all(_same(a, b) for a, b in pairs):
                # "45" for the chain's "45%" would be a different setting.
                if not any(str(b).endswith("%") and not str(a).endswith("%") for a, b in pairs):
                    continue
            cfg[k] = v
    return cfg


def with_machine_gcode(cfg: dict) -> dict:
    """The printer's real start/end/change routines put into a settings dict.

    The export carries generic stand-ins ("G28 ; home all axes"), because Bambu
    keeps the routines in separate "<printer> template <key>.json" files that
    the export does not merge. The Studio app restores them when it opens a
    3MF, so parts printed fine, but the CLI and MakerWorld slice what the file
    says. With no change routine a switch comes out as a bare "M1020 S<n>", not
    the "M620 S<n>A" the printer runs and colours.gcode_summary reads.

    The templates are the ones the machine preset's chain ``include``s, which
    for the 0.2 nozzle are the 0.4's: it inherits them, and ships none of
    its own named after itself.
    """
    cfg = dict(cfg)
    prof = profiles_dir()
    if prof is None:
        return cfg
    try:
        chain = preset_chain("machine", cfg.get("printer_settings_id") or PRINTER_SETTINGS_ID)
    except ProfileUnavailable:
        return cfg
    # Nearest include wins, as nearest anything does in a preset chain.
    for d in reversed(chain):
        for inc in d.get("include") or []:
            f = prof / "machine" / f"{inc}.json"
            if not f.exists():
                continue
            for k, v in json.loads(f.read_text()).items():
                if k.endswith("gcode") and isinstance(v, str):
                    cfg[k] = v
    return cfg


def _apply_presets(cfg: dict, filaments: list[str],
                   variant: str = "Direct Drive Standard") -> dict:
    """Every per-filament value, for every slot, from that slot's own preset.

    ``--export-settings`` does not resolve them, not even for slot 1. Against
    the Bambu PLA Basic @BBL P2S preset, 35 per-filament keys came back as
    compiled-in defaults: fan_min_speed 20 where the preset says 100,
    fan_cooling_layer_time 60 for 100, additional_cooling_fan_speed 0 for 70
    (the aux fan off), overhang_fan_threshold 95% for 50%, every plate at 45 C
    for 55. Bambu-saved P2S projects in the user's Downloads carry the preset
    values, and so does Studio's GUI; printcad's files carried the defaults,
    and because the suffixed filament id makes the file authoritative, that
    is what every printcad PLA part printed with (found 2026-10-19). A
    multi-colour part with different presets per slot (PLA Matte beside
    Silk+) needs the same thing per slot.

    Any key a filament preset defines is a per-filament key. A list shorter
    than the filament count is padded first (with its last entry), then every
    slot takes its own preset's value; a longer list (one entry per filament
    per nozzle variant, in Bambu's own files) is left alone. Short lists other
    than one entry are a Studio export quirk: six filaments loaded, and
    slow_down_layer_time and filament_flush_temp came back two long, so until
    2026-12-16 slots 3-6 printed with slot 1's value (fm1_knobs' Silk slot
    with Matte's layer time, in 2.7 and 2.9 alike). A
    preset holding one value per nozzle variant gives the entry for
    ``variant``, found by its place in the preset's own
    ``filament_extruder_variant`` (Standard, then High Flow).
    """
    n = len(filaments)
    cfg = dict(cfg)
    for i, name in enumerate(filaments):
        preset = filament_preset(name)
        # The include is applied on the leaf, over fdm_filament_common's lone
        # "Direct Drive Standard", so its order wins when there is one.
        order = _included_variants(preset) or preset.get("filament_extruder_variant") or []
        at = order.index(variant) if variant in order else 0
        for k, v in preset.items():
            if k in PRESET_META or k not in cfg:
                continue
            cur = cfg[k]
            if not isinstance(cur, list):
                continue
            if 0 < len(cur) < n:
                cur = list(cur) + [cur[-1]] * (n - len(cur))
            if len(cur) != n:
                continue
            if k == "filament_extruder_variant":
                continue
            if isinstance(v, list) and v:
                val = v[at] if len(v) == len(order) and at < len(v) else v[0]
            else:
                val = v
            if isinstance(val, (list, dict)):
                continue
            cur = list(cur)
            cur[i] = str(val)
            cfg[k] = cur
        if isinstance(cfg.get("filament_ids"), list) and preset.get("filament_id"):
            ids = cfg["filament_ids"] * (n if len(cfg["filament_ids"]) == 1 else 1)
            if len(ids) == n:
                ids = list(ids)
                ids[i] = preset["filament_id"]
                cfg["filament_ids"] = ids
    return cfg


def filament_type_of(settings_id: str) -> str:
    """The material family named by a Bambu filament preset id.

    Read off the preset name, because the exported ``filament_type`` is
    unreliable (see ``_widen_filament_keys``). Order matters: "PETG HF" has to
    be tested before "PET", and "Support For PLA" is a support material rather
    than a PLA.
    """
    name = (settings_id or "").upper()
    for token, family in (("PETG", "PETG"), ("PET", "PETG"), ("PLA", "PLA"),
                          ("ABS", "ABS"), ("ASA", "ASA"), ("TPU", "TPU"),
                          ("PC", "PC"), ("PA", "PA"), ("PVA", "PVA")):
        if token in name:
            return family
    return "PLA"


def _corrections(cfg: dict) -> dict:
    """Fix what Bambu Studio's own --export-settings gets wrong on the plate.

    ``_apply_bases`` now brings the bed, its height and the elephant foot in
    from the presets for any printer; they stay here as the floor for a cfg
    that never went through it. The plate is set nowhere else: it lives in the
    printer's model file, and is the textured PEI on the P2S and P1S alike.

    These were caught by reading the exported file back rather than
    trusting it, and both would have shipped a profile that looks right:

    * ``printable_area`` comes back as 200x200. The P2S bed is 256x256 --
      the CLI does not resolve the bed polygon out of the machine profile's
      inherited fdm_bbl_3dp_001_common. A part wider than 200mm would appear
      to be off the plate. (printable_height does come through correctly.)

    * ``curr_bed_type`` comes back as "Cool Plate", which is the one plate the
      P2S explicitly does not support.

    * ``elefant_foot_compensation`` comes back as 0. Every P2S process profile
      inherits 0.15 mm through fdm_process_single_0.{08..28} -- verified by
      resolving the chain in Studio's own resources, where 0.15 is the value in
      79 of the 136 profiles that state it and the one all our processes reach.
      The CLI does not resolve it, exactly as it fails to resolve the bed
      polygon.

      This one is easy to miss because zero is a plausible number rather than an
      obviously wrong one. It squashes the first layer outward, so every part
      comes out with a lip at the base -- which matters most on a part whose
      bottom is a reference face that seats against something, and on small
      parts where a 0.15 mm skirt is a large fraction of a feature.
    """
    cfg = dict(cfg)
    cfg["printable_area"] = list(P2S_PRINTABLE_AREA)
    cfg["printable_height"] = P2S_PRINTABLE_HEIGHT
    cfg["curr_bed_type"] = P2S_BED_TYPE
    cfg["elefant_foot_compensation"] = P2S_ELEFANT_FOOT
    cfg["from"] = "project"
    return cfg


def base_profile(process: str = DEFAULT_PROCESS,
                 filament: str = DEFAULT_FILAMENT,
                 filament2: str | None = None,
                 extra: tuple[str, ...] = (),
                 nozzle: float = 0.4, model: str = "P2S") -> dict:
    """A complete, correct settings dict for one process/filament pair.

    ``filament2`` loads a second filament into slot 2 -- the support-interface
    material. Studio resolves both, so the temperatures and flush temperatures
    come back per slot rather than being invented here.

    ``extra`` loads further filaments after those -- the colour slots of a
    multi-colour part (see lib/colours.py). They go through Studio for the
    same reason: padding a one-filament export out to three slots leaves every
    per-filament key Studio resolved one entry long, and Studio then refuses to
    slice the file ("Failed slicing the model").

    ``nozzle`` picks the machine preset (``PRINTERS``) and each filament's
    variant for it (``filament_for``): names are given nozzle-free.

    ``model`` other than the P2S takes the same names and finds Bambu's
    presets for that printer (``process_on``, ``filament_on``).

    Cached under out/.profiles/ — the Studio round trip takes tens of seconds,
    and the answer only changes when Bambu Studio itself is updated.
    """
    printer = printer_preset(model, nozzle)
    if model == "P2S":
        pick = lambda f: filament_for(f, nozzle)  # noqa: E731
    else:
        pick = lambda f: filament_on(f, printer)  # noqa: E731
        process = process_on(process, printer)
    filament = pick(filament)
    filament2 = pick(filament2) if filament2 else None
    extra = tuple(pick(f) for f in extra)
    CACHE.mkdir(parents=True, exist_ok=True)
    # The second filament is part of the cache identity: without it a
    # two-material profile and a single-material one collide on the same file
    # and whichever built first is served to both.
    stem = f"{printer}__{process}__{filament}"
    if filament2:
        stem += f"__{filament2}"
    for f in extra:
        stem += f"__{f}"
    volume = nozzle_volume_type(printer)
    if volume != STANDARD:
        # Standard keeps its old key, so those cached profiles stay valid.
        stem += f"__{volume}"
    key = stem.replace(" ", "_").replace("/", "_")
    # A file name is 255 bytes. Seven 0.2-nozzle colour presets made 297, and
    # the build died in os.stat; a long key keeps its head and hashes the rest.
    if len(key) > 200:
        key = f"{key[:150]}__{hashlib.sha1(stem.encode()).hexdigest()[:16]}"
    cached = CACHE / f"{key}.json"
    fingerprint = studio_fingerprint()

    if cached.exists():
        prior = json.loads(cached.read_text())
        # Regenerate rather than serve settings from a Studio -- or a
        # printcad -- that has since changed. Announced, because silently
        # changing what a part prints at is exactly what this guards against.
        # The suffix is baked into the cached ids, so a profile cached under
        # another PRINTCAD_PRESET_SUFFIX would carry the old name.
        if (prior.get("_printcad_fingerprint") == fingerprint
                and prior.get("print_settings_id") == f"{process}{PRESET_SUFFIX}"):
            return prior
        print("  [info] Bambu Studio or printcad changed since this profile "
              "was cached — regenerating")

    filaments = [filament] + ([filament2] if filament2 else []) + list(extra)
    cfg = _select_volume_type(
        _export_from_studio(process, filament, filament2, extra, printer),
        filaments, volume)
    cfg = with_machine_gcode(_finalise(cfg, process, fingerprint, printer))
    cached.write_text(json.dumps(cfg, indent=2))
    return cfg


def _export_from_studio(process: str, filament: str,
                        filament2: str | None = None,
                        extra: tuple[str, ...] = (),
                        printer: str = PRINTER_SETTINGS_ID) -> dict:
    """The slow part: drive Bambu Studio to resolve one process/filament pair
    and hand back its exported settings, with the P2S corrections applied.

    Split from base_profile so the rest of the pipeline -- suffixing,
    stamping, caching, and everything build.py writes into a 3MF -- can be
    exercised in a test with this one function stubbed. Four defects that hit
    every part (plate centring, the preset suffix, elefant foot, quality wall
    speed) lived downstream of here and none had a test, because the only way
    to reach that code was a real Studio round trip.
    """
    filaments = [filament] + ([filament2] if filament2 else []) + list(extra)
    files = []
    for kind, name in [("machine", printer), ("process", process),
                       *(("filament", f) for f in filaments)]:
        f = preset_file(kind, name)
        if f is None:
            raise ProfileUnavailable(f"no such Bambu {kind} profile: {name}")
        files.append(f)
    machine_j, process_j, *filament_js = files
    for f in filaments:
        # Studio swaps an incompatible preset for one of its own on opening.
        made_for = filament_preset(f).get("compatible_printers")
        if made_for and printer not in made_for:
            raise ProfileUnavailable(
                f"filament {f!r} is not made for {printer}. Name the nearest preset that is, "
                "and put this roll's own numbers in filament_overrides")

    # Studio needs a model to load before it will resolve and export settings.
    studio = find_studio()
    with tempfile.TemporaryDirectory(dir=studio_workdir(studio)) as td:
        work = Path(td)
        _seed_cube(work / "seed.stl")
        r = _run_studio([
            "--load-settings",
            f"{studio_path(machine_j, studio)};{studio_path(process_j, studio)}",
            # Semicolon-separated, same as --load-settings. Verified against a
            # real Studio: two filaments come back as two-entry lists for
            # filament_settings_id, filament_flush_temp and nozzle_temperature.
            "--load-filaments", ";".join(studio_path(f, studio) for f in filament_js),
            "--export-settings", "exported.json",
            "seed.stl",
        ], work)
        exported = work / "exported.json"
        if not exported.exists():
            raise ProfileUnavailable(
                "bambu-studio --export-settings produced no file\n"
                + (r.stdout or "") + (r.stderr or "")
            )
        cfg = _apply_bases(_corrections(json.loads(exported.read_text())), printer, process)
        if len(filaments) > 1:
            cfg = _widen_filament_keys(cfg, len(filaments))
        return _apply_presets(cfg, filaments)


def _finalise(cfg: dict, process: str, fingerprint: str,
              printer: str = PRINTER_SETTINGS_ID) -> dict:
    """Stamp an exported profile so Studio treats the file as authoritative."""
    cfg = dict(cfg)
    # Studio resolves print_settings_id against its installed presets, and when
    # it matches a stock one it loads THAT preset's values and silently drops
    # ours -- so a part would arrive saying "0.12mm High Quality" and print with
    # Studio's wall generator and ironing rather than the ones chosen here.
    # Verified A/B: identical settings under a stock name gave Classic walls and
    # no ironing, under a suffixed name gave Arachne and ironing exactly as
    # written. The suffix is what makes the file authoritative.
    cfg["print_settings_id"] = f"{process}{PRESET_SUFFIX}"
    cfg["inherits"] = process
    cfg["is_custom_defined"] = "1"
    cfg["printer_settings_id"] = printer
    cfg["printer_model"] = printer.split(" 0.")[0]
    cfg["_printcad_fingerprint"] = fingerprint

    # The filament id needs exactly the same treatment, for exactly the same
    # reason, and went without it until a part depended on a filament-side
    # value. Confirmed on parts/upper_stretcher 2026-09-02: the strength
    # intent's +5 C bump wrote nozzle_temperature 225 into the file and
    # Studio's filament dialog showed the stock 220. A third-party roll whose
    # label caps below its base preset's temperature cannot be expressed at
    # all while Studio is free to substitute its own values.
    ids = cfg.get("filament_settings_id") or []
    if not isinstance(ids, list):
        ids = [ids]
    if ids:
        # Derive the material family BEFORE suffixing. filament_type_of reads
        # the family off the preset name and the suffix keeps the name intact
        # ("Generic PETG @BBL P2S - printcad" still contains PETG), but
        # deriving first keeps that independent of how the suffix is spelled.
        #
        # This also fixes the single-filament path, where Studio's export
        # flattens filament_type to ["PLA"] whatever is loaded. _widen_filament_keys
        # re-derived it only when a second filament existed, so a plain PETG
        # part shipped claiming PLA -- see parts/dessicant_gate's built 3MF.
        cfg["filament_type"] = [filament_type_of(i) for i in ids]
        cfg["filament_settings_id"] = [
            i if i.endswith(PRESET_SUFFIX) else f"{i}{PRESET_SUFFIX}" for i in ids
        ]
    return cfg


def _win_visible_tmp() -> str:
    """A directory both WSL and Windows can see.

    Windows cannot reach WSL's /tmp, so the scratch directory for a Studio run
    has to live on the Windows side.
    """
    for base in _windows_users():
        d = base / "AppData" / "Local" / "Temp" / "printcad"
        try:
            d.mkdir(parents=True, exist_ok=True)
            probe = d / ".writable"
            probe.write_text("")
            probe.unlink()
            return str(d)
        except OSError:
            continue
    raise ProfileUnavailable("no writable Windows temp directory found under /mnt/c/Users")


def _seed_cube(path: Path) -> None:
    """A minimal STL, only so Studio has something to load."""
    import trimesh

    trimesh.creation.box(extents=(10, 10, 10)).export(str(path))


# --- writing the 3MF -------------------------------------------------------

BAMBU_NS = "http://schemas.bambulab.com/package/2021"


def _bambu_ify(model_xml: str, app_version: str) -> str:
    """Mark a 3MF's root model as a Bambu project.

    This is the part that makes the settings take effect at all. Without the
    namespace declaration and these two metadata entries, Bambu Studio treats
    the file as a generic 3MF and discards project_settings.config silently.
    """
    if BAMBU_NS not in model_xml:
        model_xml = model_xml.replace(
            "<model ", f'<model xmlns:BambuStudio="{BAMBU_NS}" ', 1
        )
    if "BambuStudio:3mfVersion" not in model_xml:
        meta = (
            f'<metadata name="Application">BambuStudio-{app_version}</metadata>'
            '<metadata name="BambuStudio:3mfVersion">1</metadata>'
        )
        model_xml = model_xml.replace("<resources>", meta + "<resources>", 1)
    return model_xml


def item_bounds(model_xml: str, oids=None):
    """XY bounds (x0, x1, y0, y1) of the 3MF's build items, in the plate frame.

    Each <item>'s object mesh, with that item's transform applied (3MF
    row-vector convention: x' = x*m00 + y*m10 + z*m20 + tx). `oids` limits it
    to those object ids. None if there is nothing to measure (an object built
    from components rather than its own mesh, say).
    """
    import re

    boxes = {}
    for m in re.finditer(r'<object id="(\d+)"[^>]*>(.*?)</object>', model_xml, re.S):
        vs = re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', m.group(2))
        if not vs:
            continue
        cols = list(zip(*((float(a), float(b), float(c)) for a, b, c in vs)))
        boxes[m.group(1)] = [(min(c), max(c)) for c in cols]

    xs, ys = [], []
    for item in re.findall(r"<item\b[^>]*>", model_xml):
        oid = re.search(r'objectid="(\d+)"', item)
        if not oid or oid.group(1) not in boxes or (oids is not None and oid.group(1) not in oids):
            continue
        tr = re.search(r'transform="([^"]+)"', item)
        t = [float(v) for v in tr.group(1).split()] if tr else []
        if len(t) != 12:
            t = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0]
        (x0, x1), (y0, y1), (z0, z1) = boxes[oid.group(1)]
        for x in (x0, x1):
            for y in (y0, y1):
                for z in (z0, z1):
                    xs.append(x * t[0] + y * t[3] + z * t[6] + t[9])
                    ys.append(x * t[1] + y * t[4] + z * t[7] + t[10])
    if not xs:
        return None
    return min(xs), max(xs), min(ys), max(ys)


def _centre_on_plate(model_xml: str, bed_x: float, bed_y: float) -> str:
    """Move the build items so their footprint is centred on the plate.

    The P2S plate's origin is its front left corner, so a part left where it
    was modelled hangs off the bed and Studio opens with "objects are laid over
    the boundary". Studio's own arrange fixes it with a click; the Studio CLI
    slice in ./cad check cannot ("no object fully inside it").

    Centre the bounding box, not the origin. This used to add bed/2 and assume
    every part is modelled about the origin. A remix is not: ./cad new --remix
    lands the reference's minimum corner on the origin (ref_bounds.scad). So
    fm1_stand (169 mm) arrived at x 128..297, off a 256 mm bed, and about ten
    other parts arrived off-centre or over the edge.

    The offset goes in each <item>'s transform, leaving the mesh coordinates
    alone so that ./cad check keeps measuring the part in its model frame.
    """
    import re

    b = item_bounds(model_xml)
    cx, cy = ((b[0] + b[1]) / 2, (b[2] + b[3]) / 2) if b else (0.0, 0.0)
    dx, dy = bed_x / 2 - cx, bed_y / 2 - cy

    def offset(match: re.Match) -> str:
        parts = match.group(1).split()
        if len(parts) != 12:
            return match.group(0)
        parts[9] = f"{float(parts[9]) + dx:.6f}"
        parts[10] = f"{float(parts[10]) + dy:.6f}"
        return f'transform="{" ".join(parts)}"'

    return re.sub(r'transform="([^"]+)"', offset, model_xml)


def write_settings(threemf: Path, settings: dict) -> None:
    """Add print settings to an existing 3MF, in place.

    Rewrites the archive rather than appending, so that re-running a build does
    not leave two copies of a member in the ZIP.
    """
    app_version = settings.get("version") or "02.07.00.00"
    src = zipfile.ZipFile(threemf)
    members = {n: src.read(n) for n in src.namelist()}
    src.close()

    model_name = "3D/3dmodel.model"
    if model_name in members:
        xml = _bambu_ify(members[model_name].decode("utf-8"), app_version)
        try:
            bed_x = float(settings.get("printable_area", ["0x0", "256x0"])[1].split("x")[0])
            bed_y = float(settings.get("printable_area", ["0x0", "0x0", "256x256"])[2].split("x")[1])
        except (IndexError, ValueError, AttributeError):
            bed_x = bed_y = 256.0
        members[model_name] = _centre_on_plate(xml, bed_x, bed_y).encode("utf-8")

    # Keys prefixed _printcad are our own cache bookkeeping (see
    # studio_fingerprint), not Bambu settings — keep them out of the file
    # Studio reads.
    clean = {k: v for k, v in settings.items() if not k.startswith("_printcad")}
    members["Metadata/project_settings.config"] = json.dumps(
        clean, indent=4
    ).encode("utf-8")

    tmp = threemf.with_suffix(".3mf.tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for n, data in members.items():
            z.writestr(n, data)
    tmp.replace(threemf)


def describe(settings: dict) -> str:
    """One line for the build log — what a slicer will actually do."""
    g = settings.get
    supports = "supports on" if str(g("enable_support", "0")) == "1" else "no supports"
    return (
        f"{g('print_settings_id', '?')} | {g('layer_height', '?')}mm layer, "
        f"{g('wall_loops', '?')} walls, {g('sparse_infill_density', '?')} infill, "
        f"{supports}"
    )

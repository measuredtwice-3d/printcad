"""What changed between two Bambu Studio versions, as far as printcad cares.

    .venv/bin/python scripts/studio_diff.py OLD_TAG OLD_BBL_DIR NEW_TAG NEW_BBL_DIR [out.md]

Usually run through scripts/studio-watch.sh diff, which finds the trees.
OLD/NEW_BBL_DIR are resources/profiles/BBL trees: an extracted Linux
AppImage's (~/.local/opt/bambustudio-<ver>/resources/profiles/BBL) or a copy
of an installed Studio's taken before upgrading it. Tags are GitHub tags of bambulab/BambuStudio
(v02.07.01.62): used for PrintConfig.cpp and the release notes, via gh.

Reports, for the P2S presets and every template they inherit or include:
files added/removed, keys added/removed, values changed, and lists that
changed length (the per-hotend-variant pairs printcad indexes). Flags the
known printcad dependencies: per-filament keys missing from
colours.PER_FILAMENT, machine speed limits vs print_intent.MAX_SPEED_XY,
the filament_extruder_variant order, and config options added/removed in
PrintConfig.cpp.
"""
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT))

PRINTER = "P2S"
# Filaments printcad parts actually use get a full per-key listing; the rest
# are summarised by key.
WATCH = ["Bambu PLA Basic @BBL P2S", "Bambu PLA Matte @BBL P2S",
         "Bambu PETG HF @BBL P2S", "Generic PLA Silk @BBL P2S",
         "Generic PETG @BBL P2S", "Bambu PLA Silk+ @BBL P2S",
         "Bambu TPU 95A HF @BBL P2S", "Generic PLA @BBL P2S"]
SKIP_KEYS = {"setting_id", "filament_id", "instantiation", "version",
             "compatible_printers", "description"}


def load_tree(bbl: Path) -> dict[str, dict]:
    """name -> {kind, file, data} for every preset json in the tree."""
    out = {}
    for kind in ("machine", "process", "filament"):
        for f in (bbl / kind).rglob("*.json"):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue
            name = d.get("name") or f.stem
            out[name] = {"kind": kind, "file": str(f.relative_to(bbl)), "data": d}
    return out


def closure(tree: dict) -> set[str]:
    """P2S presets plus everything they inherit or include, transitively."""
    todo = [n for n in tree if PRINTER in n]
    seen = set()
    while todo:
        n = todo.pop()
        if n in seen or n not in tree:
            continue
        seen.add(n)
        d = tree[n]["data"]
        if d.get("inherits"):
            todo.append(d["inherits"])
        todo += list(d.get("include") or [])
    return seen


def short(v, n=90):
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[: n - 3] + "..."


def gh_raw(tag: str, path: str) -> str:
    r = subprocess.run(
        ["gh", "api", f"repos/bambulab/BambuStudio/contents/{path}?ref={tag}",
         "-H", "Accept: application/vnd.github.raw"],
        capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"gh: {path}@{tag}: {r.stderr.strip()}")
    return r.stdout


def config_keys(src: str) -> set[str]:
    return set(re.findall(r'this->add(?:_nullable)?\("([A-Za-z0-9_]+)"', src))


def releases_between(old: str, new: str) -> list[dict]:
    r = subprocess.run(["gh", "release", "list", "-R", "bambulab/BambuStudio",
                        "-L", "60", "--json", "tagName,publishedAt,isPrerelease,name"],
                       capture_output=True, text=True, check=True)
    rel = sorted(json.loads(r.stdout), key=lambda x: x["publishedAt"])
    tags = [x["tagName"] for x in rel]
    if old not in tags or new not in tags:
        return []
    return rel[tags.index(old) + 1: tags.index(new) + 1]


def main(old_tag, old_dir, new_tag, new_dir, out_path=None):
    import colours
    import print_intent

    A, B = load_tree(Path(old_dir)), load_tree(Path(new_dir))
    ca, cb = closure(A), closure(B)
    L = [f"# Bambu Studio {old_tag} -> {new_tag}: what printcad needs to know", ""]
    for label, d in (("old", old_dir), ("new", new_dir)):
        v = json.loads((Path(d).parent / "BBL.json").read_text()).get("version")
        L.append(f"- {label} profile bundle: {v} (`{d}`)")
    L.append(f"- P2S preset closure: {len(ca)} old, {len(cb)} new")
    L.append("")

    flags = []
    L += ["## Presets added / removed", ""]
    for n in sorted(cb - ca):
        L.append(f"- added: `{n}` ({B[n]['kind']})")
    for n in sorted(ca - cb):
        L.append(f"- REMOVED: `{n}` ({A[n]['kind']})")
    L.append("")

    by_key = defaultdict(list)       # summarised changes across all presets
    detail = []
    len_changes = defaultdict(set)
    new_filament_keys = set()
    for n in sorted(ca & cb):
        a, b = A[n]["data"], B[n]["data"]
        kind = A[n]["kind"]
        keys = (set(a) | set(b)) - SKIP_KEYS
        lines = []
        for k in sorted(keys):
            if a.get(k) == b.get(k):
                continue
            if k not in a:
                what = f"+ `{k}` = {short(b[k])}"
                if kind == "filament":
                    new_filament_keys.add(k)
            elif k not in b:
                what = f"- `{k}` (was {short(a[k])})"
            else:
                what = f"~ `{k}`: {short(a[k], 60)} -> {short(b[k], 60)}"
                if isinstance(a[k], list) and isinstance(b[k], list) and len(a[k]) != len(b[k]):
                    len_changes[k].add(f"{len(a[k])}->{len(b[k])}")
            by_key[k].append(n)
            lines.append(what)
        full = kind != "filament" or n in WATCH or "template" in n or n.startswith("fdm_")
        if lines and full:
            detail.append((n, kind, lines))

    # --- printcad-specific flags --------------------------------------------
    per = getattr(colours, "PER_FILAMENT", frozenset())
    missed = sorted(k for k in new_filament_keys
                    if not k.startswith("filament_") and k not in per)
    if missed:
        flags.append("New per-filament keys without the `filament_` prefix, missing from "
                     "`colours.PER_FILAMENT`: " + ", ".join(f"`{k}`" for k in missed))
    if len_changes:
        flags.append("Lists that changed length (per-variant pairs; check every index and "
                     "any print.json override that hard-codes a length): " + ", ".join(
                         f"`{k}` {'/'.join(sorted(v))}" for k, v in sorted(len_changes.items())))
    for n in cb:
        if B[n]["kind"] == "machine" and PRINTER in n:
            for k in ("machine_max_speed_x", "machine_max_speed_y"):
                v = B[n]["data"].get(k)
                if v and any(float(x) > print_intent.MAX_SPEED_XY for x in v if x):
                    flags.append(f"`{n}` {k} = {v}, above print_intent.MAX_SPEED_XY "
                                 f"= {print_intent.MAX_SPEED_XY}")
    for n in sorted(cb):
        if n.startswith("fdm_filament_template"):
            va = (A.get(n, {}).get("data") or {}).get("filament_extruder_variant")
            vb = B[n]["data"].get("filament_extruder_variant")
            if va != vb:
                flags.append(f"`{n}` filament_extruder_variant: {va} -> {vb} "
                             "(the hotend order _apply_presets indexes by)")

    try:
        ka = config_keys(gh_raw(old_tag, "src/libslic3r/PrintConfig.cpp"))
        kb = config_keys(gh_raw(new_tag, "src/libslic3r/PrintConfig.cpp"))
        cfg_lines = [f"- {len(ka)} options -> {len(kb)}",
                     "- added: " + (", ".join(f"`{k}`" for k in sorted(kb - ka)) or "none"),
                     "- REMOVED: " + (", ".join(f"`{k}`" for k in sorted(ka - kb)) or "none")]
    except SystemExit as e:
        cfg_lines = [f"- could not fetch: {e}"]

    L += ["## Flags for printcad", ""] + [f"- {f}" for f in flags or ["none"]] + [""]
    L += ["## PrintConfig.cpp options", ""] + cfg_lines + [""]
    L += ["## Changed keys across all P2S presets (count of presets)", ""]
    for k, names in sorted(by_key.items(), key=lambda kv: -len(kv[1])):
        L.append(f"- `{k}`: {len(names)}")
    L += ["", "## Detail: machine, process, templates, watched filaments", ""]
    for n, kind, lines in detail:
        L += [f"### {n} ({kind})", ""] + [f"- {x}" for x in lines] + [""]
    rels = releases_between(old_tag, new_tag)
    L += ["## Release notes in between", ""]
    for r in rels:
        body = subprocess.run(["gh", "release", "view", r["tagName"], "-R",
                               "bambulab/BambuStudio", "--json", "body", "--jq", ".body"],
                              capture_output=True, text=True).stdout.strip()
        pre = " (beta)" if r["isPrerelease"] else ""
        L += [f"### {r['tagName']}{pre}, {r['publishedAt'][:10]}", "", body, ""]

    text = "\n".join(L) + "\n"
    if out_path:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_text(text, encoding="utf-8")
        print(f"wrote {out_path}: {len(flags)} flags, {len(by_key)} changed keys, "
              f"{len(detail)} detailed presets, {len(rels)} releases")
    else:
        print(text)


if __name__ == "__main__":
    if len(sys.argv) not in (5, 6):
        raise SystemExit(__doc__)
    main(*sys.argv[1:])

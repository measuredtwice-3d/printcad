"""Compare a printcad-built 3MF's settings with the same project saved by Bambu Studio.

    .venv/bin/python scripts/compare_saved.py <printcad.3mf> <studio-saved.3mf>

Step 4 of the Studio upgrade check (.claude/skills/print-settings/studio-upgrades.md):
build a colour part, open it in the new Studio, File > Save Project As, compare.

When Studio saves a project it writes its own full view of the settings. So:
- a key Studio stores with one entry per filament is per-filament: printcad
  must widen it (colours.per_filament_keys or the filament_ prefix);
- a list whose length differs between the two is a shape printcad gets wrong;
- a value Studio changed on load is one it didn't accept as written.
"""
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import colours  # noqa: E402

IGNORE = {"print_settings_id", "printer_settings_id", "filament_settings_id", "inherits",
          "inherits_group", "different_settings_to_system", "_printcad_fingerprint",
          "version", "name", "from", "is_custom_defined", "filament_ids", "upward_compatible_machine"}


def settings(p):
    with zipfile.ZipFile(p) as z:
        return json.loads(z.read("Metadata/project_settings.config"))


ours, theirs = settings(sys.argv[1]), settings(sys.argv[2])
n = len(theirs.get("filament_colour", []))
per = colours.per_filament_keys()
print(f"filaments: ours {len(ours.get('filament_colour', []))}, Studio {n}; "
      f"keys: ours {len(ours)}, Studio {len(theirs)}; Studio version {theirs.get('version')}")

gaps, shape, changed, only_studio, only_ours = [], [], [], [], []
for k in sorted(set(ours) | set(theirs)):
    if k in IGNORE:
        continue
    a, b = ours.get(k), theirs.get(k)
    if a is None:
        only_studio.append(f"{k} = {str(b)[:60]}")
        continue
    if b is None:
        only_ours.append(k)
        continue
    if isinstance(b, list) and len(b) == n and n > 1 and not k.startswith("filament_") and k not in per:
        gaps.append(f"{k} (Studio: {len(b)} entries)")
    if isinstance(a, list) and isinstance(b, list) and len(a) != len(b):
        shape.append(f"{k}: ours {len(a)} -> Studio {len(b)}  {str(a)[:40]} -> {str(b)[:40]}")
    elif a != b:
        changed.append(f"{k}: {str(a)[:50]} -> {str(b)[:50]}")

for title, rows in (("Per-filament keys printcad would not widen", gaps),
                    ("List lengths that differ", shape),
                    ("Values Studio changed", changed),
                    ("Keys only Studio wrote", only_studio),
                    ("Keys only printcad wrote", only_ours)):
    print(f"\n== {title}: {len(rows)}")
    for r in rows[:60]:
        print("  " + r)
    if len(rows) > 60:
        print(f"  ... {len(rows) - 60} more")

#!/usr/bin/env bash
# Keep up with Bambu Studio releases (see .claude/skills/print-settings/studio-upgrades.md).
#
#   scripts/studio-watch.sh                 releases vs installed vs tested vs reviewed
#   scripts/studio-watch.sh fetch TAG       Linux AppImage -> ~/.local/opt/bambustudio-<ver>
#   scripts/studio-watch.sh diff OLD NEW    report -> out/studio-diffs/<old>_to_<new>.md
#
# TAG/OLD/NEW are GitHub tags of bambulab/BambuStudio, e.g. v02.09.02.65.
# A version's BBL profile tree comes from ~/.local/opt/bambustudio-<ver>, else
# $PRINTCAD_STUDIO_SNAPSHOTS/<ver>/install/BBL (a copy taken before an upgrade),
# else it is fetched. Needs the GitHub CLI (gh) for release lists and notes.
set -euo pipefail
cd "$(dirname "$0")/.."
REPO=bambulab/BambuStudio
DIFFS=${PRINTCAD_STUDIO_DIFFS:-out/studio-diffs}
SNAPS=${PRINTCAD_STUDIO_SNAPSHOTS:-out/studio-snapshots}

ver() { echo "${1#v}"; }

info() {
    .venv/bin/python - <<'EOF'
import sys
sys.path.insert(0, "lib")
import print_profile, version
w = print_profile.windows_studio_version() if (print_profile.WIN_STUDIO / "bambu-studio.exe").exists() else None
s = print_profile.find_studio()
print(f"Windows Studio: {w or 'none'}")
print(f"Linux engines:  {', '.join(print_profile._linux_engines()) or 'none'}")
print(f"driving:        {s.version + ' (' + s.kind + ')' if s else 'nothing'}")
print(f"tested:         {', '.join(version.TESTED_STUDIO)}")
EOF
}

tree_of() {   # tag -> BBL dir (fetching if needed)
    local v; v=$(ver "$1")
    if [ -d "$HOME/.local/opt/bambustudio-$v/resources/profiles/BBL" ]; then
        echo "$HOME/.local/opt/bambustudio-$v/resources/profiles/BBL"
    elif [ -d "$SNAPS/$v/install/BBL" ]; then
        echo "$SNAPS/$v/install/BBL"
    else
        fetch "$1" >&2 && echo "$HOME/.local/opt/bambustudio-$v/resources/profiles/BBL"
    fi
}

fetch() {
    local tag=$1 v; v=$(ver "$1")
    local dest="$HOME/.local/opt/bambustudio-$v"
    [ -d "$dest" ] && { echo "have $dest"; return; }
    local ub; ub=$(. /etc/os-release 2>/dev/null; echo "${VERSION_ID:-24.04}")
    case "$ub" in 22.04) ;; *) ub=24.04 ;; esac
    local dl; dl=$(mktemp -d)
    gh release download "$tag" -R "$REPO" -D "$dl" -p "BambuStudio_ubuntu${ub}-*.AppImage"
    local img; img=$(ls "$dl"/*.AppImage | head -1)
    chmod +x "$img"
    ( cd "$dl" && "$img" --appimage-extract >/dev/null )
    mkdir -p "$HOME/.local/opt"
    mv "$dl/squashfs-root" "$dest"
    rm -rf "$dl"
    echo "extracted $dest ($(du -sh "$dest" | cut -f1)), profiles $(grep -m1 '"version"' "$dest/resources/profiles/BBL.json" | tr -d ' ,')"
}

case "${1:-list}" in
list)
    info
    echo "reviewed:       $(ls "$DIFFS" 2>/dev/null | tr '\n' ' ')"
    echo
    tested=$(.venv/bin/python -c 'import sys; sys.path.insert(0, "lib"); import version; print(" ".join(version.TESTED_STUDIO))')
    gh release list -R "$REPO" -L 12 --json tagName,publishedAt,isPrerelease \
      --jq '.[] | "\(.tagName)\t\(.publishedAt[:10])\t\(if .isPrerelease then "beta" else "release" end)"' |
    while IFS=$'\t' read -r tag date kind; do
        v=$(ver "$tag"); mark=""
        [[ " $tested " == *" $v "* ]] && mark=" (tested)"
        ls "$DIFFS"/*_to_"$v".md >/dev/null 2>&1 && mark="$mark (reviewed)"
        printf '  %-14s %s  %-7s%s\n' "$tag" "$date" "$kind" "$mark"
    done
    ;;
fetch) fetch "$2" ;;
diff)
    shift; old=$1 new=$2
    mkdir -p "$DIFFS"
    out="$DIFFS/$(ver "$old")_to_$(ver "$new").md"
    .venv/bin/python scripts/studio_diff.py "$old" "$(tree_of "$old")" "$new" "$(tree_of "$new")" "$out"
    ;;
*) sed -n '2,12p' "$0"; exit 1 ;;
esac

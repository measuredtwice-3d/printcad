#!/usr/bin/env bash
# Install everything printcad needs on Ubuntu (WSL2 or native), then check it.
#
#   git clone --recurse-submodules <repo> printcad && cd printcad && ./setup.sh
#
# Safe to re-run: it skips what is already there, so re-running is also how to
# update. It installs system libraries (sudo), uv and the Python environment,
# an OpenSCAD nightly, BOSL2, and Bambu Studio's Linux engine; then it builds
# two example parts and runs ./cad doctor, which says what (if anything) is
# still missing and how to fix it.
#
#   PRINTCAD_NO_LINUX_STUDIO=1 ./setup.sh   skip the Linux Bambu Studio (~190 MB)
set -euo pipefail
PROJ="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJ"

say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }
ARCH=$(uname -m)
WANT_STUDIO=1
[ "${PRINTCAD_NO_LINUX_STUDIO:-}" = 1 ] && WANT_STUDIO=0
[ "$ARCH" = x86_64 ] || WANT_STUDIO=0

# --- submodules ------------------------------------------------------------
if [ -f .gitmodules ] && [ ! -f libs/gridfinity-rebuilt/gridfinity-rebuilt-bins.scad ]; then
    say "Fetching submodules (gridfinity-rebuilt)"
    git submodule update --init --recursive
fi

# --- system packages -------------------------------------------------------
# libgl/glu/fontconfig: rendering and OpenSCAD. libwebkit2gtk-4.1: Bambu
# Studio's Linux build links it even when run headless from the command line.
# nodejs: only for ./cad fins, and only where Ubuntu's package is new enough.
say "System packages"
WANT=(curl git libgl1 libglu1-mesa libfontconfig1 fonts-dejavu-core)
[ "$WANT_STUDIO" = 1 ] && WANT+=(libwebkit2gtk-4.1-0)
if ! have node; then
    cand=$(apt-cache policy nodejs 2>/dev/null | awk '/Candidate:/{print $2}' | sed 's/^[0-9]*://')
    major=${cand%%.*}
    if [[ "$major" =~ ^[0-9]+$ ]] && [ "$major" -ge 14 ]; then
        WANT+=(nodejs)
    fi
fi
MISSING=()
for p in "${WANT[@]}"; do
    dpkg -s "$p" >/dev/null 2>&1 || MISSING+=("$p")
done
if [ ${#MISSING[@]} -gt 0 ]; then
    echo "need: ${MISSING[*]}"
    sudo -n true 2>/dev/null || echo "  (sudo will prompt for your password)"
    sudo apt-get update -qq && sudo apt-get install -y -qq "${MISSING[@]}" || {
        echo
        echo "Could not install them. Run this yourself, then re-run setup.sh:"
        echo "  sudo apt-get install -y ${MISSING[*]}"
        exit 1
    }
else
    echo "all present"
fi

# --- uv --------------------------------------------------------------------
if ! have uv; then
    say "Installing uv"
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
fi
have uv || { echo "uv not on PATH; add ~/.local/bin and re-run"; exit 1; }

# --- python env ------------------------------------------------------------
say "Python environment"
uv sync
echo "venv at .venv ($(.venv/bin/python --version))"

# --- openscad --------------------------------------------------------------
# A nightly, not the distro release: rendering is dramatically faster, which
# matters because every ./cad build shells out to it.
if [ ! -x "$HOME/.local/bin/openscad" ]; then
    say "Installing OpenSCAD (nightly AppImage)"
    mkdir -p "$HOME/.local/opt" "$HOME/.local/bin"
    # Snapshot filenames are rotated, so discover the current one rather than
    # pinning a version that will 404 in a few months.
    FILE=$(curl -s https://files.openscad.org/snapshots/ \
           | grep -oE 'OpenSCAD-[0-9.]+\.ai[0-9]+-x86_64\.AppImage' \
           | sort -u | tail -1)
    if [ -z "$FILE" ]; then
        echo "Could not find an OpenSCAD snapshot. Install it manually and"
        echo "put it on PATH as 'openscad', then re-run this script."
        exit 1
    fi
    echo "found $FILE"
    TMP=$(mktemp -d)
    curl -L --fail -o "$TMP/openscad.AppImage" "https://files.openscad.org/snapshots/$FILE"
    chmod +x "$TMP/openscad.AppImage"
    ( cd "$TMP" && ./openscad.AppImage --appimage-extract >/dev/null )
    rm -rf "$HOME/.local/opt/openscad"
    mv "$TMP/squashfs-root" "$HOME/.local/opt/openscad"
    ln -sf "$HOME/.local/opt/openscad/AppRun" "$HOME/.local/bin/openscad"
    rm -rf "$TMP"
fi
# Report the OpenSCAD printcad will actually use (lib/scad_exe.py): a shell
# without ~/.local/bin on PATH would otherwise show Ubuntu's 2021.01 here.
SCAD=$(.venv/bin/python -c 'import sys; sys.path.insert(0, "lib"); import scad_exe; print(scad_exe.find_openscad()[0] or "")')
echo "openscad: ${SCAD:-none found} ($("${SCAD:-false}" --version 2>&1 | head -1))"

# --- BOSL2 -----------------------------------------------------------------
BOSL="$HOME/.local/share/OpenSCAD/libraries/BOSL2"
if [ ! -d "$BOSL" ]; then
    say "Installing BOSL2"
    mkdir -p "$(dirname "$BOSL")"
    git clone --depth 1 https://github.com/BelfrySCAD/BOSL2.git "$BOSL"
fi
echo "BOSL2: $BOSL"

# --- Bambu Studio, Linux engine --------------------------------------------
# printcad drives Bambu Studio's command line to make each 3MF's print
# settings and to slice colour parts. The Linux AppImage does it headless, in
# WSL or on Linux. Beside a Windows Studio it fetches the same version (a 3MF
# should come from the Studio it is opened in); otherwise the newest version
# printcad is tested on (lib/version.py, STUDIO-VERSIONS.md).
if [ "$WANT_STUDIO" = 1 ]; then
    VER=$(.venv/bin/python - <<'EOF'
import sys
sys.path.insert(0, "lib")
import print_profile, version
win = (print_profile.WIN_STUDIO / "bambu-studio.exe").exists()
print((win and print_profile.windows_studio_version()) or version.TESTED_STUDIO[-1])
EOF
)
    DEST="$HOME/.local/opt/bambustudio-$VER"
    if [ -x "$DEST/AppRun" ]; then
        echo "Bambu Studio $VER (Linux engine): $DEST"
    else
        say "Installing Bambu Studio $VER, Linux engine (~190 MB download)"
        UBU=$(. /etc/os-release 2>/dev/null; echo "${VERSION_ID:-24.04}")
        case "$UBU" in 22.04) ;; *) UBU=24.04 ;; esac
        URL=$(curl -fsSL "https://api.github.com/repos/bambulab/BambuStudio/releases/tags/v$VER" \
              | UBU="$UBU" .venv/bin/python -c '
import json, os, sys
assets = json.load(sys.stdin).get("assets", [])
want = "ubuntu" + os.environ["UBU"]
for a in assets:
    if want in a["name"] and a["name"].endswith(".AppImage"):
        print(a["browser_download_url"]); break
' || true)
        if [ -z "$URL" ]; then
            echo "No Linux AppImage found for Bambu Studio $VER (Ubuntu $UBU)."
            echo "printcad will use Windows Studio if there is one; ./cad doctor says what it drives."
        else
            TMP=$(mktemp -d)
            curl -L --fail -o "$TMP/studio.AppImage" "$URL"
            chmod +x "$TMP/studio.AppImage"
            ( cd "$TMP" && ./studio.AppImage --appimage-extract >/dev/null )
            mkdir -p "$HOME/.local/opt"
            rm -rf "$DEST"
            mv "$TMP/squashfs-root" "$DEST"
            rm -rf "$TMP"
            echo "Bambu Studio $VER (Linux engine): $DEST"
        fi
    fi
else
    echo "Skipping Bambu Studio's Linux engine ($ARCH${PRINTCAD_NO_LINUX_STUDIO:+, PRINTCAD_NO_LINUX_STUDIO=1})"
fi

# --- self test -------------------------------------------------------------
say "Self test"
.venv/bin/python -c 'from build123d import Box; assert Box(1, 1, 1).volume > 0.99' \
    && echo "  build123d OK"
./cad build tray      >/dev/null && echo "  OpenSCAD   OK  (tray)"
./cad check tray | head -3

say "Doctor"
status=0
./cad doctor || status=$?

say "Next"
cat <<'DONE'
  ./cad doctor          re-check dependencies any time
  ./cad list            what parts exist
  ./cad all <part>      build + check + render
  claude                start an agent session in this repo

Set your printer's bed size and filament density in lib/cadkit.py if you are
not on a Bambu P2S.
DONE
exit "$status"

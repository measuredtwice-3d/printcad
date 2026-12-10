#!/usr/bin/env bash
# Bootstrap a printcad environment on a fresh Ubuntu/WSL box.
#
#   git clone --recurse-submodules <repo> printcad && cd printcad && ./setup.sh
#
# Idempotent: safe to re-run. Installs uv, the Python env, an OpenSCAD nightly
# and BOSL2, then runs a self-test build.
set -euo pipefail
PROJ="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJ"

say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }

# --- submodules ------------------------------------------------------------
if [ -f .gitmodules ] && [ ! -f libs/gridfinity-rebuilt/gridfinity-rebuilt-bins.scad ]; then
    say "Fetching submodules (gridfinity-rebuilt)"
    git submodule update --init --recursive
fi

# --- system packages -------------------------------------------------------
# OpenSCAD's AppImage needs FUSE-less extraction deps; trimesh wants libGL.
say "System packages"
MISSING=()
for p in curl git libgl1 libglu1-mesa libfontconfig1 fonts-dejavu-core; do
    dpkg -s "$p" >/dev/null 2>&1 || MISSING+=("$p")
done
if [ ${#MISSING[@]} -gt 0 ]; then
    echo "need: ${MISSING[*]}"
    if sudo -n true 2>/dev/null; then
        sudo apt-get update -qq && sudo apt-get install -y -qq "${MISSING[@]}"
    else
        echo "  (sudo will prompt for your password)"
        sudo apt-get update -qq && sudo apt-get install -y -qq "${MISSING[@]}" || {
            echo
            echo "Could not install them. Run this yourself, then re-run setup.sh:"
            echo "  sudo apt-get install -y ${MISSING[*]}"
            exit 1
        }
    fi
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
    curl -L --fail -o /tmp/openscad.AppImage \
        "https://files.openscad.org/snapshots/$FILE"
    chmod +x /tmp/openscad.AppImage
    ( cd /tmp && ./openscad.AppImage --appimage-extract >/dev/null )
    rm -rf "$HOME/.local/opt/openscad"
    mv /tmp/squashfs-root "$HOME/.local/opt/openscad"
    ln -sf "$HOME/.local/opt/openscad/AppRun" "$HOME/.local/bin/openscad"
    rm -f /tmp/openscad.AppImage
fi
echo "openscad: $(openscad --version 2>&1 | head -1)"

# --- BOSL2 -----------------------------------------------------------------
BOSL="$HOME/.local/share/OpenSCAD/libraries/BOSL2"
if [ ! -d "$BOSL" ]; then
    say "Installing BOSL2"
    mkdir -p "$(dirname "$BOSL")"
    git clone --depth 1 https://github.com/BelfrySCAD/BOSL2.git "$BOSL"
fi
echo "BOSL2: $BOSL"

# --- self test -------------------------------------------------------------
say "Self test"
./cad build l_bracket >/dev/null && echo "  build123d OK  (l_bracket)"
./cad build tray      >/dev/null && echo "  OpenSCAD   OK  (tray)"
./cad check l_bracket | head -3

say "Ready"
cat <<'DONE'
  ./cad list            what parts exist
  ./cad all <part>      build + check + render
  claude                start an agent session in this repo

Next: open this folder in VS Code (WSL), install the OCP CAD Viewer
extension, and set your printer's bed size and filament density in
lib/cadkit.py if you are not on a Bambu P2S.
DONE

#!/usr/bin/env bash
# printcad one-line install. Read it first; all it does is clone and run setup.sh.
#
#   curl -fsSL https://raw.githubusercontent.com/measuredtwice-3d/printcad/main/install.sh | bash
#
# Clones into $PRINTCAD_DIR (default ~/printcad), then runs ./setup.sh there,
# which installs the rest (it asks for sudo once) and ends with ./cad doctor.
set -euo pipefail
REPO="${PRINTCAD_REPO:-https://github.com/measuredtwice-3d/printcad.git}"
DIR="${PRINTCAD_DIR:-$HOME/printcad}"

command -v git >/dev/null 2>&1 || {
    echo "printcad needs git first:  sudo apt-get install -y git"; exit 1; }
[ "$(uname -s)" = Linux ] || {
    echo "printcad installs on Linux (Ubuntu, or Ubuntu in WSL2 on Windows)."; exit 1; }

if [ -d "$DIR/.git" ]; then
    echo "printcad is already at $DIR: updating it"
    git -C "$DIR" pull --ff-only
    git -C "$DIR" submodule update --init --recursive
else
    git clone --recurse-submodules "$REPO" "$DIR"
fi
cd "$DIR"
# setup.sh may prompt for sudo; give it the terminal even when this script
# itself arrived through a pipe.
if [ -r /dev/tty ]; then ./setup.sh < /dev/tty; else ./setup.sh; fi
echo
echo "printcad is in $DIR. Next: cd $DIR && claude"

"""Helpers a part script imports to hand its geometry back to the pipeline.

A build123d part is just a Python file that builds a shape and calls ``emit``::

    from cadkit import emit
    from build123d import *

    part = Box(40, 20, 10)
    emit(part)

The pipeline sets PRINTCAD_OUT before running the script, so the script never
needs to know where its output goes.
"""

from __future__ import annotations

import os
from pathlib import Path

# Printer envelope, millimetres. Bambu P2S.
BED_X = 256.0
BED_Y = 256.0
BED_Z = 256.0

# Filament density, g/cm^3. Bambu's own figure for PLA Basic, from
# resources/profiles/BBL/filament -- PLA Matte is 1.32, PETG ~1.27, ABS ~1.04.
# Only used for the report's comparative mass figure, so one value is enough;
# a part that actually prints in Matte comes out ~5% heavier than reported.
DENSITY = 1.26

# Mesh export tolerances. 0.005 mm chordal error is well below what a 0.4 mm
# nozzle can resolve, and keeps curved surfaces from faceting visibly.
STL_TOLERANCE = 0.005
STL_ANGULAR_TOLERANCE = 0.1


def out_path(suffix: str) -> Path:
    base = os.environ.get("PRINTCAD_OUT")
    if not base:
        raise RuntimeError(
            "PRINTCAD_OUT is not set — run this script through './cad build <part>', "
            "not directly."
        )
    p = Path(base).with_suffix(suffix)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def emit(shape, step: bool = False, view: bool = True) -> None:
    """Export ``shape`` to STL, and to STEP as well if step=True.

    STEP is what you'd open in Fusion 360 to edit a part as real B-rep
    geometry — pass step=True for a specific part that needs that. Off by
    default: the STL/3MF round trip through printcad is the normal edit path.
    """
    from build123d import export_step, export_stl

    stl = out_path(".stl")
    export_stl(
        shape,
        str(stl),
        tolerance=STL_TOLERANCE,
        angular_tolerance=STL_ANGULAR_TOLERANCE,
    )
    print(f"  wrote {stl}")

    if step:
        stp = out_path(".step")
        export_step(shape, str(stp))
        print(f"  wrote {stp}")

    if view:
        import viewer

        viewer.push(shape, name=stl.parent.name)

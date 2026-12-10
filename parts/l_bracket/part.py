"""Shelf bracket — worked example of a build123d part.

Printed as modelled: horizontal leg flat on the plate, vertical leg standing up.
No support needed; the only concave surface is the inner fillet.
"""

from build123d import *

from cadkit import emit

# --- parameters -----------------------------------------------------------
WIDTH = 40.0      # along Y, the depth of the bracket
LEG_H = 50.0      # vertical leg, wall side
LEG_D = 45.0      # horizontal leg, shelf side
THICK = 5.0       # material thickness
FILLET_IN = 8.0   # inner corner radius — carries the load
CHAMFER = 0.8     # breaks the sharp outer edges

HOLE_D = 3.4      # M3 clearance (M3 is 3.0 nominal; 3.4 slides without forcing)
CBORE_D = 6.2     # M3 socket head is 5.5; 6.2 clears it with print tolerance
CBORE_DEPTH = 3.2

with BuildPart() as bracket:
    # Two slabs meeting at the origin corner.
    Box(LEG_D, WIDTH, THICK, align=(Align.MIN, Align.CENTER, Align.MIN))
    Box(THICK, WIDTH, LEG_H, align=(Align.MIN, Align.CENTER, Align.MIN))

    # The concave edge where they meet, running along Y.
    inner = (
        bracket.edges()
        .filter_by(Axis.Y)
        .sort_by_distance(Vector(THICK, 0, THICK))[0]
    )
    fillet(inner, radius=FILLET_IN)

    # Counterbored holes down through the shelf leg.
    shelf_face = bracket.faces().filter_by(Plane.XY).sort_by(Axis.Z)[-1]
    with Locations(Plane(shelf_face)):
        with Locations((LEG_D - 12, 11), (LEG_D - 12, -11)):
            CounterBoreHole(HOLE_D / 2, CBORE_D / 2, CBORE_DEPTH)

    # And through the wall leg.
    wall_face = bracket.faces().filter_by(Plane.YZ).sort_by(Axis.X)[0]
    with Locations(Plane(wall_face)):
        with Locations((11, LEG_H - 12), (-11, LEG_H - 12)):
            CounterBoreHole(HOLE_D / 2, CBORE_D / 2, CBORE_DEPTH)

    chamfer(bracket.edges().filter_by(Axis.Y).group_by(Axis.Z)[-1], length=CHAMFER)

emit(bracket.part)

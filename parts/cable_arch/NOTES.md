# cable_arch

Worked example of a check changing a design, and the README's before/after.

A pass-through that screws under a desk (two M4 pan-head screws, through the
cheeks) and carries a cable bundle up to 28 x 9 mm along its underside.

The cheeks are 16 mm so each screw hole keeps a full diameter of wall to the
nearest edge, measured after the top chamfer. The hole-margin check walked it
there: 9 mm cheeks with a countersink gave 2.25 mm, 14 mm gave 1.76 mm (the
countersink against the chamfer), 14 mm with pan heads gave 3.65 mm.

`ROOF = "flat"` keeps a flat-topped tunnel as a demonstration. Printed as
modelled, feet on the bed, that ceiling is a 28 mm bridge: `./cad check` reads
the span across it, the short way, and says to redesign past 25 mm. The fix is
the old FDM one: a roof rising at 45 deg from both walls to a point, so every
layer overhangs the one below by at most a layer's width and nothing is laid
across air. `./cad check` passes it with supports off.

The tunnel is a 2D profile swept along Y with 1 mm overshoot each end, so the
cut never lands flush on the front or back face.

To see the draft's warning:

    # in part.scad, set ROOF = "flat", then
    ./cad check cable_arch

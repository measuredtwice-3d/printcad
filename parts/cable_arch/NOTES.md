# cable_arch

Worked example of a check changing a design, and the README's before/after.

A pass-through that screws under a desk (two M4 pan-head screws, through the
cheeks) and carries two cable runs, 12.8 x 9 mm each, along its underside.

The cheeks are 16 mm so each screw hole keeps a full diameter of wall to the
nearest edge, measured after the top chamfer. The hole-margin check walked it
there: 9 mm cheeks with a countersink gave 2.25 mm, 14 mm gave 1.76 mm (the
countersink against the chamfer), 14 mm with pan heads gave 3.65 mm, and 16 mm gives 4.65 mm.

`CHANNELS = 1` keeps a single wide tunnel as a demonstration. Printed as
modelled, feet on the bed, its ceiling is a 28 mm bridge: `./cad check` reads
the span across it, the short way, and says to redesign past 25 mm, one of its
suggestions being "rib it at <= 15 mm". The part takes that one: a 2.4 mm centre
rib makes two 12.8 mm bridges, which the P2S lays across air cleanly, and the
part stays 16 mm tall. A 45 deg peaked roof also passed, but across 28 mm it
rose 14 mm and nearly doubled the part's height.

The overhangs WARN that remains is accepted: all 614 mm2 of it is the two
channel ceilings, flat, and the check says itself that for a flat underside the
span decides, not the area. The bridges check measures that span at 12.8 mm,
under the `max_bridge` of 15 declared in `spec.json`.

Each channel overshoots 1 mm front and back, so no cut lands flush on the
front or back face.

To see the single tunnel fail:

    # in part.scad, set CHANNELS = 1, then
    ./cad check cable_arch

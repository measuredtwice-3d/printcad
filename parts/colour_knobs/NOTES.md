# colour_knobs

Worked example of a colour plan: four control knobs for a 6 mm D shaft
(potentiometers, rotary encoders), each a charcoal body with a coloured cap and
a white pointer inlaid in its top face.

- **`assemble`** makes each knob one object of three parts in three filaments.
  Separate objects would read to the slicer as a cap resting on a body, an
  unsupported overhang; parts of one object print as one.
- **`plates`** puts knobs 3 and 4 on a plate of their own, so neither plate
  needs more than four filaments (one AMS): charcoal, white, and two cap
  colours each. Six filaments in all, with two spools swapped between plates.
- **One `knob.scad`, three pieces.** `PIECE` picks body, cap or pointer, so the
  inlay and the hole it fills come from the same numbers and cannot drift.

Printed top face up, the colour changes only in the top six layers, which
keeps the purge small. `./cad check` slices it with Bambu Studio's CLI and
fails unless each plate prints in the planned filaments.

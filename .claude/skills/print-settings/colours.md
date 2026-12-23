# Multi-colour parts: the colours plan

**Multi-colour parts declare their colours in `print.json`** and arrive with
nothing to paint. `lib/colours.py` writes Bambu's own files into the 3MF:

```json
"colours": {
  "filaments": {"grey": "#8E9089", "black": "#161616",
                "gold": {"colour": "#F4A925", "preset": "Bambu PLA Silk+ @BBL P2S"}},
  "objects":   {"bar": "gold"},
  "plates":    {"dial": 2, "bar": 3},
  "splits":    [{"object": "dial", "above": 2.2, "to": "black"}],
  "paint":     [{"object": "badge", "filament": "gold", "facing": "up",
                 "boxes": [[x0, y0, z0, x1, y1, z1]]}],
  "assemble":  {"insert": ["insert_sky", "insert_ink"]}
}
```

- **`filaments`:** at most four on any one plate (one AMS), up to sixteen
  across plates, with spools swapped between plates. A slot uses the part's
  preset unless it names its own, as gold does above.
- **`objects`:** a whole object in another filament.
- **`plates`:** a mixing object gets a plate of its own, so it doesn't make
  the others swap every layer.
- **`splits`:** cut one object at a height into two parts of that object, the
  upper in another filament. That's a colour change by geometry: one swap, no
  plate to itself needed. Engraved lettering under a black face is one split
  just above the engraving floors (`parts/spirit_box`).
- **`paint`:** whole triangles by box and facing, as `paint_color`. Or by
  `"surface": "<patch>.stl"`: the triangles lying on a patch cut from the
  part's own surface (centroid within `tol`, default 0.01 mm). Use it to colour
  a downloaded organic model by its features: cut the mesh along its creases
  and name the pieces (`parts/halloween_mushroom/segment.py`: cap, stem, gills,
  spots). A box only follows a feature square to the axes; a patch follows a
  spot on a curved cap. Check the pieces in `views.png`, because a crease
  angle too loose merges a feature into its neighbour.
- **`assemble`:** several objects become the parts of one object, each in its
  own filament: an inlay. As separate objects, a part resting on another reads
  to the slicer as an unsupported overhang. Build each colour as its own
  object, overshoot the cut that makes room for it, and assemble them
  (`parts/WanderingInn-bookmark-klbkch`). A colour that prints face down
  changes only in the first few layers, so the purge stays small.

**One object can print differently from the rest.** `"object_overrides":
{"frame": {"outer_wall_speed": "25", ...}}` in `print.json` writes Bambu's own
per-object settings into the 3MF. It needs a colours plan, and works on an
object or an `assemble` group. A key the profile lacks is refused. First-layer
keys are refused too: sliced, Studio applied every per-object speed except the
first layer's, which is plate-wide, so those go in `overrides`
(`parts/WanderingInn-bookmark-klbkch`'s slow frame).

**`./cad check` slices every colour part with the Bambu Studio CLI** and FAILs
unless each plate uses the planned filaments and each split switches on the
first layer above it. It reports each plate's switches and their purge, and
WARNs past 100 on a plate; the spirit box's painted dial once sliced to 187.
It's cached by the 3MF's hash. Every failure on the way
here was silent: a file that sliced, in the wrong colours. So never call a
colour plan done without that check passing. Two things it taught:
- **Per-filament settings:** every per-filament setting must be as long as the
  filament list (`colours.widen`). Studio 2.07's export leaves ~50 one entry
  long, and slot 2 then printed only at top surfaces, with no prime tower.
- **Machine G-code:** printcad's profiles carry generic start/end G-code and an
  empty filament-change routine. The P2S keeps its real ones in
  `<printer> template *.json` files the export does not merge. The app
  restores them on opening, so parts print fine. The CLI does not, so the
  check puts them back (`colours.with_machine_gcode`) before slicing.

**Cutting a colour part's waste.** Measured on `parts/halloween_mushroom`
(NOTES.md has the table): switches happen per layer, not per object. So
print several to a plate first (six cost the same switches as one), then drop
a colour, then fill the plate with single-colour pieces in colours already
loaded, which add almost no switches. Flushing into infill and thicker layers
helped little. The check reports Studio's own filament total from the G-code
("N g of filament in all"): purge plus tower is about 0.43 g a switch.

**Flush objects: `./cad flush`.** When a plate still wastes a lot, add an
object the user would like to have and let it take the purge:

```bash
./cad flush dragon.3mf --stretch ~/Downloads/fidget.3mf --with gf_bin_2x1x3:4 --each
```

- **Target:** a built part, or any Bambu Studio project with its colours set. A
  downloaded multi-colour model goes in as its designer coloured it, after the
  user has picked filaments and saved it in Studio. The input is not changed;
  the result is `out/<name>/<name>_flush.3mf`.
- **Objects:** `--with FILE[:N]`, or `--stretch FILE[:N]` to scale its height
  to the last filament change, where the purge stops. A file is a 3MF holding
  one object, or an STL; a part's name works too. Don't stretch anything that
  has to fit something else.
- **`--each`** slices one more object at a time, so the user can choose how
  many. **`--move`** lets the plate's own objects and tower move if nothing
  fits. When the user has their own layout, have them save it in Studio and run
  this on that file, without `--move`: nothing already on the plate moves.
- A part can name its own in `print.json`; `filament` (a name or slot) must be
  one the plate already prints, and defaults to the one it uses most of:

  ```json
  "flush_objects": [
    {"source": "fidget.3mf", "match_height": true},
    {"source": "gf_bin_2x1x3", "count": 4, "settings": {"wall_loops": "2"}}]
  ```

- **Tell the user what it costs.** Flush objects use more filament than they
  save and add hours. Read out the table, and offer them for what they are.
  A solid object takes far more purge than a thin-walled one. It comes out in a
  mix of the plate's colours, on top of the plate's layer height.
- "Wasted" is Studio's total less its "main" filament: purge plus prime tower.
  Don't sum `M620.10 L` from the G-code for it. L is mm of filament, written
  twice per change; read as mm3 it came out about 18% low.

**Flush volumes are flat, and Studio's are not (open, 2026-12-12).**
`colours.widen` writes 280 mm3 for every pair. Studio's auto-calc
(`src/libslic3r/FlushVolCalc.cpp`) is colour-aware: red to white is about 505
mm3 plus the printer's minimum, white to red about 178. Dark to light is likely
under-flushed (a tinted first layer of the light colour) and light to dark
over-flushed. Until printcad computes it, tell the user to press Flushing
volumes -> Auto-calc in Studio on a colour part that goes dark to light.

Per-layer colour changes (`custom_gcode_per_layer.xml`) are refused. Bambu
applies them only to plates whose objects each print in one filament, and to
the whole plate.

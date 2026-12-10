# gf_bin_2x1x3

A stock gridfinity-rebuilt bin, 2x1x3, no magnet holes — `part.json` is the
whole source. The reference CLAUDE.md points at for "trips the thin-wall and
overhang warnings by design and prints perfectly".

## The thin-wall WARN is real, and designed

`wall thickness` flags 47 of 1500 samples at exactly 0.40 mm, all at z 0–0.4
under the feet (`thin_bounds` z[0, 0.4]). A containment column through one
of them is solid from the bed to 0.4 mm and void above: the library leaves a
0.4 mm skin under each foot's hole cavity so the cavity prints without
support — one bridged layer, by design. Not a defect. The overhang WARN is
the same base profile's underside, 61% of it genuinely steep and also the
library's design.

Both are the reason `bodies`/`spec` are the only things this part declares:
it is the library's geometry, not ours to tune.

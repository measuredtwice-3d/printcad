# Printing a part tilted, on tree supports

Reverse-engineered from the BambuLab spool 2.1 desiccant store, which poses both
its baskets at 45 degrees on the plate rather than laying them flat.

## Why tilt a part at all

A box section printed flat has every wall parallel or perpendicular to the layer
plane, so each wall is a stack of layers that can peel apart along its own
length — and layer adhesion is the weak axis of an FDM part. Rotate the section
45 degrees and the layers run **diagonally across** it: no wall is a single layer
plane any more, and a load trying to split the part has to cross layers rather
than follow them.

That is worth real money on a part under load. The desiccant baskets are one of
three touch points carrying a filament rack at up to ~5 kg, and this is why they
are posed the way they are.

The cost is that a tilted box touches the bed on almost nothing — measured on
these parts, **0.8-1.2 mm2 at the first layer**. It cannot be printed that way
without help.

## What the model actually does

Two things, and it is worth keeping them apart because only one is a support.

**A sacrificial brace, in the mesh.** A separate body in the 3MF, so the slicer
prints it with the object and it comes off afterwards.

Generate it with **`./cad fins <part>`** (after `./cad build`, which it reads),
then add the resulting `fins.stl` to `part.json`'s `"objects"` list. Do not
hand-write one.

The old `buttress()` in `libs/print_buttress.scad` — a 1 mm triangular wedge
with 45 degree flanks — is **superseded**. It was a gap with no grab: it touched
the part through a neck that was meant to snap, and in PETG it yielded, welded
into the shell, and had to be carved off. A fin adds horizontal **tines**,
exactly one layer height tall, that fuse into the part and bend to a clean break.
Without them a part falls sideways away from the brace. See
`libs/support-fins/FIN-SPEC.md`.

Note that fins serve roughly two thirds of overhang regions at best; `./cad fins`
reports `unserved`, and a high count means the geometry cannot take a fin there,
not that a setting needs turning up.

**Tree supports, from settings.** The rest is the slicer's own, and the recipe
below is what makes the contact patch small enough to release cleanly.

**What is NOT a support:** the same models carry two 6 mm hemispheres each, and
those are a permanent **locating** feature — they seat the part into legs that
are not included in the reference models. Both the cartridge and the basket place
them at exactly 140.00 mm centres despite being different lengths, on the
centreline, with the flat face flush to the floor's underside and the full 6 mm
dome protruding downward. That is a foot for a socket, not something to break
off. Do not remove them and do not copy them onto a part with no matching
receiver.

## The recipe

```json
{
  "intent": "strength",
  "overrides": {
    "enable_support": "1",
    "support_type": "tree(auto)",
    "support_threshold_angle": "30",
    "support_top_z_distance": "0.2",
    "support_bottom_z_distance": "0.2",
    "support_object_xy_distance": "0.35",
    "support_object_first_layer_gap": "0.2",
    "support_interface_spacing": "0.5",
    "support_interface_top_layers": "2",
    "support_interface_bottom_layers": "2",
    "support_interface_not_for_body": "1",
    "support_remove_small_overhang": "1",
    "tree_support_branch_distance": "5",
    "tree_support_branch_diameter": "2",
    "tree_support_branch_angle": "45",
    "brim_type": "auto_brim",
    "brim_width": "5"
  }
}
```

## Why each number

| key | value | what it buys |
|---|---|---|
| `support_type` | `tree(auto)` | Branches reach up to the part instead of a solid block, so far less material and a much smaller contact area. |
| `support_top_z_distance` | 0.2 | **The release gap.** One layer of air between support and part. Drop it to 0 and the support welds on; raise it and the first bridged layer droops. |
| `support_bottom_z_distance` | 0.2 | Same gap where a branch lands *on* the part rather than the bed. |
| `support_object_xy_distance` | 0.35 | Sideways clearance, just under one 0.42 mm line width — close enough to hold, not close enough to fuse. |
| `support_object_first_layer_gap` | 0.2 | Keeps the support's own first layer off the part's. |
| `support_interface_spacing` | 0.5 | **This is what makes the "dots".** The interface layer is drawn as spaced lines rather than solid, so the part rests on a comb, not a plate. |
| `support_interface_top/bottom_layers` | 2 | Enough dense interface to be flat, few enough to snap. |
| `support_interface_not_for_body` | 1 | Interface only where support meets the part, not through the branch body — less material, faster. |
| `support_remove_small_overhang` | 1 | Skips trivial overhangs that would print fine anyway; avoids a forest of pointless branches. |
| `tree_support_branch_angle` | 45 | How far a branch may lean while still self-supporting. |
| `support_threshold_angle` | 30 | Only support faces steeper than 30 degrees from horizontal. On a 45-degree-posed part the panel faces sit *at* 45 and are self-supporting, so this stops the slicer supporting them needlessly. |
| `brim_width` | 5 | The tilted part still lands on a small footprint; the brim is what stops it being knocked off. |

## Reading the check output on a tilted part

`./cad check` measures the part **as modelled**, not as posed on the plate. On a
part meant to print tilted, expect these and do not "fix" them:

- **bed adhesion 0 mm2** — correct for the modelled pose, meaningless for the
  printed one.
- **orientation: upside down this prints better** — following it would throw away
  the diagonal layer strength the tilt exists for.
- **overhangs** inflated — the checker counts panel faces that sit at 45 degrees
  in the print pose as steep in the model pose.

To judge a tilted part honestly, transform it by the print rotation first and
measure downward-facing area then. On `dessicant_cartridge` that turned a
"3716 mm2 of steep wall" warning into 10 260 mm2 against the **stock** model's
11 542 — less overhang than the original at every threshold.

## Don't

- Don't set `enable_support` on a part whose flagged overhang is nearly all
  bridge; read the `overhang_bridge_mm2` / `overhang_wall_mm2` split first.
- Don't tilt a part that is not load-bearing. Flat is faster, needs no support,
  and wastes no filament — tilt buys layer-direction strength and nothing else.
- Don't assume a model's pose is deliberate. Check the source 3MF's own
  transform: a rotation carrying `0.7071` terms is a 45-degree pose someone
  chose, whereas an arbitrary matrix is often just where it landed on the plate.

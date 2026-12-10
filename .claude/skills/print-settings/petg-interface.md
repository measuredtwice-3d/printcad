# PETG as a support interface

PLA and PETG do not bond to each other. Printing the support *interface* — the
two or three layers that actually touch the part — in the other material gives
a support that lifts off in one piece and leaves a near-flat face, where
PLA-on-PLA welds and has to be dug out.

The technique is well established. What is not obvious, and what cost a nozzle
on this project, is that **the settings that make it work are also the settings
that stop it destroying the hotend**, and Bambu's own exported P2S defaults have
three of them set the wrong way.

## Asking for it

```json
{
  "intent": "standard",
  "support_interface": true,
  "notes": "the bracket's underside is a real steep-wall overhang"
}
```

`true` means "the other material" — PETG for a PLA part, PLA for a PETG part.
Name a preset instead if you want a specific one:

```json
{"support_interface": "Bambu PETG HF @BBL P2S 0.4 nozzle"}
```

**Name the preset for the roll actually in the AMS.** `true` resolves to
`INTERFACE_FOR`, which names Bambu's own rolls — right if that is what is
loaded, wrong if the PETG in the machine is third-party. HF in particular is a
High Flow formulation rated to 21 mm³/s, and putting an unknown roll on it is
the under-melt that packs a nozzle. See `third-party-filament.md`.

The part's own material still comes from `filament` as usual; the interface
goes into **slot 2**. `./cad build` loads both through Bambu Studio, so the
temperatures and flush temperatures are Studio's own resolved values rather
than numbers invented here.

## What it sets, and why each one

| key | value | what it buys |
|---|---|---|
| `support_interface_filament` | `2` | The interface — and only the interface — prints in slot 2. |
| `support_filament` | `0` | The support *body* stays in the part's material. Printing the whole support in PETG multiplies the filament changes for no benefit. |
| `enable_prime_tower` | `1` | **The clog.** See below. |
| `flush_into_support` | `0` | Default is `1`, which dumps the purge into the one surface that must not bond. |
| `flush_multiplier` | `1` | Full-strength purge. |
| `support_top_z_distance` | `0` | The materials will not weld, so the usual air gap is unnecessary — the part bridges onto a solid surface and still releases. This is the finish the technique exists for. |
| `support_bottom_z_distance` | `0` | Same, where a support lands on the part. |
| `support_interface_spacing` | `0` | Solid interface. With a gap you get the comb pattern, which is what you want when the support is the *same* material and must snap; here it just prints a worse surface. |
| `support_interface_top/bottom_layers` | `2` | Enough to be flat. More costs a filament change per layer. |
| `support_interface_pattern` | `rectilinear` | Predictable, and what Bambu's own guidance uses. |
| `support_object_xy_distance` | `0.35` | Unchanged from a normal support: two materials not bonding does nothing for a wall the support is printed hard against. |

## Why it clogs

A filament change has to purge somewhere. With the prime tower **off** — which
is Bambu's exported P2S default — the purge goes into the part, into the
support, or nowhere. "Nowhere" means the old material is sitting in the melt
zone while the nozzle travels to the other material's temperature:

- **PETG held at PLA's 220 °C** under-melts. It stays stiff, drags in the melt
  zone, and packs into a plug.
- **PLA held at PETG's 245–255 °C** carbonises, and the burnt residue is what
  actually blocks the nozzle.

Studio's per-filament `filament_flush_temp` is the mechanism that manages this
(PETG HF declares 240 °C; PLA leaves it at 0, meaning "no special flush
temperature"). It only helps if there is a tower to flush *into*.

`./cad check` FAILs — not warns — on a two-material interface with the tower
off, with `flush_into_support=1`, or with a purge under 200 mm³. These are
hotend damage, not a bad surface finish, so they stop the build rather than
inviting a judgement call.

## Cautions that depend on the model

**Count the filament changes before committing.** The cost of this technique is
two changes per interface layer, and each one purges ~280 mm³. That is
governed by the *model*, not the settings:

- A part with **one broad overhang** at a single height is the ideal case: a
  handful of changes, a clean face, minutes of extra time.
- A part with **interface layers scattered up the Z axis** — many small
  overhangs at many heights — pays two changes at every one of those heights.
  Twenty interface heights is ~11 g of purge, often more than the part.
- **Tall thin parts** are the worst case: the tower is printed alongside the
  part for its full height, and a tall thin tower is itself prone to knocking
  over.

Read `overhang_wall_mm2` from `report.json` first. If the steep overhang is
small or is nearly all `overhang_bridge_mm2`, reorienting the part is cheaper
than a two-material print — the same rule as ordinary supports, and it applies
harder here.

**Retractions and moisture compound.** Every change is a long retraction, and
PETG is more hygroscopic than PLA — damp PETG boils at the nozzle, spreads the
melt around the tip and sticks. A spool that has sat out is a clog risk that no
setting compensates for. Dry it.

**Heat creep.** PETG's glass transition is 70 °C against PLA's 45 °C: PETG is
the *more* forgiving of the two here, but on an enclosed printer keep the
chamber at least 10 °C under whichever is lower.

**Cancel means unload.** PETG carbonises during a pause. If a two-material
print is cancelled, unload before the material sits hot in the nozzle.

## Reading the check

```
petg interface  PASS  PLA part, PETG support interface in slot 2;
                      prime tower on, purge 280 mm3, no flush into support
```

The materials in that line are read from `filament_settings_id`, **not** from
`filament_type`. Studio's `--export-settings` flattens the type to `["PLA"]`
even when slot 2 is PETG — the same class of export defect as `printable_area`
coming back 200×200 on a 256 mm bed. `print_profile._widen_filament_keys`
re-derives it, along with `filament_map` and `filament_colour`, which Studio
also leaves at length 1 however many filaments were loaded.

## Don't

- Don't use a same-material interface. The technique works *because* the two do
  not bond; PLA against PLA welds and is worse than a plain support. Rejected at
  resolve time.
- Don't turn the prime tower off to save time or filament. That is the clog.
- Don't reduce `flush_multiplier` below 1 for the same reason — a 0.5×
  multiplier is what the reported PVA/PETG jam was running.
- Don't reach for this on a part whose flagged overhang is nearly all bridge.
- Don't use it on a part with interface layers at many heights without saying
  what the change count will cost.
- Don't print it with PETG that has been sitting out unsealed.

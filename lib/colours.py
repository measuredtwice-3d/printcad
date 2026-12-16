"""Multi-colour parts, written straight into the 3MF -- no painting in Studio.

A part's print.json may declare a ``colours`` block:

    "colours": {
      "filaments": {"grey": "#8E9089", "black": "#161616",
                    "gold": {"colour": "#F4A925", "preset": "Bambu PLA Silk+ @BBL P2S"}},
      "objects":   {"bar": "gold"},
      "plates":    {"dial": 2, "bar": 3},
      "splits":    [{"object": "dial", "above": 2.2, "to": "black"}],
      "paint":     [{"object": "dial", "filament": "gold", "facing": "up",
                     "boxes": [[x0, y0, z0, x1, y1, z1], ...]}],
      "assemble":  {"insert": ["insert_sky", "insert_ink"]}
    }

* ``filaments`` -- slots, in order; the first is every object's default. A
  plain colour uses the part's filament preset; a slot may name its own
  (PLA Silk+ beside PLA Matte), and print_profile resolves every slot's
  per-filament values from its own preset. At most four on any one plate
  (one AMS) and sixteen in all: a project can carry more than four when its
  plates are printed one at a time with spools swapped between them.
* ``objects`` -- an object printed whole in another filament.
* ``plates`` -- objects moved onto their own plates (default plate 1), so a
  plate that mixes filaments does not make another plate's layers swap too.
* ``splits`` -- the object is cut at ``above`` mm (its model coordinates, as
  printed) into two parts of ONE object; the part above prints in ``to``.
  Every layer is then printed in whichever filament occupies it: a colour
  change by geometry, with exactly one swap.
* ``paint`` -- whole triangles of an object painted another filament: those
  with their centroid inside any box (model coordinates, as spec.json uses)
  and, if ``facing`` is given, a normal within 10 degrees of up/down. Or, with
  ``surface``, those lying on a patch: an STL in the part's folder cut from
  the part's own surface (parts/halloween_mushroom/segment.py cuts one along
  the mesh's creases), matched centroid to centroid within ``tol`` mm
  (default 0.01). A box can only follow a feature square to the axes; a patch
  follows a spot on a curved cap. Boxes and a surface together paint what is
  in both. ``offset`` [dx, dy, dz] moves the patch first, for a copy of the
  object built moved by that much (parts/halloween_mushroom_x6).
* ``assemble`` -- several objects become the parts of ONE object, each keeping
  its own filament: an inlay. As separate objects, a part laid on another
  reads to the slicer as an unsupported overhang; as parts of one object the
  piece slices as one solid, exactly as a split does
  (parts/WanderingInn-bookmark-klbkch).

check() reports each plate's filament switches and the purge they cost, and
WARNs past MANY_SWITCHES on one plate.

Everything here was taken from Bambu Studio's own files and confirmed by
slicing printcad-built 3MFs with the Studio CLI and reading the G-code
(tests/test_colours.py; parts/spirit_box/NOTES.md): the formats of
model_settings.config and the paint_color codes, the plate grid, and the
per-filament keys. ``./cad check`` repeats that slice for every part with a
plan (see check()), because every failure found on the way was silent.

Splits stand in for per-layer colour changes (custom_gcode_per_layer.xml, a
"tool_change" at a height). Bambu applies those only to plates whose objects
each print in one filament (ToolOrdering's object_extruders() == 1), so a
painted or split object loses them, and a change recolours everything else on
its plate too. A split colours one object by geometry, needs no plate to
itself, and Studio verifiably switches once, on the first layer above it.

The way here was misleading for a while: early CLI slices moved changes to
the top layer, and the cause turned out to be this module's own profile --
per-filament keys left one entry long, which made filament 2 one Studio would
not print except at a top surface and gave it no prime tower (see widen). The checker is untouched by plates: it reads each object's
raw mesh, and plate moves go only into the 3MF's <item transform>, beside the
centring print_profile already puts there.
"""

from __future__ import annotations

import json
import math
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

# Bambu lays plates out in a grid, a fifth of a bed apart (LOGICAL_PART_PLATE_GAP),
# ceil(sqrt(n)) columns wide, rows running towards -y. Verified against a
# five-plate project (tarot_cards): every object lands inside its plate.
PLATE_GAP = 1 / 5

# Keys Studio reads one value PER FILAMENT. Derived, not guessed: the keys
# that hold exactly one entry per filament in three Bambu-saved projects with
# 3, 3 and 4 filaments (two Studio versions), plus the ones Studio's own
# --export-settings widens when given three filaments. Its export leaves the
# rest one entry long, and a three-slot project with one-entry keys does not
# slice ("Failed slicing the model"). close_additional_fan_first_x_layers and
# additional_fan_full_speed_layer were added 2026-11-13: one entry per filament
# in five Bambu-saved P2S projects of 2-4 filaments, and the P2S layer_change
# template indexes both by current_filament_id. The six in PER_FILAMENT_29 came
# with Studio 2.9 (2026-12-16): new keys in the P2S filament presets with no
# filament_ prefix, exported as one-entry lists (a diff of the 2.7 and 2.9
# preset trees). The second row: one entry per filament in a six-filament
# project saved by Studio 2.9.2.65 itself (2026-12-16), though no filament
# preset defines them, so per_filament_keys() can't find them in the presets.
PER_FILAMENT_29 = frozenset({
    "effect_plate_temp", "effect_plate_temp_initial_layer", "fins_extrude_safe_temp",
    "impact_strength_z", "override_process_overhang_speed", "pre_start_fan_time",
    "close_optional_fan_first_x_layers", "first_x_layer_optional_fan_speed",
    "first_x_layer_part_fan_speed", "ironing_fan_speed", "min_temperature_when_ec",
    "optional_cooling_fan_speed", "optional_fan_full_speed_layer",
})
PER_FILAMENT = PER_FILAMENT_29 | frozenset({
    "activate_air_filtration", "additional_cooling_fan_speed",
    "additional_fan_full_speed_layer", "chamber_temperatures",
    "close_additional_fan_first_x_layers",
    "close_fan_the_first_x_layers", "complete_print_exhaust_fan_speed", "cool_plate_temp",
    "cool_plate_temp_initial_layer", "counter_coef_2", "counter_coef_3",
    "counter_limit_max", "counter_limit_min", "default_filament_colour",
    "during_print_exhaust_fan_speed", "enable_overhang_bridge_fan",
    "enable_pressure_advance", "eng_plate_temp", "eng_plate_temp_initial_layer",
    "fan_cooling_layer_time", "fan_max_speed", "fan_min_speed", "filament_colour",
    "filament_cooling_before_tower", "filament_cost", "filament_density",
    "filament_diameter", "filament_end_gcode", "filament_extruder_variant",
    "filament_flow_ratio", "filament_ids", "filament_is_support", "filament_map",
    "filament_max_volumetric_speed", "filament_minimal_purge_on_wipe_tower",
    "filament_ramming_travel_time", "filament_retraction_distances_when_cut",
    "filament_scarf_gap", "filament_scarf_height", "filament_scarf_length",
    "filament_scarf_seam_type", "filament_self_index", "filament_settings_id",
    "filament_shrink", "filament_soluble", "filament_start_gcode", "filament_type",
    "filament_vendor", "first_x_layer_fan_speed", "full_fan_speed_layer", "hole_coef_2",
    "hole_coef_3", "hole_limit_max", "hole_limit_min", "hot_plate_temp",
    "hot_plate_temp_initial_layer", "long_retractions_when_ec", "nozzle_temperature",
    "nozzle_temperature_initial_layer", "nozzle_temperature_range_high",
    "nozzle_temperature_range_low", "overhang_fan_speed", "overhang_fan_threshold",
    "overhang_threshold_participating_cooling", "pressure_advance",
    "reduce_fan_stop_start_freq", "required_nozzle_HRC", "retraction_distances_when_ec",
    "slow_down_for_layer_cooling", "slow_down_layer_time", "slow_down_min_speed",
    "supertack_plate_temp", "supertack_plate_temp_initial_layer",
    "temperature_vitrification", "textured_plate_temp", "textured_plate_temp_initial_layer",
})

# Studio's default purge between two filaments, mm3 (its 1-filament export
# carries 280 everywhere off the diagonal). Studio recomputes from the colours
# if asked ("Flushing volumes" -> Auto-calc).
FLUSH_MM3 = "280"
# One AMS holds four spools, so one plate prints at most four filaments. A
# project may name more -- each plate is mapped to the AMS when it is sent,
# and spools are swapped between plates -- up to Studio's own sixteen.
AMS_SLOTS = 4
MAX_FILAMENTS = 16
# A purge per switch: FLUSH_MM3 of PLA at ~1.24 g/cm3.
PURGE_G = float(FLUSH_MM3) * 1.24 / 1000
# Past this many switches on one plate the purge outweighs most parts.
# spirit_box's painted dial sliced to 187 changes and a 78 g purge.
MANY_SWITCHES = 100


@dataclass
class Plan:
    names: list[str]                      # filament names, slot order
    colours: list[str]                    # "#RRGGBB" per slot
    all_objects: list[str] = field(default_factory=list)
    objects: dict[str, int] = field(default_factory=dict)   # object -> slot (1-based)
    plates: dict[str, int] = field(default_factory=dict)    # object -> plate (1-based)
    splits: list[dict] = field(default_factory=list)        # {object, above, slot}
    paint: list[dict] = field(default_factory=list)         # {object, slot, facing, boxes, surface, tol}
    presets: list = field(default_factory=list)             # Bambu preset per slot, or None
    groups: dict[str, list[str]] = field(default_factory=dict)  # one object of these parts
    settings: dict[str, dict] = field(default_factory=dict)     # object -> its own process values

    def preset_list(self, default: str) -> list[str]:
        """The preset each slot loads: its own, else the part's."""
        return [p or default for p in (self.presets or [None] * self.n)]

    def plate_slots(self) -> dict[int, set[int]]:
        """The filament slots each plate prints."""
        out: dict[int, set[int]] = {}
        for o in self.all_objects:
            out.setdefault(self.plate_of(o), set()).add(self.objects.get(o, 1))
        for job in self.paint:
            out.setdefault(self.plate_of(job["object"]), set()).add(job["slot"])
        for sp in self.splits:
            out.setdefault(self.plate_of(sp["object"]), set()).add(sp["slot"])
        return out

    @property
    def n(self) -> int:
        return len(self.names)

    def slot(self, name: str, where: str) -> int:
        if name not in self.names:
            raise SystemExit(f"{where}: no filament named {name!r} (declared: {self.names})")
        return self.names.index(name) + 1

    def plate_of(self, obj: str) -> int:
        return self.plates.get(obj, 1)

    @property
    def n_plates(self) -> int:
        return max([1, *self.plates.values()])


def parse(block: dict, objects: list[str], where: str = "print.json colours") -> Plan:
    """Validate a colours block against the part's object names."""
    fil = block.get("filaments") or {}
    if not fil:
        raise SystemExit(f"{where}: declares no filaments")
    if len(fil) > MAX_FILAMENTS:
        raise SystemExit(f"{where}: {len(fil)} filaments; Studio takes at most {MAX_FILAMENTS}")
    colours, presets = [], []
    for nm, spec in fil.items():
        # "#RRGGBB", or {"colour": "#RRGGBB", "preset": "Bambu PLA Matte @BBL P2S"}
        # for a slot that is not the part's own filament preset.
        c, preset = (spec.get("colour"), spec.get("preset")) if isinstance(spec, dict) else (spec, None)
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(c)):
            raise SystemExit(f"{where}: filament {nm!r} colour {c!r} is not #RRGGBB")
        colours.append(str(c).upper())
        presets.append(preset)
    plan = Plan(list(fil), colours, list(objects), presets=presets)

    def obj(o, what):
        if o not in objects:
            raise SystemExit(f"{where}: {what} names object {o!r}, not one of {objects}")
        return o

    for o, f in (block.get("objects") or {}).items():
        plan.objects[obj(o, "objects")] = plan.slot(f, where)
    for o, p in (block.get("plates") or {}).items():
        if not isinstance(p, int) or p < 1:
            raise SystemExit(f"{where}: plate for {o!r} must be a whole number from 1")
        plan.plates[obj(o, "plates")] = p
    used = set(plan.plates.values()) | {1}
    if used != set(range(1, plan.n_plates + 1)):
        raise SystemExit(f"{where}: plates must be numbered 1..n with none empty, got {sorted(used)}")
    for sp in block.get("splits") or []:
        o = obj(sp.get("object"), "splits")
        above = float(sp["above"])
        if above <= 0:
            raise SystemExit(f"{where}: split height for {o!r} must be above the bed")
        if any(x["object"] == o for x in plan.splits):
            raise SystemExit(f"{where}: {o!r} is split twice; one split per object")
        plan.splits.append({"object": o, "above": above, "slot": plan.slot(sp["to"], where)})
    if "changes" in block:
        raise SystemExit(f"{where}: 'changes' (per-layer colour changes) is not supported -- "
                         "Studio drops them on painted or split objects and applies them to "
                         "the whole plate; use 'splits', which colour one object by geometry")
    for p in block.get("paint") or []:
        o = obj(p.get("object"), "paint")
        facing = p.get("facing")
        if facing not in (None, "up", "down"):
            raise SystemExit(f"{where}: paint facing must be 'up', 'down' or omitted")
        boxes = p.get("boxes") or []
        surface = p.get("surface")
        if (not boxes and not surface) or any(len(b) != 6 for b in boxes):
            raise SystemExit(f"{where}: paint needs boxes of [x0, y0, z0, x1, y1, z1], "
                             "or a surface (a patch STL in the part's folder)")
        if any(x["object"] == o for x in plan.splits):
            raise SystemExit(f"{where}: {o!r} is both split and painted; one or the other")
        plan.paint.append({"object": o, "slot": plan.slot(p["filament"], where),
                           "facing": facing, "boxes": [[float(v) for v in b] for b in boxes],
                           "surface": surface, "tol": float(p.get("tol", 0.01)),
                           "offset": [float(v) for v in (p.get("offset") or [0, 0, 0])]})
        if len(plan.paint[-1]["offset"]) != 3:
            raise SystemExit(f"{where}: paint offset must be [dx, dy, dz]")
    # "assemble": several objects become the parts of ONE Bambu object, each
    # part in its own filament -- an inlay. As separate objects, a part laid on
    # top of another is an unsupported overhang to the slicer; as parts of one
    # object it is one solid, exactly as a split is.
    for g, members in (block.get("assemble") or {}).items():
        if g in objects:
            raise SystemExit(f"{where}: assemble name {g!r} is already an object's name")
        if not isinstance(members, list) or len(members) < 2:
            raise SystemExit(f"{where}: assemble {g!r} needs a list of two or more objects")
        for o in members:
            obj(o, f"assemble {g!r}")
            if any(o in ms for ms in plan.groups.values()):
                raise SystemExit(f"{where}: {o!r} is in two assemble groups")
            if any(x["object"] == o for x in plan.splits + plan.paint):
                raise SystemExit(f"{where}: {o!r} is assembled and also split or painted")
        if len({plan.plate_of(o) for o in members}) != 1:
            raise SystemExit(f"{where}: assemble {g!r} has parts on different plates")
        plan.groups[g] = list(members)
    for p, slots in sorted(plan.plate_slots().items()):
        if len(slots) > AMS_SLOTS:
            raise SystemExit(f"{where}: plate {p} prints {len(slots)} filaments "
                             f"({', '.join(plan.names[s - 1] for s in sorted(slots))}); "
                             f"one AMS holds {AMS_SLOTS}")
    return plan


def load(part_dir: Path, objects: list[str]) -> Plan | None:
    """The part's colours plan, or None if print.json declares none."""
    p = Path(part_dir) / "print.json"
    if not p.exists():
        return None
    pj = json.loads(p.read_text())
    block = pj.get("colours")
    if not block:
        if pj.get("object_overrides"):
            raise SystemExit(f"{p}: object_overrides are written with a colours plan; "
                             "declare one (a single filament is enough)")
        return None
    plan = parse(block, objects, f"{p}: colours")
    for job in plan.paint:
        if job.get("surface"):
            s = Path(part_dir) / job["surface"]
            if not s.is_file():
                raise SystemExit(f"{p}: paint surface {job['surface']!r} is not a file in {part_dir}")
            job["surface"] = str(s)
    # Per-object process values, as Bambu stores them: <metadata> lines in the
    # object's own block of model_settings.config, scalar even where the
    # project-wide value is a list (read off Bambu-saved projects, 2026-10-19).
    for o, vals in (pj.get("object_overrides") or {}).items():
        if o not in objects and o not in plan.groups:
            raise SystemExit(f"{p}: object_overrides names {o!r}, not an object "
                             f"or assemble group ({objects + list(plan.groups)})")
        if any(o in ms for ms in plan.groups.values()):
            raise SystemExit(f"{p}: object_overrides on {o!r}, a part of an assemble "
                             "group; set them on the group")
        # Verified by slicing (the Klbkch bookmark's frame, 2026-10-19): every
        # other speed applied per object, but the first layer stayed at the
        # plate's 50/105 mm/s. Studio prints the first layer plate-wide.
        plate_wide = [k for k in vals if k.startswith("initial_layer")]
        if plate_wide:
            raise SystemExit(f"{p}: object_overrides on {o!r} sets {plate_wide}; Studio "
                             "ignores first-layer settings per object, so set them in "
                             "'overrides', where they apply to every plate")
        plan.settings[o] = {k: (v[0] if isinstance(v, list) else v) for k, v in vals.items()}
    return plan


def paint_code(slot: int) -> str:
    """Bambu's paint_color value for a whole, unsplit triangle.

    The value is a TriangleSelector bitstream written as hex, read from the
    end. Unsplit, it is two bits of "no children" and then the state: states
    1 and 2 fit in the next two bits ("4", "8"); 3 and up are an escape (0b11)
    followed by a nibble of state - 3 ("0C", "1C", ...). Read off Bambu's own
    files -- the spirit box download carries "4", "8" and "0C" -- and matched
    by blender-3mf-repair's decoder.
    """
    if slot < 1:
        raise ValueError("filament slots start at 1")
    if slot <= 2:
        return str(slot * 4)
    return f"{slot - 3:X}C"


def plate_origin(plate: int, n_plates: int, bed_x: float, bed_y: float) -> tuple[float, float]:
    """Where Bambu puts plate `plate`'s front-left corner, in the 3MF's frame."""
    cols = max(1, math.ceil(math.sqrt(n_plates)))
    col, row = (plate - 1) % cols, (plate - 1) // cols
    return col * bed_x * (1 + PLATE_GAP), -row * bed_y * (1 + PLATE_GAP)


_preset_keys_cache: frozenset | None = None


def per_filament_keys() -> frozenset:
    """Every key Studio holds one value per filament for.

    Studio keeps everything a filament preset defines once per loaded
    filament, so the set comes from the installed presets themselves (the
    default filament's full inherits chain reaches fdm_filament_common, which
    defines them all), plus the hand-derived PER_FILAMENT. The hand list alone
    went stale twice: Studio 2.9 added six un-prefixed keys, and eight more
    (hole_coef_1, counter_coef_1, cooling_slowdown_logic ...) had been missing
    since 2.7. Without Studio installed, PER_FILAMENT is all there is.
    """
    global _preset_keys_cache
    if _preset_keys_cache is None:
        import print_profile
        try:
            keys = set(print_profile.filament_preset(print_profile.DEFAULT_FILAMENT))
            _preset_keys_cache = frozenset(keys - print_profile._PRESET_META)
        except print_profile.ProfileUnavailable:
            _preset_keys_cache = frozenset()
    return PER_FILAMENT | _preset_keys_cache


def widen(cfg: dict, plan: Plan) -> dict:
    """Make a settings dict say N filaments everywhere Studio reads per filament.

    ``cfg`` comes from a Studio export with all N filaments loaded (see
    print_profile.base_profile's ``extra``), which resolves some per-filament
    keys itself; whatever is still one entry long is repeated -- every slot is
    the same preset, so slot 1's value is every slot's value.
    """
    cfg = dict(cfg)
    n = plan.n
    # PER_FILAMENT, and every filament_* list besides: Studio 2.07 has ~50
    # per-filament keys newer than the reference projects -- filament_printable,
    # filament_nozzle_map, filament_volume_map, filament_prime_volume among them
    # -- and left one entry long they made slot 2 a filament Studio would not
    # print except at a top surface. A 1 -> 2 split on a slab printed every
    # layer grey and only its top black; widened, it switched where it should.
    per = per_filament_keys()
    for k, v in list(cfg.items()):
        if (k in per or k.startswith("filament_")) and isinstance(v, list) \
                and len(v) == 1 and n > 1:
            cfg[k] = v * n
    cfg["filament_colour"] = list(plan.colours)
    # One nozzle on a P2S: every filament maps to it. A map of 1..n points
    # filaments 2..n at nozzles that do not exist.
    cfg["filament_map"] = ["1"] * n
    cfg["flush_volumes_matrix"] = ["0" if i == j else FLUSH_MM3
                                  for i in range(n) for j in range(n)]
    cfg["flush_volumes_vector"] = ["140"] * (2 * n)
    if mixes(plan):
        cfg["enable_prime_tower"] = "1"
    for k in ("wipe_tower_x", "wipe_tower_y"):
        v = cfg.get(k)
        if isinstance(v, list) and v:
            cfg[k] = (v * plan.n_plates)[:max(plan.n_plates, len(v))]
    return cfg


def mixes(plan: Plan) -> bool:
    """Does any plate print more than one filament? Then it needs a prime tower."""
    if plan.splits or plan.paint:
        return True
    return any(len(s) > 1 for s in plan.plate_slots().values())


def _layer_top(above: float, cfg: dict) -> float:
    """The top of the first layer printed entirely above `above` mm."""
    first = float(cfg.get("initial_layer_print_height", 0.2))
    lh = float(cfg.get("layer_height", 0.2))
    if above < first:
        return first
    k = math.floor((above - first) / lh + 1e-6) + 1
    return round(first + k * lh, 4)


def apply(threemf: Path, plan: Plan, cfg: dict) -> dict:
    """Write the plan into a built 3MF, in place. Returns a summary for the log."""
    z = zipfile.ZipFile(threemf)
    members = {n: z.read(n) for n in z.namelist()}
    z.close()
    xml = members["3D/3dmodel.model"].decode("utf-8")

    ids = {name: oid for oid, name in re.findall(r'<object id="(\d+)" name="([^"]+)"', xml)}
    try:
        area = cfg.get("printable_area") or ["0x0", "256x0", "256x256", "0x256"]
        bed_x, bed_y = (float(v) for v in area[2].split("x"))
    except (ValueError, IndexError, AttributeError):
        bed_x = bed_y = 256.0

    # ---- objects' meshes: bounds for centring each plate, faces for paint
    meshes = {}
    for name, oid in ids.items():
        m = re.search(rf'<object id="{oid}"[^>]*>.*?</object>', xml, re.S)
        verts = [tuple(map(float, v)) for v in
                 re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', m.group(0))]
        meshes[name] = (m, verts)

    # ---- plates: move each plate's group to that plate's centre
    moved = {}
    if plan.plates:
        groups: dict[int, list[str]] = {}
        for name in ids:
            groups.setdefault(plan.plate_of(name), []).append(name)
        import print_profile
        for p, names in groups.items():
            # Where the group is now, in the plate frame (item transforms
            # applied): print_profile has already centred the whole part on
            # plate 1, so this must not assume where the model's origin was.
            x0, x1, y0, y1 = print_profile.item_bounds(xml, {ids[nm] for nm in names})
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            ox, oy = plate_origin(p, plan.n_plates, bed_x, bed_y)
            # centre the group on its own plate
            for nm in names:
                moved[nm] = (ox + bed_x / 2 - cx, oy + bed_y / 2 - cy)

        def shift(m: re.Match) -> str:
            oid, tr = m.group(1), m.group(2)
            name = next((n for n, i in ids.items() if i == oid), None)
            if name not in moved:
                return m.group(0)
            p = tr.split()
            p[9] = f"{float(p[9]) + moved[name][0]:.6f}"
            p[10] = f"{float(p[10]) + moved[name][1]:.6f}"
            return m.group(0).replace(tr, " ".join(p))

        xml = re.sub(r'<item [^>]*?objectid="(\d+)"[^>]*?transform="([^"]+)"', shift, xml)

    # ---- paint: whole triangles, by centroid and facing
    painted = {}
    for job in plan.paint:
        name = job["object"]
        m, verts = meshes[name]
        block = m.group(0)
        code = paint_code(job["slot"])
        count = 0
        on_patch = _on_surface(block, verts, job) if job.get("surface") else None
        index = -1

        def paint(t: re.Match) -> str:
            nonlocal count, index
            index += 1
            a, b, c = (verts[int(t.group(i))] for i in (1, 2, 3))
            cen = [(a[i] + b[i] + c[i]) / 3 for i in range(3)]
            if on_patch is not None and not on_patch[index]:
                return t.group(0)
            if job["boxes"] and not any(all(bx[i] <= cen[i] <= bx[i + 3] for i in range(3))
                                        for bx in job["boxes"]):
                return t.group(0)
            if job["facing"]:
                u = [b[i] - a[i] for i in range(3)]
                v = [c[i] - a[i] for i in range(3)]
                nz = u[0] * v[1] - u[1] * v[0]
                nn = math.sqrt(sum(x * x for x in (u[1] * v[2] - u[2] * v[1],
                                                   u[2] * v[0] - u[0] * v[2], nz))) or 1.0
                cos = nz / nn
                if (job["facing"] == "up" and cos < 0.985) or (job["facing"] == "down" and cos > -0.985):
                    return t.group(0)
            count += 1
            body = re.sub(r'\s*paint_color="[^"]*"', "", t.group(0)[:-2])
            return f'{body} paint_color="{code}"/>'

        new_block = re.sub(r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"[^>]*/>', paint, block)
        xml = xml.replace(block, new_block)
        meshes[name] = (re.search(rf'<object id="{ids[name]}"[^>]*>.*?</object>', xml, re.S), verts)
        painted[name] = painted.get(name, 0) + count
        if count == 0:
            raise SystemExit(f"colours: paint on {name!r} selected no triangles — "
                             "check its boxes, or its surface patch, are in that "
                             "object's model coordinates")
    # ---- splits: one object, two parts, the upper in another filament
    parts: dict[str, list[tuple[str, str, int]]] = {}    # object -> [(part id, name, slot)]
    for sp in plan.splits:
        xml, parts[sp["object"]] = _split(xml, ids, sp, plan)
    # ---- assemble: several objects become the parts of one object
    top = dict(ids)                                       # what model_settings lists
    for g, names in plan.groups.items():
        xml, gid = _assemble(xml, ids, g, names)
        for nm in names:
            top.pop(nm)
        top[g] = gid
        parts[g] = [(ids[nm], nm, plan.objects.get(nm, 1)) for nm in names]
    members["3D/3dmodel.model"] = xml.encode("utf-8")

    # ---- model_settings.config: each object's filament, and the plates
    out = ['<?xml version="1.0" encoding="UTF-8"?>', "<config>"]
    for name, oid in sorted(top.items(), key=lambda kv: int(kv[1])):
        out += [f'  <object id="{oid}">',
                f'    <metadata key="name" value="{name}"/>',
                f'    <metadata key="extruder" value="{plan.objects.get(name, 1)}"/>']
        for k, v in plan.settings.get(name, {}).items():
            # Studio drops a key it does not know without a word, so a typo
            # would ship as a setting that never applied.
            if k not in cfg:
                raise SystemExit(f"colours: object_overrides for {name!r} sets {k!r}, "
                                 "which is not a key in this part's profile")
            out.append(f'    <metadata key="{k}" value="{v}"/>')
        for pid, pname, slot in parts.get(name, []):
            out += [f'    <part id="{pid}" subtype="normal_part">',
                    f'      <metadata key="name" value="{pname}"/>',
                    f'      <metadata key="extruder" value="{slot}"/>',
                    "    </part>"]
        out.append("  </object>")
    for p in range(1, plan.n_plates + 1):
        out += ["  <plate>", f'    <metadata key="plater_id" value="{p}"/>',
                '    <metadata key="plater_name" value=""/>',
                '    <metadata key="locked" value="false"/>']
        for name, oid in sorted(top.items(), key=lambda kv: int(kv[1])):
            if plan.plate_of(plan.groups[name][0] if name in plan.groups else name) == p:
                out += ["    <model_instance>", f'      <metadata key="object_id" value="{oid}"/>',
                        '      <metadata key="instance_id" value="0"/>', "    </model_instance>"]
        out.append("  </plate>")
    out.append("</config>")
    members["Metadata/model_settings.config"] = ("\n".join(out) + "\n").encode("utf-8")

    # ---- prime tower: one position per plate, in the widest free strip
    towers = {}
    if mixes(plan) and "Metadata/project_settings.config" in members:
        settings = json.loads(members["Metadata/project_settings.config"])
        towers = _tower_positions(plan, ids, meshes, moved, settings, bed_x, bed_y)
        settings["wipe_tower_x"] = [f"{towers[p][0]:g}" for p in range(1, plan.n_plates + 1)]
        settings["wipe_tower_y"] = [f"{towers[p][1]:g}" for p in range(1, plan.n_plates + 1)]
        members["Metadata/project_settings.config"] = json.dumps(settings, indent=4).encode("utf-8")

    tmp = threemf.with_suffix(".3mf.tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zz:
        for n, data in members.items():
            zz.writestr(n, data)
    tmp.replace(threemf)
    return {"plates": {n: plan.plate_of(n) for n in ids}, "painted": painted,
            "splits": [(sp["object"], sp["above"], plan.names[sp["slot"] - 1]) for sp in plan.splits],
            "towers": towers}


def _on_surface(block: str, verts: list, job: dict) -> list[bool]:
    """Per triangle of an object's block: does its centroid lie on the job's patch?

    The patch is cut from the same mesh the build exports, so a triangle of it
    has a centroid matching one of the object's to within float noise; its
    neighbours' centroids sit a triangle's width away. ``tol`` sits between.
    """
    import numpy as np
    import trimesh
    from scipy.spatial import cKDTree
    patch = trimesh.load(job["surface"], force="mesh", process=False)
    tri = np.array(re.findall(r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"', block), dtype=int)
    cen = np.asarray(verts, dtype=float)[tri].mean(axis=1)
    dist, _ = cKDTree(patch.triangles_center + np.asarray(job.get("offset") or [0, 0, 0])).query(cen)
    return list(dist <= job["tol"])


def _split(xml: str, ids: dict, sp: dict, plan: Plan) -> tuple[str, list]:
    """Cut one object's mesh at a height into two capped parts of that object.

    The original object becomes a components object (its build item and id
    are untouched); the parts are new mesh objects defined before it, as a 3MF
    requires. The lower part keeps the object's name, so spec.json entries for
    it still apply; the upper is "<name> <filament>".
    """
    import uuid

    import numpy as np
    import trimesh

    name, oid = sp["object"], ids[sp["object"]]
    m = re.search(rf'<object id="{oid}"[^>]*>.*?</object>', xml, re.S)
    block = m.group(0)
    verts = np.array(re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', block), float)
    faces = np.array(re.findall(r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"', block), int)
    mesh = trimesh.Trimesh(verts, faces, process=False)
    zc = sp["above"]
    if not mesh.bounds[0][2] < zc < mesh.bounds[1][2]:
        raise SystemExit(f"colours: split of {name!r} at {zc} mm is outside it "
                         f"(z {mesh.bounds[0][2]:.2f}..{mesh.bounds[1][2]:.2f})")
    # Intersected with two boxes meeting at the cut, by manifold: closed by
    # construction. trimesh's slice_plane(cap=True) left both halves of the
    # spirit box dial open -- its cap does not stitch to a section with ~70
    # letter-shaped holes in it.
    (x0, y0, z0), (x1, y1, z1) = mesh.bounds
    halves = []
    for lo_z, hi_z in ((z0 - 1, zc), (zc, z1 + 1)):
        cut = trimesh.creation.box(bounds=[[x0 - 1, y0 - 1, lo_z], [x1 + 1, y1 + 1, hi_z]])
        halves.append(trimesh.boolean.intersection([mesh, cut], engine="manifold"))
    lower, upper = halves
    for part, side in ((lower, "below"), (upper, "above")):
        if not part.is_watertight:
            raise SystemExit(f"colours: splitting {name!r} at {zc} mm left the part "
                             f"{side} open; move the split off a horizontal face")
    top_id = max(int(i) for i in re.findall(r'<object id="(\d+)"', xml))
    upper_name = f"{name} {plan.names[sp['slot'] - 1]}"
    base = plan.objects.get(name, 1)
    new, comps, parts = [], [], []
    for k, (part, pname, slot) in enumerate(((lower, name, base), (upper, upper_name, sp["slot"]))):
        pid = str(top_id + 1 + k)
        vs = "".join(f'<vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>' for x, y, z in part.vertices)
        ts = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in part.faces)
        new.append(f'<object id="{pid}" name="{pname}" type="model" p:UUID="{uuid.uuid4()}">'
                   f"<mesh><vertices>{vs}</vertices><triangles>{ts}</triangles></mesh></object>")
        comps.append(f'<component objectid="{pid}" p:UUID="{uuid.uuid4()}"/>')
        parts.append((pid, pname, slot))
    head = re.match(r"<object [^>]*>", block).group(0)
    holder = f"{head}<components>{''.join(comps)}</components></object>"
    return xml.replace(block, "".join(new) + holder), parts


def _assemble(xml: str, ids: dict, group: str, names: list[str]) -> tuple[str, str]:
    """Make `names` the parts of one new object called `group`.

    The members stay mesh objects; a components object referencing them is
    added after them, as a 3MF requires, and takes the first member's build
    item. The other members' items go: as components they are not printed on
    their own. Every member carries the same item transform -- print_profile's
    centring and, when the group is on another plate, the same plate move --
    so one item places them all exactly where they were.
    """
    import uuid

    gid = str(max(int(i) for i in re.findall(r'<object id="(\d+)"', xml)) + 1)
    comps = "".join(f'<component objectid="{ids[nm]}" p:UUID="{uuid.uuid4()}"/>' for nm in names)
    holder = (f'<object id="{gid}" name="{group}" type="model" p:UUID="{uuid.uuid4()}">'
              f"<components>{comps}</components></object>")
    xml = xml.replace("</resources>", holder + "</resources>", 1)
    for k, nm in enumerate(names):
        item = re.search(rf'<item [^>]*?objectid="{ids[nm]}"[^>]*?/>', xml)
        if item is None:
            raise SystemExit(f"colours: no build item for {nm!r} to assemble into {group!r}")
        if k == 0:
            new = re.sub(r'objectid="\d+"', f'objectid="{gid}"', item.group(0))
            new = re.sub(r'p:UUID="[^"]+"', f'p:UUID="{uuid.uuid4()}"', new)
            new = re.sub(r'partnumber="[^"]*"', f'partnumber="{group}"', new)
            xml = xml.replace(item.group(0), new, 1)
        else:
            xml = xml.replace(item.group(0), "", 1)
    return xml, gid


def gcode_summary(gcode: str) -> dict:
    """What a plate's G-code actually prints: the filaments its header says it
    uses, and every filament switch with the layer it happens on.

    A P2S switch is ``M620 S<n>A`` (0-based) once the printer's own change
    routine is in place; the start routine's initial load comes before the
    first layer and is not a switch. ``S255`` is the end routine unloading.
    """
    used, z, switches, time, grams = [], None, [], None, None
    for line in gcode.splitlines():
        # Studio's own total, model + purge + prime tower, one entry per filament.
        # The check once quoted switches x FLUSH_MM3 instead: 22 g, where the
        # mushroom's G-code said 27.8 g (parts/halloween_mushroom).
        if grams is None and line.startswith("; total filament weight [g] :"):
            try:
                grams = round(sum(float(v) for v in line.split(":", 1)[1].split(",") if v.strip()), 2)
            except ValueError:
                pass
        if line.startswith("; filament: "):
            used = [int(v) for v in line[12:].split(",") if v.strip().isdigit()]
        if time is None and "total estimated time:" in line:
            time = line.split("total estimated time:")[1].split(";")[0].strip()
        m = re.match(r"; Z_HEIGHT: ([\d.]+)", line)
        if m:
            z = float(m.group(1))
        m = re.match(r"^M620 S(\d+)A", line)
        if m and z is not None and m.group(1) != "255":
            switches.append((round(z, 3), int(m.group(1)) + 1))
    return {"used": used, "switches": switches, "time": time, "grams": grams}


def expected(plan: Plan, cfg: dict) -> dict:
    """Per plate: the filaments it should use, and the switches it must make."""
    out = {p: {"used": set(), "changes": []} for p in range(1, plan.n_plates + 1)}
    for o in plan.all_objects:
        out[plan.plate_of(o)]["used"].add(plan.objects.get(o, 1))
    for job in plan.paint:
        out[plan.plate_of(job["object"])]["used"].add(job["slot"])
    for sp in plan.splits:
        p = plan.plate_of(sp["object"])
        out[p]["used"].add(sp["slot"])
        out[p]["changes"].append((_layer_top(sp["above"], cfg), sp["slot"]))
    return out


def compare(plan: Plan, cfg: dict, plates: dict[int, dict]) -> list[str]:
    """Problems, in words, between the plan and what Studio sliced."""
    problems = []
    for p, want in expected(plan, cfg).items():
        got = plates.get(p)
        if got is None:
            problems.append(f"plate {p} was not sliced")
            continue
        if set(got["used"]) != want["used"]:
            problems.append(f"plate {p} uses filaments {sorted(got['used'])}, "
                            f"planned {sorted(want['used'])}")
        for top, slot in want["changes"]:
            at = [z for z, s in got["switches"] if s == slot]
            if not at:
                problems.append(f"plate {p} never switches to {plan.names[slot - 1]}")
            elif abs(min(at) - top) > 0.01:
                problems.append(f"plate {p} switches to {plan.names[slot - 1]} at "
                                f"{min(at)} mm, planned {top} mm")
    return problems


def with_machine_gcode(cfg: dict) -> dict:
    """The printer's real start/end/change routines put back into a settings dict.

    printcad's Studio export carries generic stand-ins for them, because the
    P2S keeps its routines in separate "<printer> template <key>.json" files
    the export does not merge. The Studio app restores them when it opens a
    3MF -- parts print fine -- but the CLI slices what the file says. With no
    change routine a switch comes out as a bare "M1020 S<n>", with none of the
    printer's own routine around it: not what the printer will run, and not
    the "M620 S<n>A" that gcode_summary reads. A slice meant to show what the
    app will do needs them back.

    The templates are the ones the machine preset's chain ``include``s, which
    for the 0.2 nozzle are the 0.4's: it inherits them, and ships none of
    its own named after itself.
    """
    import print_profile

    cfg = dict(cfg)
    prof = print_profile.profiles_dir()
    if prof is None:
        return cfg
    printer = cfg.get("printer_settings_id") or print_profile.PRINTER_SETTINGS_ID
    try:
        chain = print_profile.preset_chain("machine", printer)
    except print_profile.ProfileUnavailable:
        return cfg
    # Nearest include wins, as nearest anything does in a preset chain.
    for d in reversed(chain):
        for inc in d.get("include") or []:
            f = prof / "machine" / f"{inc}.json"
            if not f.exists():
                continue
            for k, v in json.loads(f.read_text()).items():
                if k.endswith("gcode") and isinstance(v, str):
                    cfg[k] = v
    return cfg


def slice_with_studio(threemf: Path) -> tuple[dict, dict[int, dict]]:
    """Slice every plate with the Studio CLI. Returns (result.json, per-plate summaries)."""
    result, plates = slice_gcode(threemf)
    return result, {p: gcode_summary(g) for p, g in plates.items()}


def slice_gcode(threemf: Path) -> tuple[dict, dict[int, str]]:
    """Slice every plate with the Studio CLI. Returns (result.json, per-plate G-code)."""
    import shutil
    import tempfile

    import print_profile

    work = Path(tempfile.mkdtemp(dir=print_profile.studio_workdir()))
    try:
        with zipfile.ZipFile(threemf) as z:
            members = {n: z.read(n) for n in z.namelist()}
        cfg = json.loads(members["Metadata/project_settings.config"])
        members["Metadata/project_settings.config"] = json.dumps(
            with_machine_gcode(cfg), indent=4).encode("utf-8")
        with zipfile.ZipFile(work / "in.3mf", "w", zipfile.ZIP_DEFLATED) as zz:
            for n, data in members.items():
                zz.writestr(n, data)
        print_profile._run_studio(["--outputdir", ".", "--slice", "0",
                                   "--export-3mf", "sliced.3mf", "in.3mf"], work)
        rj = work / "result.json"
        result = json.loads(rj.read_text()) if rj.exists() else {
            "return_code": None, "error_string": "Studio wrote no result.json"}
        plates = {}
        if (work / "sliced.3mf").exists():
            with zipfile.ZipFile(work / "sliced.3mf") as zs:
                for n in zs.namelist():
                    m = re.fullmatch(r"Metadata/plate_(\d+)\.gcode", n)
                    if m:
                        plates[int(m.group(1))] = zs.read(n).decode("utf-8", errors="replace")
        return result, plates
    finally:
        shutil.rmtree(work, ignore_errors=True)


def check(report, threemf: Path, name: str) -> None:
    """The colour plan, proven by slicing: each plate's filaments and where each split switches.

    Every way this has gone wrong so far was silent -- a layer change moved to
    the top layer, a change dropped, a profile Studio would not slice -- so the
    only evidence that a plan prints as written is a slice. Cached by the
    3MF's hash: the slice takes Studio a couple of minutes.
    """
    import hashlib

    import build
    import inspect_mesh

    objects = [o["name"] for o in build.config_of(name).get("objects") or []] or [name]
    try:
        plan = load(build.part_dir(name), objects)
    except SystemExit as e:
        report.check("colours", inspect_mesh.FAIL, str(e))
        return
    if not plan or Path(threemf).suffix != ".3mf":
        return
    import print_profile

    if print_profile.studio_root() is None:
        report.check("colours", inspect_mesh.WARN,
                     "Bambu Studio is not installed here, so the colour plan was not "
                     "verified by slicing")
        return
    import version

    # The members' hash, not the file's: the build stamp changes with every
    # commit and must not force a re-slice of an unchanged part.
    sha = version.content_hash(Path(threemf))
    cache = Path(threemf).parent / "colours_verified.json"
    if cache.exists():
        prior = json.loads(cache.read_text())
        if prior.get("sha256") == sha:
            report.check("colours", prior["status"], prior["detail"])
            return
    with zipfile.ZipFile(threemf) as z:
        if "Metadata/project_settings.config" not in z.namelist():
            # Studio is installed but the build could not get a profile out of
            # it, so the 3MF is geometry only. This crashed ./cad check (and
            # setup.sh's self-test) instead of saying so.
            report.check("colours", inspect_mesh.WARN,
                         "the 3MF has no print settings (Studio could not make a profile: "
                         "see the build output), so the colour plan was not verified by slicing")
            return
        cfg = json.loads(z.read("Metadata/project_settings.config"))
    result, plates = slice_with_studio(Path(threemf))
    if result.get("return_code") != 0:
        status = inspect_mesh.FAIL
        detail = f"Studio could not slice it: {result.get('error_string')}"
    else:
        problems = compare(plan, cfg, plates)
        status = inspect_mesh.FAIL if problems else inspect_mesh.PASS
        if problems:
            detail = "sliced, but not as planned: " + "; ".join(problems)
        else:
            parts, many = [], []
            for p in sorted(plates):
                sw = plates[p]["switches"]
                g = plates[p].get("grams")
                notes = ([f"{len(sw)} switches"] if sw else []) \
                    + ([f"{g:g} g of filament in all"] if g is not None
                       else [f"~{len(sw) * PURGE_G:.0f} g purged"] if sw else []) \
                    + ([plates[p]["time"]] if plates[p].get("time") else [])
                parts.append(f"plate {p} {'+'.join(plan.names[s - 1] for s in plates[p]['used'])}"
                             + (f" ({', '.join(notes)})" if notes else ""))
                if len(sw) > MANY_SWITCHES:
                    many.append(p)
            detail = "sliced by Studio as planned: " + ", ".join(parts)
            if many:
                status = inspect_mesh.WARN
                detail += (f" — plate {', '.join(map(str, many))} switches more than "
                           f"{MANY_SWITCHES} times; every switch is a purge")
    cache.write_text(json.dumps({"sha256": sha, "status": status, "detail": detail}, indent=1))
    report.check("colours", status, detail)


TOWER_MARGIN = 15.0


def _tower_positions(plan: Plan, ids: dict, meshes: dict, moved: dict,
                     settings: dict, bed_x: float, bed_y: float) -> dict:
    """Front-left corner of each plate's prime tower, in plate coordinates.

    Studio's default (15, 220) sits near the back edge, and a three-filament
    tower grows deeper than the 36 mm left there: the CLI refused the slice
    with "G-code outside of the printable area". The tower grows towards +y
    from its corner, so it goes at the front, in whichever side strip beside
    the plate's objects is wider.
    """
    width = float(settings.get("prime_tower_width", 35) or 35)
    out = {}
    for p in range(1, plan.n_plates + 1):
        names = [n for n in ids if plan.plate_of(n) == p]
        xs = [v[0] + bed_x / 2 + moved.get(n, (0, 0))[0] for n in names for v in meshes[n][1]]
        ox, _ = plate_origin(p, plan.n_plates, bed_x, bed_y)
        x0, x1 = (min(xs) - ox, max(xs) - ox) if xs else (bed_x / 2, bed_x / 2)
        left, right = x0, bed_x - x1
        if max(left, right) < width + 2 * TOWER_MARGIN:
            raise SystemExit(f"colours: no room for a prime tower beside plate {p}'s objects "
                             f"({left:.0f} mm left, {right:.0f} mm right of them)")
        x = TOWER_MARGIN if left >= right else x1 + TOWER_MARGIN
        out[p] = (round(x, 1), TOWER_MARGIN)
    return out

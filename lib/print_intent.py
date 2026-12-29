"""Turn print *intent* into P2S print settings.

A part knows things about how it wants to be printed that its geometry does not
say: whether this is a throwaway fit check or the real thing, whether it will
take load, whether a visible face has to look good. That intent belongs next to
the part, not in somebody's memory at slicing time -- so it lives in
``parts/<name>/print.json`` and is resolved here into concrete settings.

    {"intent": "strength", "notes": "bracket takes the full arm load"}

Intent is a starting point, not a straitjacket: any key in ``overrides`` is
applied afterwards and wins, so a part with one unusual requirement does not
have to abandon the preset to express it.

Everything produced here is clamped to what the P2S can actually do
(``clamp_to_machine``). Asking for a 0.35mm layer or 600mm/s walls produces
numbers the machine will silently not honour, which is worse than being told
the request was out of range.
"""

from __future__ import annotations

import json
from pathlib import Path

PROJ = Path(__file__).resolve().parent.parent

# --- P2S hardware limits ---------------------------------------------------
# From resources/profiles/BBL/machine/Bambu Lab P2S 0.4 nozzle.json and its
# inherited fdm_bbl_3dp_001_common, for the stock 0.4mm hardened steel nozzle.
NOZZLE = 0.4
MIN_LAYER = 0.08
MAX_LAYER = 0.28               # 0.7 * nozzle; Studio rejects thicker
# mm/s, machine_max_speed_x/y: 600 in Studio 2.7's P2S profile, 1000 in 2.9's.
# The flow ceiling below is lower at any practical layer height, and Studio
# clamps to the loaded machine's own limit when slicing, so this only stops a
# typo; it follows the version printcad is tested on (STUDIO-VERSIONS).
MAX_SPEED_XY = 1000.0
MAX_ACCEL = 20000.0            # mm/s^2

# The real ceiling on speed for PLA is not the motion system but how fast the
# hotend can melt: filament_max_volumetric_speed is 21 mm^3/s for PLA Basic on
# the P2S. At a 0.42mm line and 0.2mm layer that is about 250mm/s, well under
# the 600mm/s the gantry can move -- so a "fast" preset that asks for 500mm/s
# walls is asking for something the machine cannot deliver.
PLA_MAX_VOLUMETRIC = 21.0

# Bambu's outer wall and top surface line on every P2S 0.4 process. Its inner
# walls and infill are 0.45, so their true ceiling is 7 % lower still; Studio
# applies that itself when slicing.
#
# Between 2026-09 and 2026-12-28 this said 0.4, "verified across all 34 built
# 3MFs". They all did say 0.4: they all carried Studio's compiled-in default,
# because the export had lost Bambu's own value (print_profile, point 3). A
# number read back out of our own files proves nothing about Bambu's.
LINE_WIDTH = 0.42


def speed_ceiling(layer_height: float, line_width: float = LINE_WIDTH,
                  volumetric: float = PLA_MAX_VOLUMETRIC) -> float:
    """The fastest a solid extrusion can actually go, in mm/s.

    Flow is line_width * layer_height * speed; past the hotend's volumetric
    limit the slicer just slows the move down anyway.
    """
    return volumetric / (line_width * layer_height)


# --- the house setting ------------------------------------------------------
# The one place every part departs from Bambu's process on purpose. Bambu's P2S
# processes use the Classic wall generator, which drops whatever is thinner
# than a line. Every printcad part so far printed with Arachne, which narrows
# its lines to fit (it came in by accident, as Studio's compiled-in default),
# and the crests, lettering and thin petals here were designed and judged on
# it. A part that wants Classic says so in its overrides.
HOUSE = {"wall_generator": "arachne"}

# --- presets ---------------------------------------------------------------
# Each is a set of deltas against the chosen Bambu process profile, expressed
# in Studio's own key names and its string-valued convention.
PRESETS: dict[str, dict] = {
    "prototype": {
        "_process": "0.24mm Standard @BBL P2S",
        "_why": "fit checks and throwaway iterations - fastest that still measures true",
        "layer_height": "0.24",
        "wall_loops": "2",
        "sparse_infill_density": "10%",
        "top_shell_layers": "3",
        "bottom_shell_layers": "2",
        "sparse_infill_pattern": "gyroid",
    },
    "standard": {
        "_process": "0.20mm Standard @BBL P2S",
        "_why": "the default - balanced, what most parts should print at",
        "layer_height": "0.2",
        "wall_loops": "2",
        "sparse_infill_density": "15%",
        "top_shell_layers": "4",
        "bottom_shell_layers": "3",
        "sparse_infill_pattern": "gyroid",
    },
    "quality": {
        "_process": "0.12mm High Quality @BBL P2S",
        "_why": "visible surfaces and fine detail - slower, finer layers",
        "layer_height": "0.12",
        "wall_loops": "3",
        "sparse_infill_density": "15%",
        "top_shell_layers": "5",
        "bottom_shell_layers": "4",
        "sparse_infill_pattern": "gyroid",
        # Bambu's own 0.12 High Quality profile runs the outer wall at 60 mm/s
        # against Standard's 200, and per the print-settings skill that 3x drop
        # -- not the thin layers -- is where most of the surface finish comes
        # from. This preset used to override it to 120, which quietly discarded
        # the main mechanism the intent exists to provide while still paying the
        # full per-layer time cost of 0.12 mm. Bambu's figure is kept.
        "outer_wall_speed": "60",
        "top_surface_speed": "120",
    },
    "strength": {
        "_process": "0.20mm Standard @BBL P2S",
        "_why": "load-bearing - more walls and infill, slower for layer bonding",
        "layer_height": "0.2",
        # Walls carry far more load than infill on an FDM part: 4 perimeters
        # beats raising infill density for the same added mass.
        "wall_loops": "4",
        "sparse_infill_density": "40%",
        "top_shell_layers": "5",
        "bottom_shell_layers": "4",
        # Cubic is stiff in all three axes, unlike gyroid's more isotropic but
        # softer structure.
        "sparse_infill_pattern": "cubic",
        "outer_wall_speed": "150",
        "inner_wall_speed": "200",
        # Slower and hotter bonds layers better, which is the weak axis.
        # +5 C over the LOADED filament's own temperature (resolve()). This was
        # a fixed ["225"] -- PLA Basic's 220 + 5 -- until 2026-12-19, when
        # curtain_rod_cup asked for PETG Basic (stock 250) and the file said
        # 225: every PETG strength part (both wreath hangers) had been printing
        # 25 C colder than Bambu's own preset, the opposite of this intent.
        "_nozzle_bump": 5,
    },
}

INTENTS = [k for k in PRESETS]


# --- other nozzles ---------------------------------------------------------
# A part prints on another nozzle by saying so: {"nozzle": 0.2} in print.json.
# Each intent keeps the SAME shell thickness in millimetres as at 0.4 -- two
# 0.4 walls are 0.8 mm, four 0.22 walls are 0.88 -- so "standard" means the
# same part whichever nozzle prints it. The processes and limits are Bambu's
# own, from machine/Bambu Lab P2S 0.2 nozzle.json and process/*0.2 nozzle.json.
PRESETS_02: dict[str, dict] = {
    "prototype": {
        "_process": "0.12mm Balanced Quality @BBL P2S 0.2 nozzle",
        "_why": PRESETS["prototype"]["_why"],
        "layer_height": "0.12",
        "wall_loops": "4",
        "sparse_infill_density": "10%",
        "top_shell_layers": "6",
        "bottom_shell_layers": "4",
        "sparse_infill_pattern": "gyroid",
    },
    "standard": {
        "_process": "0.10mm Standard @BBL P2S 0.2 nozzle",
        "_why": PRESETS["standard"]["_why"],
        "layer_height": "0.1",
        "wall_loops": "4",
        "sparse_infill_density": "15%",
        "top_shell_layers": "8",
        "bottom_shell_layers": "6",
        "sparse_infill_pattern": "gyroid",
    },
    "quality": {
        "_process": "0.08mm High Quality @BBL P2S 0.2 nozzle",
        "_why": PRESETS["quality"]["_why"],
        "layer_height": "0.08",
        "wall_loops": "5",
        "sparse_infill_density": "15%",
        "top_shell_layers": "8",
        "bottom_shell_layers": "6",
        "sparse_infill_pattern": "gyroid",
        # Bambu's 0.2 High Quality outer wall, as at 0.4. Its top surface
        # (150) is past the 113 mm/s a 0.08 x 0.22 line can melt at 2 mm3/s.
        "outer_wall_speed": "60",
        "top_surface_speed": "100",
    },
    "strength": {
        "_process": "0.10mm Standard @BBL P2S 0.2 nozzle",
        "_why": PRESETS["strength"]["_why"],
        "layer_height": "0.1",
        "wall_loops": "7",
        "sparse_infill_density": "40%",
        "top_shell_layers": "10",
        "bottom_shell_layers": "8",
        "sparse_infill_pattern": "cubic",
        "_nozzle_bump": PRESETS["strength"]["_nozzle_bump"],
    },
}


class Nozzle:
    """What depends on the nozzle: its layer range, its line, its flow, its intents."""

    def __init__(self, diameter: float, min_layer: float, max_layer: float,
                 line_width: float, pla_volumetric: float, presets: dict):
        self.diameter = diameter
        self.min_layer = min_layer
        self.max_layer = max_layer
        self.line_width = line_width
        self.pla_volumetric = pla_volumetric
        self.presets = presets


NOZZLES = {
    0.4: Nozzle(NOZZLE, MIN_LAYER, MAX_LAYER, LINE_WIDTH, PLA_MAX_VOLUMETRIC, PRESETS),
    # filament_max_volumetric_speed is 2 mm3/s for PLA Basic, Matte, Silk and
    # Silk+ "@BBL P2S 0.2 nozzle" alike: a tenth of 0.4's.
    0.2: Nozzle(0.2, 0.04, 0.14, 0.22, 2.0, PRESETS_02),
}


# --- PETG as a support interface -------------------------------------------
# PLA and PETG do not bond to each other. Printing the support *interface* --
# the two or three layers that actually touch the part -- in the other material
# gives a support that lifts off in one piece and leaves a near-flat face,
# where PLA-on-PLA welds and has to be dug out.
#
# The technique is well established. What is not obvious is that the settings
# which make it work are also the settings that stop it destroying the hotend,
# and the default profile has three of them set the wrong way. This is a
# recorded clog on this project, not a hypothetical.

# The interface material for a given part material. PETG for a PLA part is the
# arrangement this project defaults to; the reverse is supported because three
# parts here (the desiccant family) already print PETG bodies.
INTERFACE_FOR = {
    "PLA": "Bambu PETG HF @BBL P2S 0.4 nozzle",
    "PETG": "Bambu PLA Basic @BBL P2S",
}


# --- third-party filament ---------------------------------------------------
# A roll Bambu has no profile for still has to print. Naming the nearest stock
# preset is not enough when the roll's own label contradicts it, so the part
# carries the differences in print.json's ``filament_overrides`` and they are
# written over whatever Studio resolved.
#
# These reach the printer only because ``filament_settings_id`` now carries
# PRESET_SUFFIX: without it Studio matches the stock name, loads its own
# values and drops these silently (print_profile._finalise).

# Giantarm PETG 1.75mm, bought before the P2S, sealed until 2026-09-11.
#
# Base it on Generic PETG rather than either Bambu PETG profile. "HF" is High
# Flow -- a different formulation with its own flow-calibration coefficients
# (hole_coef_*, counter_coef_*, visible only in that profile), running 21 mm3/s
# where Generic PETG runs 12. Asking an unknown roll to melt at nearly double
# the generic rate is the under-melt that packs a nozzle.
#
# Every number here is from the spool label; nothing is invented:
#   PETG 1.75mm +/- 0.03, 325m +/- 10m per 1kg, printing temp 220-250 C.
# The label states no bed temperature and no drying advice.
GIANTARM_PETG = {
    # Generic PETG @BBL P2S runs 255 C -- ABOVE this roll's own 250 C ceiling.
    # 240 sits inside the stated range with margin at both ends, which is the
    # conservative choice for a roll that has never been temperature-towered.
    "nozzle_temperature": ["240"],
    "nozzle_temperature_initial_layer": ["245"],
    # Under Generic PETG's 12 and far under HF's 21. An unknown roll that may
    # still hold moisture is the wrong place to chase flow.
    "filament_max_volumetric_speed": ["10"],

    # --- the bed ---------------------------------------------------------
    # Studio's export flattens every plate temperature to the PLA value (45),
    # exactly as it flattens filament_type to ["PLA"] -- verified in the cached
    # profile for Generic PETG itself, which comes back at 45 where Bambu's
    # own "Generic PETG @base" plainly declares 70. PETG on a 45 C bed warps
    # and lifts, and on a 165 mm part that is already short of bed contact it
    # is the difference between a print and a scrape-off.
    #
    # 70 is "Generic PETG @base"'s figure -- the preset this roll is actually
    # based on. Its own parent, fdm_filament_pet, says 80; the chain disagrees
    # with itself, and 70 is both the resolved value and the safer of the two
    # for a roll that has never been printed. The spool label gives no bed
    # temperature at all, so there is no third source to break the tie.
    #
    # All three plate families are set: curr_bed_type decides which one Studio
    # reads, and leaving the other two at 45 would put a PLA bed temperature
    # one plate-change away.
    "hot_plate_temp": ["70"],
    "hot_plate_temp_initial_layer": ["70"],
    "textured_plate_temp": ["70"],
    "textured_plate_temp_initial_layer": ["70"],
    "eng_plate_temp": ["70"],
    "eng_plate_temp_initial_layer": ["70"],

    # --- cooling ---------------------------------------------------------
    # Studio's export flattens the cooling block to PLA's values, exactly as it
    # flattens filament_type and the plate temperatures. Verified against the
    # cached profile for Generic PETG itself, which comes back with PLA's
    # numbers where Bambu's own "Generic PETG @base" plainly declares its own.
    #
    # This is what produced material curling up above the nozzle path and being
    # struck on the next pass, on the first real print:
    #
    #   key                      shipped   Bambu's PETG   what it costs
    #   slow_down_layer_time        5           12        a small layer never
    #                                                     slows for cooling
    #   overhang_fan_threshold     95%         10%        the overhang fan
    #                                                     effectively never runs
    #   fan_min_speed              20          40         half the cooling floor
    #   fan_cooling_layer_time     60          30
    #   fan_max_speed             100          90
    #
    # Every value here is Bambu's own for this filament family -- none invented.
    "slow_down_layer_time": ["12"],
    "fan_cooling_layer_time": ["30"],
    "fan_min_speed": ["40"],
    "fan_max_speed": ["90"],
    "overhang_fan_speed": ["90"],
    "overhang_fan_threshold": ["10%"],
    # PETG strings between islands; stopping and starting the fan makes it
    # worse. fdm_filament_pet sets this and the export dropped it.
    "reduce_fan_stop_start_freq": ["1"],
}

# Speeds for this roll, in Studio's process vocabulary rather than filament.
#
# The clamp now holds everything to the roll's own 208 mm/s ceiling (10 mm3/s at
# a 0.4 mm line and 0.12 mm layer), which stops the hotend starving. It does not
# give a small layer time to cool, and the first print showed that it needs it.
#
# So these go BELOW the ceiling deliberately -- roughly Bambu's PETG-ish pacing
# rather than its PLA pacing. Slower than strictly necessary is the right
# default for a roll that has never been temperature-towered.
GIANTARM_PETG_SPEEDS = {
    "inner_wall_speed": "100",
    "sparse_infill_speed": "120",
    "internal_solid_infill_speed": "120",
    "gap_infill_speed": "120",
    "top_surface_speed": "80",
    "support_speed": "100",
    "initial_layer_infill_speed": "80",
    # outer_wall_speed is left to the intent preset: `quality` sets 60, which is
    # Bambu's own High Quality figure and already slow. Overriding it here would
    # silently discard the mechanism that intent exists to provide.
}

# The base preset the overrides are applied to.
GIANTARM_PETG_BASE = "Generic PETG @BBL P2S"

# Purge volume per filament change, in mm^3. Bambu's own default matrix is 280
# between any two distinct slots and that is what the number below matches --
# it is not a figure invented here. Too small a purge is the single most
# reported cause of a PLA/PETG interface clog: the transition leaves a plug of
# half-mixed material that carbonises at the other filament's temperature.
PURGE_VOLUME = 280

# Below this the transition is not reliably clean.
MIN_PURGE_VOLUME = 200

SUPPORT_INTERFACE_SETTINGS: dict[str, str] = {
    "enable_support": "1",
    "support_type": "tree(auto)",
    # Slot 2 is the interface material; slot 1 (the part's own) stays the
    # support BODY. Interfacing only is the whole point -- printing the entire
    # support in PETG would multiply the filament changes for no benefit.
    "support_interface_filament": "2",
    "support_filament": "0",

    # --- the three that caused the clog ---------------------------------
    # A filament change has to purge somewhere. With the prime tower off, the
    # purge goes into the part, into the support, or nowhere -- and "nowhere"
    # means the old material sits in the melt zone while the nozzle comes up to
    # the new material's temperature. PETG left at PLA temperature under-melts
    # and packs; PLA left at PETG temperature carbonises.
    "enable_prime_tower": "1",
    # Flushing PETG into the PLA support contaminates the exact interface the
    # technique depends on, and it is ON by default.
    "flush_into_support": "0",
    "flush_into_objects": "0",
    "flush_into_infill": "0",
    # A full-strength purge. Halving this to save filament is the other half of
    # the clog story: a 0.5x multiplier is what the reported PVA/PETG jam was
    # running. Bambu's own default is 1.
    "flush_multiplier": "1",

    # --- the geometry that makes it release -----------------------------
    # PLA and PETG will not weld, so the usual air gap is unnecessary: a zero
    # gap gives the part a solid surface to bridge onto and it still lifts off.
    # This is the quality the technique exists for.
    "support_top_z_distance": "0",
    "support_bottom_z_distance": "0",
    "support_interface_spacing": "0",
    "support_bottom_interface_spacing": "0",
    "support_interface_top_layers": "2",
    "support_interface_bottom_layers": "2",
    "support_interface_pattern": "rectilinear",
    # Sideways clearance is unchanged from a normal support: the materials not
    # bonding does nothing for a wall the support is printed hard against.
    "support_object_xy_distance": "0.35",
    "support_interface_not_for_body": "1",
}


def support_interface_filament(part_filament: str | None) -> tuple[str, str]:
    """(interface preset, part material) for a part printed in `part_filament`.

    Raises if the part's material has no interface partner -- guessing one is
    how a clog happens.
    """
    import print_profile

    part_id = part_filament or print_profile.DEFAULT_FILAMENT
    material = print_profile.filament_type_of(part_id)
    interface = INTERFACE_FOR.get(material)
    if interface is None:
        raise SystemExit(
            f"support_interface: no interface material known for {material}\n"
            f"  the part prints in {part_id!r}\n"
            f"  PLA/PETG mutual support is what this supports; name the "
            f"interface filament explicitly to use anything else"
        )
    return interface, material


# --- adhesion ---------------------------------------------------------------
# A part that lifts at the corners or lets go of the plate asks for help in
# print.json, by group:
#
#     "adhesion": true                         fans and first_layer
#     "adhesion": {"fans": true, "brim": 5}    any groups; brim width in mm
#
# None is on by default because each costs something: fans soften detail in
# the first 0.6 mm (so not for face-down art), first_layer slows the first
# layer's infill, and a brim has to be cut off the finished part.
ADHESION_GROUPS = ("fans", "first_layer", "brim")

# Bambu's own early cooling for the materials it expects to warp: PETG HF, ABS
# and PAHT-CF @BBL P2S all keep the part fan off for 3 layers and the aux fans
# at 0 over them, where PLA stops the part fan for 1 layer and runs the aux
# fans at 40 %. On the P2S both aux fans (P2, and P10 on the left) are set by
# the printer's own layer_change template from these additional_* keys -- a
# CLI slice on 2026-11-13 ran P10 at 40 % on layer 1 and at
# additional_cooling_fan_speed after. Studio 2.9's optional_* keys drive a
# second aux fan the P2S does not have, and its template never reads them.
#
# Per-filament keys, written one entry long: merge() gives every slot the
# value, so a colour part's first layers cool the same in every filament.
ADHESION_FANS: dict[str, list[str]] = {
    "close_fan_the_first_x_layers": ["3"],
    "close_additional_fan_first_x_layers": ["3"],
    "first_x_layer_fan_speed": ["0"],
}

# first_layer is read off Bambu's own process chain, never written here,
# because it depends on the nozzle: every P2S process inherits a first-layer
# line wider than the nozzle (0.5 mm at 0.4, 0.25 at 0.2). Every part gets that
# line now; naming it here keeps it if an override narrows line_width. What the
# group changes is the first layer's infill, which runs at the chain's first-layer WALL
# speed rather than its own (50 rather than 105 mm/s at 0.4), so it has time
# to wet the plate.
#
# The brim is outer_only at the chain's 0.1 mm gap; 0 would print the brim
# fused to the part's bottom edge.
#
# DELIBERATELY ABSENT: brim ears. Studio's brim_ears draws ears only at points
# placed by hand with its brim-ears tool (Brim.cpp make_brim_ears reads
# model_object()->brim_points, in 2.7.1 and 2.9.1 alike), so a 3MF that asks
# for brim_ears without writing those points prints no brim at all.
ADHESION_BRIM_WIDTH = 5.0       # mm, Bambu's own brim_width in every P2S chain


def adhesion_groups(name: str, want) -> dict:
    """The groups print.json's "adhesion" asks for, as {group: value}."""
    if want is True:
        return {"fans": True, "first_layer": True}
    if not isinstance(want, dict):
        raise SystemExit(
            f"parts/{name}/print.json: adhesion must be true or an object of "
            f"groups ({', '.join(ADHESION_GROUPS)}), not {want!r}"
        )
    unknown = sorted(set(want) - set(ADHESION_GROUPS))
    if unknown:
        raise SystemExit(
            f"parts/{name}/print.json: unknown adhesion group(s) {', '.join(unknown)}\n"
            f"choose from: {', '.join(ADHESION_GROUPS)}"
        )
    brim = want.get("brim")
    if brim is not None and brim is not False and brim is not True and not (
            isinstance(brim, (int, float)) and brim > 0):
        raise SystemExit(
            f"parts/{name}/print.json: adhesion brim must be a width in mm or "
            f"true (Bambu's {ADHESION_BRIM_WIDTH:g} mm), not {brim!r}"
        )
    return {k: v for k, v in want.items() if v}


def _apply_adhesion(name: str, want, process: str,
                    overrides: dict) -> tuple[dict, list[str]]:
    """Fold the adhesion groups print.json asks for into `overrides`."""
    import print_profile

    groups = adhesion_groups(name, want)
    overrides = dict(overrides)
    notes = []
    if groups.get("fans"):
        overrides.update(ADHESION_FANS)
        notes.append("adhesion: part fan off and aux fans at 0 for the first 3 layers")
    if groups.get("first_layer") or groups.get("brim"):
        chain = print_profile.process_preset(process)
    if groups.get("first_layer"):
        overrides["initial_layer_line_width"] = chain["initial_layer_line_width"]
        # Studio 2.9 split first-layer infill into its own width, and
        # initial_layer_line_width no longer covers it.
        if "initial_layer_infill_line_width" in chain:
            overrides["initial_layer_infill_line_width"] = chain["initial_layer_infill_line_width"]
        overrides["initial_layer_infill_speed"] = chain["initial_layer_speed"]
        notes.append(f"adhesion: first layer in {chain['initial_layer_line_width']} mm "
                     f"lines, infill at {_first(chain['initial_layer_speed'])} mm/s")
    brim = groups.get("brim")
    if brim:
        width = ADHESION_BRIM_WIDTH if brim is True else float(brim)
        overrides["brim_type"] = "outer_only"
        overrides["brim_width"] = _fmt(width)
        overrides["brim_object_gap"] = chain["brim_object_gap"]
        notes.append(f"adhesion: {width:g} mm outer brim, "
                     f"{chain['brim_object_gap']} mm off the part")
    return overrides, notes


def merge(settings: dict, overrides: dict) -> dict:
    """`overrides` written over `settings`, a one-entry list given every slot.

    A one-entry list is one value for each entry of the list it replaces: per
    filament on a colour part, per extruder variant on a P2S speed. Written as
    given it leaves the other slots short, which is what made slot 2 print only
    at top surfaces (colours.widen).

    A longer list that is still SHORTER than the one it replaces is padded with
    its own last entry. Studio 2.9 gave the P2S a third extruder variant (E3D
    High Flow, after Standard and High Flow), so a part written for 2.7's two
    (crucifix_double's ["20", "20"]) would otherwise land one entry short; the
    E3D hotend takes the High Flow value, as Bambu's own 2.9 presets do.
    Anything else is written exactly as given.
    """
    out = dict(settings)
    for k, v in overrides.items():
        cur = out.get(k)
        if isinstance(v, list) and v and isinstance(cur, list) and 1 <= len(v) < len(cur):
            v = list(v) + [v[-1]] * (len(cur) - len(v))
        out[k] = v
    return out


# Every ABSOLUTE extrusion-speed key a P2S process profile ships, read off a
# built 3MF rather than invented. Percentage-valued speeds
# (small_perimeter_speed "50%", vertical_shell_speed "80%") are deliberately
# absent: they are relative to a speed that is already clamped, so scaling them
# again would compound the reduction.
#
# This list was five keys long, and the one speed that actually exceeded the
# ceiling on a real print -- gap_infill_speed at 230 mm/s -- was not in it.
SPEED_KEYS = (
    "initial_layer_speed",
    "initial_layer_infill_speed",
    "outer_wall_speed",
    "inner_wall_speed",
    "sparse_infill_speed",
    "internal_solid_infill_speed",
    "top_surface_speed",
    "gap_infill_speed",
    "support_speed",
    "support_interface_speed",
    "bridge_speed",
)


def clamp_to_machine(settings: dict,
                     volumetric: float = PLA_MAX_VOLUMETRIC,
                     nozzle: float = NOZZLE) -> tuple[dict, list[str]]:
    """Bring settings inside what the P2S can do. Returns (settings, notes).

    `volumetric` is the loaded filament's own flow ceiling in mm3/s. It used to
    be hard-coded to PLA's 21, which is the bug this parameter exists to fix:
    the Giantarm PETG roll is capped at 10, giving a 208 mm/s ceiling at a
    0.12 mm layer where PLA's is 437 -- so every speed in the file sailed
    through unchecked and the hotend ran saturated. Parts that name no filament
    still get PLA's figure, which is what 31 of the 35 parts here want.

    Notes are surfaced to the user rather than swallowed -- a clamped value
    means the request was not honoured as written, and that is worth saying.
    """
    s = dict(settings)
    notes: list[str] = []
    noz = NOZZLES[nozzle]

    lh = _as_float(s.get("layer_height"))
    if lh is not None:
        if lh > noz.max_layer:
            notes.append(f"layer_height {lh} above P2S max {noz.max_layer} for a "
                         f"{nozzle}mm nozzle - clamped")
            lh = noz.max_layer
        elif lh < noz.min_layer:
            notes.append(f"layer_height {lh} below P2S min {noz.min_layer} for a "
                         f"{nozzle}mm nozzle - clamped")
            lh = noz.min_layer
        s["layer_height"] = _fmt(lh)

    if lh:
        ceiling = speed_ceiling(lh, line_width=noz.line_width, volumetric=volumetric)
        for key in SPEED_KEYS:
            given = s.get(key)
            raw = _first(given)
            # A percentage is relative to an already-clamped speed; clamping it
            # too would apply the reduction twice.
            if isinstance(raw, str) and raw.strip().endswith("%"):
                continue
            v = _as_float(raw)
            if v is None:
                continue
            if v > MAX_SPEED_XY:
                notes.append(f"{key} {v} above machine max {MAX_SPEED_XY}mm/s - clamped")
                v = MAX_SPEED_XY
            if v > ceiling:
                notes.append(
                    f"{key} {v}mm/s exceeds the flow ceiling "
                    f"({ceiling:.0f}mm/s at {lh}mm layer, {volumetric}mm3/s) "
                    "- the slicer would slow it down anyway; clamped"
                )
                v = ceiling
            # Keep the shape: most P2S speeds are one per extruder variant
            # (["50", "50"]), and writing one back as a bare string turned
            # crucifix_double's ["20", "20"] into "20" in the 3MF.
            s[key] = [_fmt(v)] * len(given) if isinstance(given, list) else _fmt(v)

    return s, notes


def _first(v):
    return v[0] if isinstance(v, list) and v else v


def _as_float(v):
    try:
        return float(_first(v))
    except (TypeError, ValueError):
        return None


def _fmt(v: float) -> str:
    return f"{v:g}"


def stock_nozzle_temperature(process: str, filament: str | None,
                             nozzle: float = NOZZLE) -> float | None:
    """The nozzle temperature Studio resolves for this filament, or None.

    None when the profile can't be resolved (no Studio): the file then keeps
    the filament's own temperature rather than a guessed one.
    """
    try:
        try:
            from print_profile import base_profile, DEFAULT_FILAMENT
        except ModuleNotFoundError:
            from lib.print_profile import base_profile, DEFAULT_FILAMENT
        cfg = base_profile(process, filament or DEFAULT_FILAMENT, nozzle=nozzle)
    except Exception:
        return None
    return _as_float(cfg.get("nozzle_temperature"))


def load_intent(name: str) -> dict:
    """Read parts/<name>/print.json, or {} if the part does not declare one."""
    import build

    f = build.PARTS / name / "print.json"
    return json.loads(f.read_text()) if f.exists() else {}


def nozzle_of(name: str) -> float:
    """The nozzle a part prints on: print.json's "nozzle", else the stock 0.4."""
    want = load_intent(name).get("nozzle", NOZZLE)
    for d in NOZZLES:
        if abs(float(want) - d) < 1e-6:
            return d
    raise SystemExit(
        f"parts/{name}/print.json: no P2S profiles for a {want} mm nozzle\n"
        f"choose one of: {', '.join(str(d) for d in NOZZLES)}"
    )


def resolve(name: str) -> tuple[str, dict, list[str], str | None, str | None, dict]:
    """Work out how a part should print.

    Returns (process_profile, setting_overrides, notes, filament, filament2,
    filament_overrides). `filament` is None unless the part names one, in
    which case the caller passes it through to the profile builder.
    `filament2` is the support-interface material, set only when the part asks
    for one. `filament_overrides` are filament-side values (temperatures,
    flow) applied on top of whatever Studio resolves for the named filament --
    how a third-party roll states numbers its base preset gets wrong.
    """
    cfg = load_intent(name)
    intent = cfg.get("intent", "standard")
    if intent not in PRESETS:
        raise SystemExit(
            f"parts/{name}/print.json: unknown intent {intent!r}\n"
            f"choose one of: {', '.join(INTENTS)}"
        )

    noz = NOZZLES[nozzle_of(name)]
    preset = noz.presets[intent]
    process = preset["_process"]
    overrides = {**HOUSE, **{k: v for k, v in preset.items() if not k.startswith("_")}}

    filament = cfg.get("filament")
    filament2, notes = None, []
    want = cfg.get("support_interface")
    if want:
        filament2, overrides, notes = _apply_support_interface(
            name, want, filament, overrides)
    if cfg.get("adhesion"):
        overrides, adhesion_notes = _apply_adhesion(
            name, cfg["adhesion"], cfg.get("process", process), overrides)
        notes = notes + adhesion_notes

    # A part's own overrides win over its intent preset AND over the
    # support-interface and adhesion blocks -- a part with one unusual
    # requirement should not have to abandon any of them. The check in
    # inspect_mesh is what catches an override that reintroduces the clog.
    _warn_unknown_overrides(name, cfg.get("overrides", {}), preset, process, filament,
                            noz.diameter)
    _warn_bad_override_values(name, cfg.get("overrides", {}))
    overrides.update(cfg.get("overrides", {}))
    if "process" in cfg:
        process = cfg["process"]

    # An intent's temperature bump is relative to the filament actually loaded:
    # a fixed number is right for exactly one material. A part's own
    # nozzle_temperature (overrides or filament_overrides) still wins.
    bump = preset.get("_nozzle_bump")
    if bump and "nozzle_temperature" not in overrides:
        stock = stock_nozzle_temperature(process, filament, noz.diameter)
        if stock is not None:
            overrides["nozzle_temperature"] = [_fmt(stock + bump)]

    # Clamp against the filament actually loaded, not against PLA. A part that
    # states its own flow ceiling in filament_overrides is the case this exists
    # for: the Giantarm PETG roll is 10 mm3/s where PLA is 21, which halves the
    # speed ceiling. Parts that name no filament keep PLA's figure.
    filament_overrides = dict(cfg.get("filament_overrides", {}))
    volumetric = _as_float(_first(
        filament_overrides.get("filament_max_volumetric_speed"))) or noz.pla_volumetric

    overrides, clamp_notes = clamp_to_machine(overrides, volumetric=volumetric,
                                              nozzle=noz.diameter)
    return (process, overrides, notes + clamp_notes, filament, filament2,
            filament_overrides)


def _apply_support_interface(name: str, want, filament: str | None,
                             overrides: dict) -> tuple[str, dict, list[str]]:
    """Fold the support-interface settings into `overrides`.

    `want` is `true` (pick the partner material automatically) or a Bambu
    filament preset name to use as the interface.
    """
    import print_profile

    auto, material = support_interface_filament(filament)
    if want is True:
        filament2 = auto
    elif isinstance(want, str):
        filament2 = want
    else:
        raise SystemExit(
            f"parts/{name}/print.json: support_interface must be true or a "
            f"Bambu filament preset name, not {want!r}"
        )

    overrides = dict(overrides)
    overrides.update(SUPPORT_INTERFACE_SETTINGS)

    interface_material = print_profile.filament_type_of(filament2)
    notes = [
        f"support interface in {interface_material} ({filament2}) against a "
        f"{material} part — supports lift off instead of welding on"
    ]
    if interface_material == material:
        raise SystemExit(
            f"parts/{name}/print.json: support_interface {filament2!r} is "
            f"{interface_material}, the same material as the part.\n"
            f"  The technique works because the two do NOT bond. A same-material "
            f"interface welds on and is worse than a plain support."
        )
    return filament2, overrides, notes


def unknown_override_keys(overrides: dict, known: set[str]) -> list[str]:
    """Override keys the resolved Bambu profile does not contain.

    Bambu Studio drops unknown keys from project_settings.config WITHOUT
    warning, so a misremembered name produces a 3MF that looks correct and
    does nothing. `slow_down_for_curled_perimeters` -- an OrcaSlicer key --
    shipped on dessicant_cartridge for a revision exactly this way, named
    after the failure mode of four prints and silently inert.
    """
    return sorted(k for k in overrides if k not in known)


def _warn_unknown_overrides(name, overrides, preset, process, filament,
                            nozzle: float = NOZZLE) -> None:
    if not overrides:
        return
    try:
        # Bare import, matching how lib/build.py imports this module: the CLI
        # puts lib/ on sys.path rather than importing it as a package, so
        # `from lib.print_profile import ...` raises ModuleNotFoundError here
        # and the except below swallowed it -- the guard silently did nothing,
        # which is the very defect it exists to catch.
        try:
            from print_profile import base_profile, DEFAULT_FILAMENT
        except ModuleNotFoundError:
            from lib.print_profile import base_profile, DEFAULT_FILAMENT
        known = set(base_profile(process, filament or DEFAULT_FILAMENT, nozzle=nozzle))
    except Exception:
        return          # never block a build on the profile cache
    bad = unknown_override_keys(overrides, known)
    if bad:
        import sys
        print(f"  WARNING parts/{name}/print.json: {len(bad)} override key(s) "
              f"Bambu Studio does not know, which it will silently DROP:",
              file=sys.stderr)
        for k in bad:
            print(f"    {k}", file=sys.stderr)


# Enum values Studio accepts for a setting, harvested from BambuStudio.dll.
# Only the settings parts actually override are listed: the DLL has no schema
# we can read generically, so each entry is a deliberate, verified addition.
#
# brim_type shipped as "outer_brim_only" -- an invented value. The key is real,
# so the unknown-KEY guard passed it; Studio silently fell back to auto_brim
# and printed NO BRIM on a 159 mm tower with a 1 d 12 h slice. The 3MF was
# correct, so nothing here could see it until the user sliced and looked.
_ENUMS: dict[str, tuple[str, ...]] = {
    # Verified exhaustively against BambuStudio.dll's own enum strings.
    "brim_type": ("auto_brim", "brim_ears", "inner_only", "no_brim",
                  "outer_and_inner", "outer_only"),
    "support_type": ("normal(auto)", "tree(auto)", "normal(manual)",
                     "tree(manual)"),
    "wall_sequence": ("inner wall/outer wall", "outer wall/inner wall",
                      "inner-outer-inner wall"),
    "seam_position": ("nearest", "aligned", "back", "random"),
    # DELIBERATELY ABSENT: sparse_infill_pattern, support_style. A first
    # attempt listed them from memory, omitted "rectilinear", and the sweep
    # then flagged upper_stretcher -- which was CORRECT. A guard that
    # false-positives on a good part is worse than no guard, so a setting goes
    # in here only when its full enum has been read out of the DLL, never
    # recalled. Add more the same way:
    #   strings BambuStudio.dll | grep -E '^(value|value|...)$'
}


def enum_values_for(key: str) -> tuple[str, ...] | None:
    """Accepted values for an enum setting, or None if we do not know it."""
    return _ENUMS.get(key)


def bad_override_values(overrides: dict) -> list[tuple[str, str, tuple]]:
    """Overrides whose VALUE is not one Studio accepts.

    Returns (key, given, allowed) so a warning can name the alternatives.
    A key with no known enum is left alone -- this never guesses.
    """
    out = []
    for k, v in overrides.items():
        allowed = _ENUMS.get(k)
        if allowed is None:
            continue
        given = v[0] if isinstance(v, list) and v else v
        if isinstance(given, str) and given not in allowed:
            out.append((k, given, allowed))
    return out


def _warn_bad_override_values(name, overrides) -> None:
    import sys
    for k, given, allowed in bad_override_values(overrides):
        print(f"  WARNING parts/{name}/print.json: {k} = {given!r} is not a value "
              f"Bambu Studio accepts. It will SILENTLY fall back to its default.",
              file=sys.stderr)
        print(f"    accepted: {', '.join(allowed)}", file=sys.stderr)

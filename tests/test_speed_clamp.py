"""Regression tests for clamp_to_machine — the flow-speed clamp.

The clamp exists so a part never ships asking for a speed the hotend cannot
feed. It had no tests, and it was not doing its job.

Two defects, both found after a real print came out with material curling up
above the nozzle path and being struck on the next pass:

  * **It clamped against a hard-coded PLA constant.** `PLA_MAX_VOLUMETRIC = 21`
    gives a 437 mm/s ceiling at a 0.12 mm layer. The Giantarm PETG roll is
    capped at 10 mm3/s -- a 208 mm/s ceiling -- so every speed in the file sailed
    through unchecked. `gap_infill_speed` shipped at 230 mm/s, over the roll's
    real ceiling, and the rest sat just under it with the hotend saturated.

  * **It only inspected five keys.** `gap_infill_speed`, `support_speed`,
    `bridge_speed`, `initial_layer_infill_speed` and `support_interface_speed`
    were never looked at. The one key that actually exceeded the ceiling was in
    that unchecked set.

The fix takes the flow rate from the part's own filament rather than assuming
PLA, and covers every absolute extrusion-speed key Bambu ships.

Percentage-valued speeds (`small_perimeter_speed` at "50%",
`vertical_shell_speed` at "80%") are deliberately NOT clamped: they are
relative to another speed that is already clamped, so scaling them again would
compound the reduction.
"""

from __future__ import annotations

import pytest

# Every absolute extrusion-speed key Bambu ships in a P2S process profile,
# read off a built 3MF rather than invented. Percentages are excluded.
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

# What the gate actually shipped with, at 0.12 mm layers on a 10 mm3/s roll.
SHIPPED = {
    "initial_layer_speed": 50,
    "initial_layer_infill_speed": 105,
    "outer_wall_speed": 60,
    "inner_wall_speed": 150,
    "sparse_infill_speed": 180,
    "internal_solid_infill_speed": 180,
    "top_surface_speed": 120,
    "gap_infill_speed": 230,
    "support_speed": 150,
    "support_interface_speed": 80,
    "bridge_speed": 50,
}


def test_speed_ceiling_follows_the_filament_not_pla():
    """A 10 mm3/s roll has half the ceiling of PLA's 21, and the clamp has to
    know which one it is looking at."""
    import print_intent as pi

    lh, lw = 0.12, 0.4
    pla = pi.speed_ceiling(lh, line_width=lw, volumetric=21.0)
    petg = pi.speed_ceiling(lh, line_width=lw, volumetric=10.0)

    assert abs(pla - 437.5) < 1.0, f"PLA ceiling at 0.12 mm should be ~437, got {pla:.1f}"
    assert abs(petg - 208.3) < 1.0, f"10 mm3/s ceiling should be ~208, got {petg:.1f}"
    assert petg < pla, "a slower filament must give a lower ceiling"


def test_clamp_uses_the_parts_own_flow_rate():
    """The defect: clamping against PLA's 21 mm3/s let a 230 mm/s gap-infill
    speed through on a roll capped at 10."""
    import print_intent as pi

    settings = {"layer_height": "0.12", **{k: str(v) for k, v in SHIPPED.items()}}
    clamped, notes = pi.clamp_to_machine(settings, volumetric=10.0)

    ceiling = pi.speed_ceiling(0.12, line_width=0.4, volumetric=10.0)
    for key in SPEED_KEYS:
        got = float(pi._first(clamped[key]))
        assert got <= ceiling + 0.5, (
            f"{key} is {got} mm/s, over the {ceiling:.0f} mm/s ceiling for a "
            f"10 mm3/s filament — the clamp let it through"
        )
    assert notes, "a clamped value must be reported, not applied silently"


def test_clamp_covers_every_speed_key_not_just_five():
    """gap_infill_speed was the one key that actually exceeded the ceiling, and
    it was in the set the clamp never looked at."""
    import print_intent as pi

    settings = {"layer_height": "0.12", **{k: "500" for k in SPEED_KEYS}}
    clamped, _ = pi.clamp_to_machine(settings, volumetric=10.0)

    ceiling = pi.speed_ceiling(0.12, line_width=0.4, volumetric=10.0)
    unclamped = [k for k in SPEED_KEYS if float(pi._first(clamped[k])) > ceiling + 0.5]
    assert not unclamped, f"these keys were never clamped: {unclamped}"


def test_clamp_leaves_percentage_speeds_alone():
    """`small_perimeter_speed` is "50%" of another speed that is already
    clamped. Scaling it again would compound the reduction."""
    import print_intent as pi

    settings = {
        "layer_height": "0.12",
        "small_perimeter_speed": "50%",
        "vertical_shell_speed": "80%",
        "inner_wall_speed": "500",
    }
    clamped, _ = pi.clamp_to_machine(settings, volumetric=10.0)

    assert clamped["small_perimeter_speed"] == "50%"
    assert clamped["vertical_shell_speed"] == "80%"
    assert float(pi._first(clamped["inner_wall_speed"])) < 500


def test_clamp_keeps_a_per_extruder_list_a_list():
    """Studio's P2S profile stores most speeds one per extruder variant —
    initial_layer_speed is ["50", "50"] — and a part overrides them in that
    form. The clamp wrote every speed back as one bare string, clamped or
    not: parts/crucifix_double asked for ["20", "20"] and its 3MF carried
    "20". Keep the shape the file format uses; only the number may change."""
    import print_intent as pi

    settings = {
        "layer_height": "0.08",
        "initial_layer_speed": ["20", "20"],     # well under the ceiling
        "gap_infill_speed": ["900", "900"],      # over the machine max
        "outer_wall_speed": "40",                # a scalar key stays scalar
    }
    clamped, _ = pi.clamp_to_machine(settings)

    assert clamped["initial_layer_speed"] == ["20", "20"]
    assert isinstance(clamped["gap_infill_speed"], list)
    assert len(clamped["gap_infill_speed"]) == 2
    assert float(clamped["gap_infill_speed"][0]) <= pi.MAX_SPEED_XY
    assert clamped["outer_wall_speed"] == "40"


def test_clamp_still_defaults_to_pla_when_no_filament_is_named():
    """31 of the 35 parts here print PLA and name no filament. They must keep
    the behaviour they have."""
    import print_intent as pi

    settings = {"layer_height": "0.2", "inner_wall_speed": "500"}
    clamped, notes = pi.clamp_to_machine(settings)

    ceiling = pi.speed_ceiling(0.2)
    assert float(pi._first(clamped["inner_wall_speed"])) <= ceiling + 0.5
    assert notes


def test_the_line_width_constant_matches_what_the_profile_ships():
    """LINE_WIDTH was 0.42 while every built 3MF carries line_width 0.4.

    The direction is the opposite of what it looks like: a wider assumed line
    is more mm3 per mm of travel, so 0.42 made the ceiling 5 % LOWER than the
    truth (250 mm/s rather than 262.5 at a 0.2 mm layer). It was conservative,
    not permissive. Correcting it matches the profile and raises every ceiling;
    it is not what let the over-speed through.
    """
    import print_intent as pi

    assert pi.LINE_WIDTH == pytest.approx(0.4), (
        f"LINE_WIDTH is {pi.LINE_WIDTH}; the P2S profiles ship line_width 0.4"
    )
    assert pi.speed_ceiling(0.2) == pytest.approx(262.5), (
        "the 0.4 line width must give 262.5 mm/s at a 0.2 mm layer on PLA"
    )


def test_prototype_gap_infill_is_now_caught_at_the_coarse_layer():
    """A real consequence of widening SPEED_KEYS: Bambu ships gap_infill_speed
    250 mm/s, and at `prototype`'s 0.24 mm layer PLA's ceiling is 219. That was
    over the limit on every prototype part and nothing looked at it."""
    import print_intent as pi

    clamped, notes = pi.clamp_to_machine(
        {"layer_height": "0.24", "gap_infill_speed": "250"})

    assert float(pi._first(clamped["gap_infill_speed"])) <= pi.speed_ceiling(0.24) + 0.5
    assert any("gap_infill_speed" in n for n in notes), (
        "a clamped speed must be reported, not applied silently"
    )

"""Which keys colours.widen repeats once per filament.

The hand-kept PER_FILAMENT list went stale: Studio 2.9 added six un-prefixed
per-filament keys, and eight more had been missing since 2.7. Now the set is
read off the installed filament presets, so an upgrade can't add keys quietly.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))

import colours  # noqa: E402
import print_profile  # noqa: E402

needs_studio = pytest.mark.skipif(print_profile.profiles_dir() is None,
                                  reason="Bambu Studio profiles not installed")


@needs_studio
def test_every_key_a_filament_preset_defines_is_per_filament():
    per = colours.per_filament_keys()
    for name in (print_profile.DEFAULT_FILAMENT, "Bambu PLA Matte @BBL P2S",
                 "Generic PLA Silk @BBL P2S", "Generic PETG @BBL P2S"):
        defined = set(print_profile.filament_preset(name)) - print_profile._PRESET_META
        missing = sorted(k for k in defined if k not in per and not k.startswith("filament_"))
        assert not missing, f"{name}: per-filament keys widen would leave one entry long: {missing}"


@needs_studio
def test_keys_the_hand_list_missed_are_widened():
    plan = colours.parse({"filaments": {"a": "#111111", "b": "#EEEEEE"},
                          "objects": {"x": "a", "y": "b"}}, ["x", "y"])
    cfg = {"hole_coef_1": ["0"], "cooling_slowdown_logic": ["uniform_cooling"],
           "layer_height": "0.2", "wall_loops": ["2"]}
    out = colours.widen(cfg, plan)
    assert out["hole_coef_1"] == ["0", "0"]
    assert out["cooling_slowdown_logic"] == ["uniform_cooling"] * 2
    assert out["wall_loops"] == ["2"], "a process key is not per filament"


@needs_studio
def test_a_short_export_list_gets_each_slots_own_preset_value():
    """Studio's export, six filaments loaded, returned slow_down_layer_time
    two entries long. _apply_presets skipped any list that wasn't 1 or n long,
    so slots 3-6 kept slot 1's value whatever their own preset said."""
    names = ["Bambu PLA Matte @BBL P2S", "Bambu PLA Silk @BBL P2S", "Bambu PLA Matte @BBL P2S"]
    out = print_profile._apply_presets({"slow_down_layer_time": ["5", "6"]}, names)
    want = [str(print_profile.filament_preset(n)["slow_down_layer_time"][0]) for n in names]
    assert out["slow_down_layer_time"] == want


def test_without_studio_the_hand_list_still_applies(monkeypatch):
    monkeypatch.setattr(colours, "_preset_keys_cache", frozenset())
    assert colours.per_filament_keys() == colours.PER_FILAMENT
    assert colours.PER_FILAMENT_29 <= colours.PER_FILAMENT

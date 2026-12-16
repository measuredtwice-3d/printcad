"""An override key Bambu Studio does not know is silently dropped.

`parts/dessicant_cartridge/print.json` shipped
`"slow_down_for_curled_perimeters": "1"` for a revision. That key does not
exist in Bambu Studio -- it is an **OrcaSlicer** name. Studio drops unknown
keys from a 3MF's project_settings.config without any warning, so:

  * the build printed no error,
  * `./cad check` passed,
  * the key was present in the JSON a human would read,
  * and the setting did nothing whatsoever.

It was written from memory rather than against the profile, and it was named
after the exact failure mode of four consecutive prints -- so it read as the
one thing guarding against a repeat. Bambu's real equivalents are
`enable_overhang_speed` plus the `overhang_N_4_speed` ladder, which the preset
already enables.

This is the same class of defect as the flow clamp in test_speed_clamp.py: a
setting that looks present and does nothing. The guard checks every key in a
part's `overrides` against the keys the resolved profile actually contains.
"""

from __future__ import annotations

import json
import pytest

from lib.print_profile import base_profile, DEFAULT_PROCESS, DEFAULT_FILAMENT


def _profile_keys() -> set[str]:
    return set(base_profile(DEFAULT_PROCESS, DEFAULT_FILAMENT))


def test_the_orca_key_is_not_a_bambu_key(studio_profiles):
    """The specific key that shipped. If Bambu ever adds it, this test tells us."""
    assert "slow_down_for_curled_perimeters" not in _profile_keys()


def test_bambus_real_overhang_slowdown_keys_exist(studio_profiles):
    """What should have been used instead -- so the test documents the fix."""
    keys = _profile_keys()
    for k in ("enable_overhang_speed", "overhang_1_4_speed", "overhang_4_4_speed",
              "overhang_totally_speed", "detect_overhang_wall"):
        assert k in keys, f"{k} missing from the resolved profile"


def test_unknown_override_keys_are_reported(studio_profiles):
    """The guard itself: an invented key must be named, a real one must pass."""
    from lib.print_intent import unknown_override_keys

    known = _profile_keys()
    bad = unknown_override_keys(
        {"outer_wall_speed": "60", "slow_down_for_curled_perimeters": "1"}, known)
    assert bad == ["slow_down_for_curled_perimeters"]

    assert unknown_override_keys({"outer_wall_speed": "60"}, known) == []


def test_no_part_ships_an_unknown_override_key(studio_profiles):
    """Sweep every part -- this is what stops the next one going out silently."""
    from pathlib import Path
    from lib.print_intent import unknown_override_keys

    known = _profile_keys()
    offenders = {}
    for pj in sorted(Path("parts").glob("*/print.json")):
        cfg = json.loads(pj.read_text())
        bad = unknown_override_keys(cfg.get("overrides", {}), known)
        if bad:
            offenders[pj.parent.name] = bad
    assert not offenders, f"unknown override keys: {offenders}"

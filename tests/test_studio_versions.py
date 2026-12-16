"""printcad's settings logic against each Bambu Studio version's own export.

tests/fixtures/studio/<version>/exported_settings.json is a trimmed raw
--export-settings from that version (before printcad's corrections). These run
without Studio installed, so a change that only works on one version's list
shapes fails here, not in a user's slicer. Studio 2.9 grew every per-variant
list from 2 entries to 3; 2.7's snapshot is kept so code stays correct for both.

Add a snapshot when a version joins version.TESTED_STUDIO (see the
print-settings skill's studio-upgrades.md).
"""
import json
from pathlib import Path

import pytest

import colours
import print_intent
import print_profile as pp
import version

STUDIO_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "studio"
VERSIONS = sorted(p.name for p in STUDIO_FIXTURES.iterdir() if p.is_dir())


def _raw(v: str) -> dict:
    return json.loads((STUDIO_FIXTURES / v / "exported_settings.json").read_text())


def test_every_tested_studio_has_a_snapshot():
    missing = [v for v in version.TESTED_STUDIO if v not in VERSIONS]
    assert not missing, f"capture tests/fixtures/studio/<v>/exported_settings.json for {missing}"


@pytest.mark.parametrize("v", VERSIONS)
def test_snapshot_is_the_version_it_says(v):
    assert _raw(v)["version"] == v


@pytest.mark.parametrize("v", VERSIONS)
def test_corrections_give_the_p2s_bed_plate_and_elephant_foot(v):
    cfg = pp._corrections(_raw(v))
    assert cfg["printable_area"] == pp.P2S_PRINTABLE_AREA
    assert cfg["curr_bed_type"] == pp.P2S_BED_TYPE
    assert cfg["elefant_foot_compensation"] == pp.P2S_ELEFANT_FOOT


@pytest.mark.parametrize("v", VERSIONS)
def test_a_two_variant_override_fits_every_versions_lists(v):
    raw = _raw(v)
    n = len(raw["outer_wall_speed"])
    out = print_intent.merge(raw, {"outer_wall_speed": ["30", "40"], "inner_wall_speed": ["50"]})
    assert out["outer_wall_speed"] == ["30", "40"] + ["40"] * (n - 2)
    assert out["inner_wall_speed"] == ["50"] * len(raw["inner_wall_speed"])


@pytest.mark.parametrize("v", VERSIONS)
def test_clamping_keeps_each_versions_list_shape(v):
    raw = _raw(v)
    speeds = [k for k in print_intent.SPEED_KEYS if isinstance(raw.get(k), list)]
    assert speeds, "the snapshot carries no per-variant speed list"
    clamped, _ = print_intent.clamp_to_machine({"layer_height": "0.2", **{k: raw[k] for k in speeds}})
    for k in speeds:
        assert len(clamped[k]) == len(raw[k]), k


@pytest.mark.parametrize("v", VERSIONS)
def test_widen_gives_per_filament_keys_one_entry_per_slot_and_leaves_variants(v):
    raw = _raw(v)
    plan = colours.parse({"filaments": {"a": "#111111", "b": "#777777", "c": "#EEEEEE"},
                          "objects": {"x": "a", "y": "b", "z": "c"}}, ["x", "y", "z"])
    out = colours.widen(raw, plan)
    per = colours.per_filament_keys()
    for k, val in raw.items():
        if isinstance(val, list) and len(val) == 1 and (k in per or k.startswith("filament_")):
            assert len(out[k]) == 3, k
    assert out["outer_wall_speed"] == raw["outer_wall_speed"], "a per-variant list is not per filament"

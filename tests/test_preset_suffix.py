"""PRINTCAD_PRESET_SUFFIX: the name a built 3MF's presets carry.

The suffix must exist (without it Studio swaps in its stock preset and drops
ours), but its words are free, and they are visible to anyone who opens the
file. A part published elsewhere can carry a neutral name instead.
"""

from __future__ import annotations

import importlib
import json

import print_profile


def _reload(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("PRINTCAD_PRESET_SUFFIX", raising=False)
    else:
        monkeypatch.setenv("PRINTCAD_PRESET_SUFFIX", value)
    return importlib.reload(print_profile)


def test_default_suffix(monkeypatch):
    assert _reload(monkeypatch, None).PRESET_SUFFIX == " - printcad"


def test_suffix_from_env(monkeypatch):
    pp = _reload(monkeypatch, "- custom")
    cfg = pp._finalise({"filament_settings_id": ["Bambu PLA Basic @BBL P2S"]},
                       "0.20mm Standard @BBL P2S", "fp")
    assert cfg["print_settings_id"] == "0.20mm Standard @BBL P2S - custom"
    assert cfg["filament_settings_id"] == ["Bambu PLA Basic @BBL P2S - custom"]
    _reload(monkeypatch, None)


def test_cached_profile_under_old_suffix_is_regenerated(studio_profiles, monkeypatch, tmp_path):
    """The suffix is baked into the cached ids; serving a profile cached
    under " - printcad" after switching would ship the old name."""
    pp = _reload(monkeypatch, None)
    monkeypatch.setattr(pp, "CACHE", tmp_path)
    monkeypatch.setattr(pp, "studio_fingerprint", lambda: "fp")
    calls = []

    def export(process, *a, **k):
        calls.append(process)
        return {"filament_settings_id": ["Bambu PLA Basic @BBL P2S"]}

    monkeypatch.setattr(pp, "_export_from_studio", export)
    first = pp.base_profile()
    assert first["print_settings_id"].endswith(" - printcad")

    pp2 = _reload(monkeypatch, "- custom")
    monkeypatch.setattr(pp2, "CACHE", tmp_path)
    monkeypatch.setattr(pp2, "studio_fingerprint", lambda: "fp")
    monkeypatch.setattr(pp2, "_export_from_studio", export)
    second = pp2.base_profile()
    assert second["print_settings_id"].endswith(" - custom")
    assert len(calls) == 2, "the stale cache entry was served"
    assert json.loads(next(tmp_path.glob("*.json")).read_text())[
        "print_settings_id"].endswith(" - custom")
    _reload(monkeypatch, None)

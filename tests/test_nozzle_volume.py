"""The hotend a 3MF asks for: Standard or High Flow, and the values that go with it.

Until 2026-12-15 every printcad 3MF said Standard, and Studio opened each part
on the wrong hotend for a P2S fitted with High Flow. The
values are the other half of it: Bambu's P2S presets hold a Standard/High Flow
pair wherever the hotends differ (PLA Basic melts 21 mm3/s on Standard, 40 on
High Flow), and printcad took the Standard half everywhere.
"""
import json

import pytest

from lib import print_profile as pp


def _conf(tmp_path, record):
    # Real BambuStudio.conf files end with a checksum line, which is not JSON.
    # A test that wrote clean JSON passed while the real file was never read.
    conf = tmp_path / "BambuStudio.conf"
    conf.write_text(json.dumps({"nozzle_volume_types": record}, indent=4)
                    + "\n# MD5 checksum DFCBE2582C9BC0ACE44C76AFDE87CF07\n")
    return conf


def test_reads_studios_record(tmp_path, monkeypatch):
    conf = _conf(tmp_path, {"Bambu Lab P2S 0.4 nozzle": "High Flow",
                            "Bambu Lab P2S 0.2 nozzle": "Standard"})
    monkeypatch.setattr(pp, "STUDIO_CONF", conf)
    monkeypatch.delenv("PRINTCAD_NOZZLE_VOLUME", raising=False)
    assert pp.nozzle_volume_type("Bambu Lab P2S 0.4 nozzle") == pp.HIGH_FLOW
    assert pp.nozzle_volume_type("Bambu Lab P2S 0.2 nozzle") == pp.STANDARD


def test_record_beats_the_default_both_ways(tmp_path, monkeypatch):
    conf = _conf(tmp_path, {"Bambu Lab P2S 0.4 nozzle": "Standard",
                            "Bambu Lab P2S 0.2 nozzle": "High Flow"})
    monkeypatch.setattr(pp, "STUDIO_CONF", conf)
    monkeypatch.delenv("PRINTCAD_NOZZLE_VOLUME", raising=False)
    assert pp.nozzle_volume_type("Bambu Lab P2S 0.4 nozzle") == pp.STANDARD
    assert pp.nozzle_volume_type("Bambu Lab P2S 0.2 nozzle") == pp.HIGH_FLOW


def test_defaults_to_standard_without_a_record(tmp_path, monkeypatch):
    # Studio's own assumption, and the only 0.2 mm hotend Bambu makes.
    monkeypatch.setattr(pp, "STUDIO_CONF", tmp_path / "missing.conf")
    monkeypatch.delenv("PRINTCAD_NOZZLE_VOLUME", raising=False)
    assert pp.nozzle_volume_type("Bambu Lab P2S 0.4 nozzle") == pp.STANDARD
    assert pp.nozzle_volume_type("Bambu Lab P2S 0.2 nozzle") == pp.STANDARD


def test_finds_the_real_conf_without_a_username():
    # No username in the code: found by scanning /mnt/c/Users. Skips off WSL.
    f = pp.studio_conf()
    if f is None:
        pytest.skip("no BambuStudio.conf under /mnt/c/Users")
    assert isinstance(pp.read_studio_conf(f), dict)   # parses despite the checksum line


def test_env_overrides_the_record(monkeypatch):
    monkeypatch.setenv("PRINTCAD_NOZZLE_VOLUME", "standard")
    assert pp.nozzle_volume_type("Bambu Lab P2S 0.4 nozzle") == pp.STANDARD
    monkeypatch.setenv("PRINTCAD_NOZZLE_VOLUME", "high_flow")
    assert pp.nozzle_volume_type("Bambu Lab P2S 0.2 nozzle") == pp.HIGH_FLOW


needs_studio = pytest.mark.skipif(pp.profiles_dir() is None,
                                  reason="Bambu Studio profiles not installed")


def _cfg(n=1):
    return {"filament_max_volumetric_speed": ["0"] * n,
            "filament_flow_ratio": ["0"] * n,
            "filament_extruder_variant": ["Direct Drive Standard"] * n}


@needs_studio
def test_high_flow_takes_the_high_flow_half():
    names = ["Bambu PLA Basic @BBL P2S", "Bambu PLA Matte @BBL P2S"]
    cfg = pp._select_volume_type(_cfg(2), names, pp.HIGH_FLOW)
    assert cfg["nozzle_volume_type"] == ["High Flow"]
    assert cfg["filament_extruder_variant"] == ["Direct Drive High Flow"] * 2
    assert cfg["extruder_nozzle_stats"] == ["High Flow#1"]
    # Bambu's own pairs: Basic 21/40, Matte 22/40 and flow 1.01/0.98.
    assert cfg["filament_max_volumetric_speed"] == ["40", "40"]
    assert cfg["filament_flow_ratio"][1] == "0.98"


@needs_studio
def test_standard_keeps_the_standard_half():
    cfg = pp._apply_presets(_cfg(2), ["Bambu PLA Basic @BBL P2S",
                                      "Bambu PLA Matte @BBL P2S"])
    assert cfg["filament_max_volumetric_speed"] == ["21", "22"]
    assert cfg["filament_flow_ratio"][1] == "1.01"
    cfg = pp._select_volume_type(_cfg(1), ["Bambu PLA Basic @BBL P2S"], pp.STANDARD)
    assert cfg["nozzle_volume_type"] == ["Standard"]
    assert cfg["filament_extruder_variant"] == ["Direct Drive Standard"]
